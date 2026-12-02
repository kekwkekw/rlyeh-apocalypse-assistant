import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from rlyeh_assistant.fast_runtime import FastRunner,run_batch
from rlyeh_assistant.policy import Action,FastPolicy
from rlyeh_assistant.recognizer import Recognition
from rlyeh_assistant.controller import save_image
from rlyeh_assistant.gui_process import Worker
class ReleaseRecoveryTests(unittest.TestCase):
 def test_eight_dialog_pages_then_exact_completion_without_debug_write(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);im=np.zeros((670,1281,3),np.uint8)
   states=iter(['EventNext']*8+['RunResult','ThemeTop'])
   ctrl=Mock(window={'client':[1281,670]});ctrl.input_method='Offline';ctrl.click.return_value={}
   runner=FastRunner(root,ctrl,Mock(),Mock(),{'reference_size':[1281,670]},Mock(),execute=True,allow_start=True)
   runner.stable=Mock(side_effect=lambda *a,**k:(next(states),im))
   runner.prepare_action=Mock(return_value=(Action((10,10),('EventNext','RunResult','ThemeTop')),im))
   with patch('rlyeh_assistant.fast_runtime.save_image',side_effect=OSError('disk full')) as save:
    self.assertTrue(runner.run_once('flow'))
    save.assert_not_called()
   self.assertEqual(ctrl.click.call_count,9)
 def test_defeat_has_no_automatic_retry_or_success_action(self):
  with self.assertRaisesRegex(RuntimeError,'battle_defeat'):FastPolicy().choose('BattleDefeat',None)
 def test_six_requested_completions_stop_exactly(self):
  run=Mock(return_value=True)
  self.assertEqual(run_batch(6,run,Mock(),Mock()),6)
  self.assertEqual(run.call_count,6)
 def test_diagnostic_write_failure_keeps_gui_messages(self):
  worker=Worker(Path('.'));worker.log_path=Mock();worker.log_path.open.side_effect=OSError('full')
  worker._record({'event':'GUI_WORKER_EXIT','exit_code':0})
  self.assertEqual(worker.messages.get_nowait()['event'],'GUI_WORKER_EXIT')
 def test_screenshot_failure_is_nonfatal(self):
  with patch('rlyeh_assistant.controller.write_image',side_effect=OSError('full')):
   with tempfile.TemporaryDirectory() as tmp:self.assertFalse(save_image(Path(tmp)/'a.png',np.zeros((2,2,3),np.uint8)))
 def test_known_preclick_change_requests_reobservation(self):
  from rlyeh_assistant.fast_runtime import Reobserve
  ctrl=Mock(window={'client':[1281,670]});rec=Mock();rec.recognize.return_value=Recognition('RouteMap',{})
  runner=FastRunner(Path('.'),ctrl,rec,Mock(),{'states':{'RouteMap':{}}},Mock())
  with self.assertRaises(Reobserve):runner.prepare_action('EventNext')
  ctrl.click.assert_not_called()
if __name__=='__main__':unittest.main()
