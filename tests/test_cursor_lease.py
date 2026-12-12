import sys, unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from rlyeh_assistant.controller import Controller

class TouchContentionTests(unittest.TestCase):
    def test_mouse_release_and_continuous_drag_do_not_pause(self):
        ctrl = object.__new__(Controller)
        ctrl._touch_pause = Mock()
        with patch('rlyeh_assistant.window.u') as user:
            user.GetAsyncKeyState.side_effect = [0x8000,0,0,0]
            ctrl._yield_to_mouse()
            ctrl._touch_pause.assert_called_once_with(.012)
            ctrl._touch_pause.reset_mock()
            user.GetAsyncKeyState.side_effect = None
            user.GetAsyncKeyState.return_value = 0x8000
            ctrl._yield_to_mouse()
            self.assertEqual(ctrl._touch_pause.call_count,25)


class CursorLeaseTests(unittest.TestCase):
    def make_controller(self):
        c=object.__new__(Controller);c.window={'client':[1281,670]};c.guard=Mock();c.native=Mock()
        c.native.post_touch_up.return_value.done=True
        c.input_method='SendMessageCursorLease';c.held=False;c.lease=None
        return c

    def test_cursor_restored_after_success(self):
        c=self.make_controller()
        with patch('rlyeh_assistant.controller.check_identity',return_value={'origin':[16,347],'foreground':42}),patch('rlyeh_assistant.controller.cursor_position',side_effect=[(10,20),(116,427)]),patch('rlyeh_assistant.controller.set_cursor_position') as move,patch.object(c,'_hold_cursor'):
            c.click(100,80)
        self.assertEqual([x.args[0] for x in move.call_args_list],[(116,427),(10,20)])
        c.native.post_touch_down.assert_called_once_with(100,80)
        c.native.post_touch_up.assert_called_once()

    def test_interference_before_down_never_clicks(self):
        c=self.make_controller()
        with patch('rlyeh_assistant.controller.check_identity',return_value={'origin':[16,347]}),patch('rlyeh_assistant.controller.cursor_position',side_effect=[(10,20),(999,999)]),patch('rlyeh_assistant.controller.set_cursor_position') as move,patch.object(c,'_hold_cursor',side_effect=RuntimeError('user_cursor_interference')):
            with self.assertRaisesRegex(RuntimeError,'interference'):c.click(100,80)
        c.native.post_touch_down.assert_not_called();self.assertEqual(move.call_count,1)

    def test_failure_while_pressed_releases_and_preserves_user_cursor(self):
        c=self.make_controller()
        with patch('rlyeh_assistant.controller.check_identity',return_value={'origin':[16,347]}),patch('rlyeh_assistant.controller.cursor_position',side_effect=[(10,20),(999,999)]),patch('rlyeh_assistant.controller.set_cursor_position') as move,patch.object(c,'_hold_cursor',side_effect=[None,RuntimeError('user_cursor_interference')]):
            with self.assertRaisesRegex(RuntimeError,'interference'):c.click(100,80)
        c.native.post_touch_up.assert_called_once();self.assertFalse(c.held);self.assertEqual(move.call_count,1)

if __name__=='__main__':unittest.main()
