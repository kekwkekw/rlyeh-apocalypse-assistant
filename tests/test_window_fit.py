import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from rlyeh_assistant.window import fit_game_client,fit_plan

class FitWindowTests(unittest.TestCase):
    def base(self,**kwargs):
        return dict(dict(hwnd=10,pid=20,executable='game.exe',client=[1293,783],outer=[-4,15,1307,845],iconic=False,foreground=30),**kwargs)
    def test_restore_maximized_and_wait_for_delayed_geometry_without_focus_theft(self):
        base=self.base(); fitted=self.base(client=[1281,670],outer=[0,15,1299,732])
        with patch('rlyeh_assistant.window.info',side_effect=[base,base,base,fitted,fitted]),patch('rlyeh_assistant.window.u.IsZoomed',side_effect=[True,False,False]),patch('rlyeh_assistant.window.u.ShowWindow') as show,patch('rlyeh_assistant.window.u.SetForegroundWindow') as focus,patch('rlyeh_assistant.window.work_area',return_value=[0,0,1920,1040]),patch('rlyeh_assistant.window.u.SetWindowPos',return_value=True) as setter,patch('rlyeh_assistant.window.time.sleep'):
            after,changed=fit_game_client(base)
        self.assertTrue(changed);self.assertEqual(after['client'],[1281,670]);show.assert_called_once_with(10,4);focus.assert_not_called();setter.assert_called_once()
    def test_restore_minimized_even_with_matching_client(self):
        base=self.base(iconic=True,client=[1281,670]);after=self.base(client=[1281,670],outer=[0,15,1299,732])
        with patch('rlyeh_assistant.window.info',side_effect=[base,after]),patch('rlyeh_assistant.window.u.IsZoomed',return_value=False),patch('rlyeh_assistant.window.u.ShowWindow') as show,patch('rlyeh_assistant.window.u.SetForegroundWindow'),patch('rlyeh_assistant.window.work_area',return_value=[0,0,1920,1040]),patch('rlyeh_assistant.window.u.SetWindowPos') as setter:
            _,changed=fit_game_client(base)
        self.assertTrue(changed);show.assert_called_once();setter.assert_not_called()
    def test_compatible_small_client_is_normalized_and_offscreen_position_corrected(self):
        base=self.base(client=[1024,536],outer=[1700,800,2742,1383])
        plan=fit_plan(base,[0,0,1920,1040]);self.assertEqual(plan['client'],[1281,670]);self.assertEqual(plan['position'],[621,323])
    def test_small_secondary_monitor_is_respected(self):
        plan=fit_plan(self.base(),[-1280,0,0,720]);x,y=plan['position'];w,h=plan['outer']
        self.assertGreaterEqual(x,-1280);self.assertLessEqual(x+w,0);self.assertLessEqual(y+h,720)
        self.assertAlmostEqual(plan['client'][0]/plan['client'][1],1281/670,delta=.003)
    def test_identity_change_does_not_resize(self):
        base=self.base()
        with patch('rlyeh_assistant.window.info',return_value=self.base(pid=99)),patch('rlyeh_assistant.window.u.SetWindowPos') as setter:
            with self.assertRaisesRegex(RuntimeError,'identity'):fit_game_client(base)
        setter.assert_not_called()
