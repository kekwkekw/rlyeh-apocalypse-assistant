"""Synthetic GUI evidence only. No game, account or native input."""
import runpy
import unittest
from pathlib import Path

verify = runpy.run_path(str(Path(__file__).resolve().parents[1]/'tools/verify-gui-evidence.py'))['verify']


def completed():
    log=[]
    def emit(kind, **kw):
        log.append(dict(event=kind, time=len(log), **kw))
    emit('GUI_WORKER_START', runs=1, preflight=False)
    emit('PREFLIGHT', passed=True)
    emit('configuration', runs=1)
    emit('RUN_START', run_index=1)
    emit('decision', run_index=1, state='DeckSelect', point=[1,1], dry_run=False)
    emit('input', run_index=1, state='DeckSelect', foreground_before=10, foreground_after=10)
    emit('transition_confirmed', run_index=1, state='RunResult')
    emit('transition_confirmed', run_index=1, state='ThemeSelect')
    emit('RUN_COMPLETE', run_index=1, result='observed_result_and_return')
    emit('batch_progress', run_index=1, completed=1)
    emit('BATCH_COMPLETE', run_index=1, completed=1, requested=1)
    emit('GUI_WORKER_EXIT', exit_code=0)
    return log


class EvidenceTests(unittest.TestCase):
    def test_complete(self):
        self.assertTrue(verify(completed(),1)['passed'])
        self.assertFalse(verify(completed(),2)['passed'])

    def test_missing_events(self):
        for index in range(len(completed())):
            with self.subTest(index=index):
                rows=completed()
                del rows[index]
                self.assertFalse(verify(rows,1)['passed'])

    def test_changed_goal_and_late_input(self):
        rows=completed()
        rows[5]['state']='ShopDetail'
        self.assertFalse(verify(rows,1)['passed'])
        rows=completed()
        rows[-1:-1]=rows[4:6]
        self.assertFalse(verify(rows,1)['passed'])

    def test_wrong_order(self):
        rows=completed()
        rows[6],rows[7]=rows[7],rows[6]
        self.assertFalse(verify(rows,1)['passed'])

    def test_foreground(self):
        rows=completed()
        rows[5]['foreground_after']=11
        self.assertFalse(verify(rows,1)['passed'])
        self.assertTrue(verify(rows,1,12,True)['passed'])
        self.assertFalse(verify(rows,1,11,True)['passed'])
