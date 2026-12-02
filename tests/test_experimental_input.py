import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from rlyeh_assistant.controller import Controller


class TouchTests(unittest.TestCase):
    def controller(self):
        ctrl = object.__new__(Controller)
        ctrl.window = {'client': [1281, 670], 'hwnd':7}
        ctrl.input_method = 'AnchoredTouch'
        ctrl.guard, ctrl.native = Mock(), Mock()
        ctrl.held, ctrl.lease = False, None
        ctrl._touch_pause = Mock()
        ctrl._record_touch_target = Mock()
        return ctrl

    def test_background_click_keeps_contact_for_compatibility_interval(self):
        ctrl = self.controller()
        calls = []
        ctrl._touch_pause.side_effect = lambda seconds: calls.append(('wait',seconds))
        ctrl.native.post_touch_down.side_effect = lambda *args: calls.append(('down',args))
        ctrl.native.post_touch_up.side_effect = lambda: calls.append(('up',))
        with patch('rlyeh_assistant.controller.check_identity', return_value={'foreground':42}), \
             patch('rlyeh_assistant.controller.cursor_position', return_value=(1500,500)):
            result = ctrl.click(20,30)
        self.assertEqual(calls, [('wait',.5),('down',(20,30)),('wait',.36),('up',),('wait',.16)])
        self.assertEqual(result['hold_ms'],360)

    def test_occlusion_evidence_uses_client_origin_and_actual_hit(self):
        ctrl=self.controller()
        details={}
        with patch('rlyeh_assistant.controller.check_identity',return_value={'origin':[7,49]}), \
             patch('rlyeh_assistant.controller.root_window_at',return_value=42) as hit:
            Controller._record_touch_target(ctrl,details,1169,620)
        hit.assert_called_once_with((1176,669))
        self.assertTrue(details['target_occluded_before'])

    def test_click_and_drag_do_not_borrow_physical_cursor(self):
        ctrl = self.controller()
        with patch('rlyeh_assistant.controller.check_identity', return_value={'foreground': 42,'outer':[0,0,1281,670]}), \
             patch('rlyeh_assistant.controller.cursor_position', return_value=(1500,500)), \
             patch('rlyeh_assistant.controller.set_cursor_position', side_effect=AssertionError('physical move')):
            ctrl.click(20, 30)
            ctrl.drag(20, 30, 100, 200)
        self.assertEqual(ctrl.native.post_touch_down.call_count, 2)
        self.assertEqual(ctrl.native.post_touch_up.call_count, 2)
        self.assertEqual(ctrl.native.post_input_text.call_args_list, [(("",),), (("",),)])
        self.assertFalse(ctrl.held)

    def test_failure_after_down_releases_contact(self):
        ctrl = self.controller()
        ctrl._touch_pause.side_effect = [None, RuntimeError('interrupted')]
        with patch('rlyeh_assistant.controller.check_identity', return_value={'foreground': 42,'outer':[0,0,1281,670]}), \
             patch('rlyeh_assistant.controller.cursor_position', return_value=(1500,500)):
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                ctrl.click(20, 30)
        ctrl.native.post_touch_up.assert_called_once()
        self.assertFalse(ctrl.held)

    def test_inactive_still_restores_window_if_touch_up_raises(self):
        ctrl = self.controller()
        ctrl.held = True
        ctrl.native.post_touch_up.side_effect = RuntimeError('release failed')
        with self.assertRaisesRegex(RuntimeError, 'release failed'):
            ctrl.inactive()
        ctrl.native.post_inactive.assert_called_once()

    def test_out_of_bounds_drag_sends_no_input(self):
        ctrl = self.controller()
        with patch('rlyeh_assistant.controller.check_identity', return_value={'foreground': 42}):
            with self.assertRaisesRegex(RuntimeError, 'outside_client'):
                ctrl.drag(10, 10, 1281, 200)
        ctrl.native.post_touch_down.assert_not_called()

    def test_cursor_over_game_rectangle_does_not_block_touch_or_move_it(self):
        ctrl = self.controller()
        with patch('rlyeh_assistant.controller.check_identity', return_value={'foreground':42,'outer':[0,0,1281,700]}), \
             patch('rlyeh_assistant.controller.cursor_position', return_value=(500,5)), \
             patch('rlyeh_assistant.controller.set_cursor_position') as move:
            ctrl.click(20,30)
        ctrl.native.post_touch_down.assert_called_once_with(20,30)
        ctrl.native.post_input_text.assert_called_once_with('')
        move.assert_not_called()

    def test_activation_failure_sends_no_touch(self):
        ctrl = self.controller()
        ctrl.native.post_input_text.side_effect = RuntimeError('activation_failed')
        with patch('rlyeh_assistant.controller.check_identity', return_value={'foreground':42}), \
             patch('rlyeh_assistant.controller.cursor_position', return_value=(1500,500)):
            with self.assertRaisesRegex(RuntimeError, 'activation_failed'):
                ctrl.click(20,30)
        ctrl.native.post_touch_down.assert_not_called()

    def test_foreground_game_sends_no_activation_or_touch(self):
        ctrl=self.controller()
        with patch('rlyeh_assistant.controller.check_identity',return_value={'foreground':7}), \
             patch('rlyeh_assistant.controller.cursor_position',return_value=(500,300)):
            with self.assertRaisesRegex(RuntimeError,'touch_requires_background'):
                ctrl.click(20,30)
        ctrl.native.post_input_text.assert_not_called()
        ctrl.native.post_touch_down.assert_not_called()

    def test_focus_switch_during_activation_wait_sends_no_touch(self):
        ctrl=self.controller()
        with patch('rlyeh_assistant.controller.check_identity',side_effect=[{'foreground':42},{'foreground':42},{'foreground':7}]), \
             patch('rlyeh_assistant.controller.cursor_position',return_value=(500,300)):
            with self.assertRaisesRegex(RuntimeError,'touch_requires_background'):
                ctrl.click(20,30)
        ctrl.native.post_input_text.assert_called_once_with('')
        ctrl.native.post_touch_down.assert_not_called()

    def test_native_touch_failure_does_not_fall_back_to_mouse(self):
        ctrl = self.controller()
        ctrl.native.post_touch_down.side_effect = RuntimeError('touch_unavailable')
        with patch('rlyeh_assistant.controller.check_identity', return_value={'foreground':42,'outer':[0,0,1281,670]}), \
             patch('rlyeh_assistant.controller.cursor_position', return_value=(1500,500)), \
             patch('rlyeh_assistant.controller.set_cursor_position') as move:
            with self.assertRaisesRegex(RuntimeError, 'touch_unavailable'):
                ctrl.click(20,30)
        ctrl.native.post_click.assert_not_called()
        move.assert_not_called()


if __name__ == '__main__':
    unittest.main()
