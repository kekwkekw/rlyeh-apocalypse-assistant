"""Batch boundaries and GUI-to-worker options; no game connection or inputs."""
import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from rlyeh_assistant.app_data import completion_count,progress_text
from rlyeh_assistant.fast_runtime import run_batch
from rlyeh_assistant.gui_process import Worker

class BatchOptionTests(unittest.TestCase):
    def test_explicit_unlimited_and_invalid_values(self):
        for value in ('무제한',' unlimited ','UNLIMITED'):
            self.assertIsNone(completion_count(value))
        for value in ('0','-1','','abc','2.5','None'):
            with self.assertRaises(ValueError):completion_count(value)
        self.assertEqual(completion_count('1000'),1000)

    def test_unlimited_stops_at_between_run_cancellation_without_next_start(self):
        once=Mock(return_value=True);events=[]
        def between(index):
            if index==3:raise InterruptedError('Stop')
        with self.assertRaises(InterruptedError):
            run_batch(None,once,between,lambda event,**fields:events.append((event,fields)))
        self.assertEqual([c.args[0] for c in once.call_args_list],[1,2,3])
        self.assertEqual([f['completed'] for e,f in events],[1,2,3])
        self.assertTrue(all(f['requested'] is None for e,f in events))
        self.assertNotIn('BATCH_COMPLETE',[e for e,f in events])

    def test_unlimited_failure_does_not_retry_or_count_incomplete_run(self):
        once=Mock(side_effect=[True,RuntimeError('battle_defeat')]);gap=Mock();log=Mock()
        with self.assertRaisesRegex(RuntimeError,'battle_defeat'):
            run_batch(None,once,gap,log)
        self.assertEqual(once.call_count,2);gap.assert_called_once_with(1)
        log.assert_called_once_with('batch_progress',completed=1,requested=None)

    def test_unlimited_dry_run_never_loops(self):
        once=Mock(return_value=False);gap=Mock();log=Mock()
        self.assertEqual(run_batch(None,once,gap,log),0)
        once.assert_called_once_with(1);gap.assert_not_called();log.assert_not_called()

    def test_two_runs_still_end_exactly_at_two(self):
        once=Mock(return_value=True);gap=Mock();log=Mock()
        self.assertEqual(run_batch(2,once,gap,log),2)
        self.assertEqual(once.call_count,2);gap.assert_called_once_with(1)
        self.assertEqual(log.call_args.args,('BATCH_COMPLETE',))
        self.assertEqual(log.call_args.kwargs,dict(completed=2,requested=2))

    def test_unlimited_worker_wire_format_and_default_difficulty(self):
        with tempfile.TemporaryDirectory() as tmp:
            worker=Worker(tmp)
            with patch('rlyeh_assistant.gui_process.subprocess.Popen') as popen,patch('rlyeh_assistant.gui_process.threading.Thread'),patch('rlyeh_assistant.gui_process.StopSignal'):
                popen.return_value.pid=123
                worker.start(None)
            args=popen.call_args.args[0]
            self.assertEqual(args[args.index('--runs')+1],'unlimited')
            self.assertEqual(args[args.index('--difficulty')+1],'highest')
            start=worker.messages.get_nowait();self.assertIsNone(start['runs'])

    def test_progress_does_not_show_none_or_fake_total(self):
        self.assertEqual(progress_text(3,None),'완료 3회 · 무제한')
        self.assertEqual(progress_text(2,2),'완료 2/2회')

if __name__=='__main__':unittest.main()
