import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from rlyeh_assistant.machine import run_transition
from rlyeh_assistant.recognizer import Recognition, point_to_client


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.ctrl = Mock()
        self.ctrl.window = {'client':[1280,720]}
        self.ctrl.click.return_value = {}
        self.recog = Mock()
        self.profile = {'reference_size':[1280,720],
                        'states':{'A':{'anchors':[{},{}]},'B':{'anchors':[{},{}]}},
                        'transitions':{'nav':{'from':'A','to':'B','point':[100,80],
                           'kind':'navigation','max_clicks':1,'timeout_seconds':0.01}}}
        self.log=Mock()

    def sequence(self,*names):
        self.recog.recognize.side_effect=[Recognition(n,{}) for n in names]

    def run_nav(self):
        with patch('rlyeh_assistant.machine.check_identity'), patch('rlyeh_assistant.machine.time.sleep'):
            run_transition(self.ctrl,self.recog,self.profile,'nav',self.log)

    def test_unknown_never_clicks(self):
        self.sequence('UNKNOWN')
        with self.assertRaisesRegex(RuntimeError,'precondition'):
            self.run_nav()
        self.ctrl.click.assert_not_called()

    def test_blocked_never_clicks(self):
        self.sequence('BLOCKED')
        with self.assertRaisesRegex(RuntimeError,'precondition'):
            self.run_nav()
        self.ctrl.click.assert_not_called()

    def test_second_frame_invalidates_first(self):
        self.sequence('A','UNKNOWN')
        with self.assertRaises(RuntimeError):
            self.run_nav()
        self.ctrl.click.assert_not_called()

    def test_one_click_requires_two_target_frames(self):
        self.sequence('A','A','UNKNOWN','B','B')
        self.run_nav()
        self.ctrl.click.assert_called_once_with(100,80)
        self.assertEqual(self.log.call_args.args[0],'PASS')

    def test_no_retry_when_state_does_not_change(self):
        self.recog.recognize.return_value=Recognition('A',{})
        with self.assertRaisesRegex(RuntimeError,'no_retry'):
            self.run_nav()
        self.ctrl.click.assert_called_once()

    def test_dialog_after_click_stops(self):
        self.sequence('A','A','BLOCKED')
        with self.assertRaisesRegex(RuntimeError,'blocked_dialog'):
            self.run_nav()
        self.ctrl.click.assert_called_once()

    def test_window_loss_stops_before_click(self):
        self.sequence('A','A')
        with patch('rlyeh_assistant.machine.check_identity',side_effect=RuntimeError('window_lost')), patch('rlyeh_assistant.machine.time.sleep'):
            with self.assertRaisesRegex(RuntimeError,'window_lost'):
                run_transition(self.ctrl,self.recog,self.profile,'nav',self.log)
        self.ctrl.click.assert_not_called()

    def test_premium_action_is_not_a_navigation_action(self):
        self.profile['transitions']['nav']['kind']='purchase'
        with self.assertRaisesRegex(RuntimeError,'navigation'):
            self.run_nav()
        self.ctrl.click.assert_not_called()

    def test_roi_conversion_and_aspect_rejection(self):
        self.assertEqual(point_to_client((100,80),(1280,720),(1920,1080)),(150,120))
        with self.assertRaisesRegex(RuntimeError,'aspect'):
            point_to_client((100,80),(1280,720),(1024,768))
        with self.assertRaisesRegex(RuntimeError,'invalid'):
            point_to_client((1280,80),(1280,720),(1280,720))


if __name__=='__main__':
    unittest.main()
