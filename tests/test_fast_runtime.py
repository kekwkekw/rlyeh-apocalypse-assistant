import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from rlyeh_assistant.fast_runtime import FastRunner, run_batch
from rlyeh_assistant.recognizer import Recognition
from rlyeh_assistant.policy import Action


class BatchTests(unittest.TestCase):
    def test_exactly_two_completions_and_one_gap(self):
        once, gap, log = Mock(return_value=True), Mock(), Mock()
        self.assertEqual(run_batch(2, once, gap, log), 2)
        self.assertEqual([x.args[0] for x in once.call_args_list], [1, 2])
        gap.assert_called_once_with(1)
        self.assertEqual(log.call_args.args[0], 'BATCH_COMPLETE')

    def test_failure_never_starts_next_run(self):
        once, gap = Mock(side_effect=RuntimeError('unknown')), Mock()
        with self.assertRaisesRegex(RuntimeError, 'unknown'):
            run_batch(2, once, gap, Mock())
        once.assert_called_once_with(1)
        gap.assert_not_called()

    def test_stop_during_gap_prevents_next_run(self):
        once = Mock(return_value=True)
        with self.assertRaisesRegex(RuntimeError, 'stop'):
            run_batch(2, once, Mock(side_effect=RuntimeError('stop')), Mock())
        once.assert_called_once_with(1)

    def test_dry_run_is_not_a_completion(self):
        once, gap, log = Mock(return_value=False), Mock(), Mock()
        self.assertEqual(run_batch(2, once, gap, log), 0)
        once.assert_called_once_with(1)
        gap.assert_not_called()
        log.assert_not_called()

    def test_zero_and_negative_batches_rejected(self):
        for count in [0, -1]:
            once = Mock()
            with self.assertRaises(ValueError):
                run_batch(count, once, Mock(), Mock())
            once.assert_not_called()


class PreClickTests(unittest.TestCase):
    def test_foreground_switch_before_contact_pauses_without_stale_pending(self):
        from rlyeh_assistant.controller import TouchRequiresBackground
        from rlyeh_assistant.session_control import SessionControl
        self.runner.control=SessionControl(self.root/'commands.json')
        self.runner.stable=Mock(return_value=('ThemeTop',self.image))
        self.recog.recognize.return_value=Recognition('ThemeTop',{})
        self.ctrl.click.side_effect=TouchRequiresBackground('touch_requires_background')
        self.runner.manual_pause=Mock(side_effect=RuntimeError('test_pause_boundary'))
        with self.assertRaisesRegex(RuntimeError,'test_pause_boundary'):
            self.runner.run_once('test')
        self.assertTrue(self.runner.control.paused)
        self.assertFalse(self.runner.pending.exists())
        self.ctrl.click.assert_called_once()
        self.runner.manual_pause.assert_called_once_with('ThemeTop')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'local').mkdir()
        self.image = np.zeros((670, 1281, 3), np.uint8)
        self.ctrl = Mock(window={'client': [1281,670]})
        self.ctrl.screenshot.return_value = self.image
        self.ctrl.click.return_value = {}
        self.recog = Mock()
        self.runner = FastRunner(self.root, self.ctrl, self.recog, Mock(),
                                 {'reference_size': [1281,670]}, Mock(), execute=True, allow_start=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_battle_fade_reobserves_without_clicking_then_finds_result(self):
        from rlyeh_assistant.fast_runtime import Reobserve
        self.recog.recognize.return_value=Recognition('UNKNOWN',{})
        with self.assertRaises(Reobserve):self.runner.prepare_action('BattleAuto')
        self.ctrl.click.assert_not_called()
        self.recog.recognize.side_effect=[Recognition(s,{}) for s in ('UNKNOWN','BattleVictory','BattleVictory')]
        with patch('rlyeh_assistant.fast_runtime.time.sleep'):
            state,_=self.runner.stable(__import__('time').monotonic()+2)
        self.assertEqual(state,'BattleVictory');self.ctrl.click.assert_not_called()

    def test_battle_blocked_popup_still_cancels_action(self):
        self.recog.recognize.return_value=Recognition('BLOCKED',{})
        with self.assertRaisesRegex(RuntimeError,'pre_click_state_changed'):
            self.runner.prepare_action('BattleAuto')
        self.ctrl.click.assert_not_called()

    def test_theme_select_reobserves_without_clicking_then_recovers(self):
        from rlyeh_assistant.fast_runtime import Reobserve
        self.recog.recognize.return_value = Recognition('ThemeSelect', {})
        self.runner.policy.choose = Mock(side_effect=[
            RuntimeError('selected_theme_not_visible'),
            RuntimeError('selected_theme_ambiguous'),
            Action((200, 510), ('ThemeTop',)),
        ])
        with self.assertRaises(Reobserve):
            self.runner.prepare_action('ThemeSelect')
        with self.assertRaises(Reobserve):
            self.runner.prepare_action('ThemeSelect')
        action, _ = self.runner.prepare_action('ThemeSelect')
        self.assertEqual(action.point, (200, 510))
        self.assertEqual(self.runner.theme_select_retries, 0)
        self.ctrl.click.assert_not_called()

    def test_theme_select_stops_after_bounded_reobservations(self):
        from rlyeh_assistant.fast_runtime import Reobserve
        self.recog.recognize.return_value = Recognition('ThemeSelect', {})
        self.runner.policy.choose = Mock(side_effect=RuntimeError('selected_theme_not_visible'))
        for _ in range(3):
            with self.assertRaises(Reobserve):
                self.runner.prepare_action('ThemeSelect')
        with self.assertRaisesRegex(RuntimeError, 'selected_theme_not_visible'):
            self.runner.prepare_action('ThemeSelect')
        self.assertEqual(self.runner.theme_select_retries, 0)
        self.ctrl.click.assert_not_called()

    def test_event_transient_unknown_and_unconfirmed_reobserve_then_recover(self):
        from rlyeh_assistant.fast_runtime import Reobserve
        # Transient UNKNOWN during EventChoices reobserves without clicking.
        self.recog.recognize.return_value = Recognition('UNKNOWN', {})
        with self.assertRaises(Reobserve):
            self.runner.prepare_action('EventChoices')
        self.assertEqual(self.runner.event_retries, 1)
        self.ctrl.click.assert_not_called()
        # BLOCKED during EventChoices cancels immediately without retrying.
        self.recog.recognize.return_value = Recognition('BLOCKED', {})
        with self.assertRaisesRegex(RuntimeError, 'pre_click_state_changed:EventChoices->BLOCKED'):
            self.runner.prepare_action('EventChoices')
        self.assertEqual(self.runner.event_retries, 0)
        self.ctrl.click.assert_not_called()
        # Unconfirmed event selection reobserves up to 3 times, then stops on 4th failure.
        self.recog.recognize.return_value = Recognition('EventChoiceSelected', {})
        self.runner.policy.choose = Mock(side_effect=RuntimeError('event_selection_not_confirmed'))
        for _ in range(3):
            with self.assertRaises(Reobserve):
                self.runner.prepare_action('EventChoiceSelected')
        with self.assertRaisesRegex(RuntimeError, 'event_selection_not_confirmed'):
            self.runner.prepare_action('EventChoiceSelected')
        self.assertEqual(self.runner.event_retries, 0)
        self.ctrl.click.assert_not_called()

    def test_confirmation_rechecks_same_intent_without_repeating_input(self):
        from rlyeh_assistant.fast_runtime import Reobserve
        self.recog.recognize.return_value = Recognition('EventChoiceSelected', {})
        intent = self.runner.policy.pending_choice = object()
        self.runner.policy.choose = Mock(side_effect=RuntimeError('event_selection_mismatch'))
        for _ in range(3):
            with self.assertRaises(Reobserve):
                self.runner.prepare_action('EventChoiceSelected')
            self.assertIs(self.runner.policy.pending_choice, intent)
        with self.assertRaisesRegex(RuntimeError, 'event_selection_mismatch'):
            self.runner.prepare_action('EventChoiceSelected')
        self.ctrl.click.assert_not_called()

    def test_map_restarts_timer_after_transient_unknown_with_identical_cells(self):
        self.runner.policy.strategy = Mock()
        self.runner.policy.strategy.route_point.side_effect = [None, RuntimeError('unrecognized_route_node')] + [None]*30
        self.recog.recognize.return_value = Recognition('RouteMap', {})
        with patch('rlyeh_assistant.fast_runtime.available_cells', return_value=[(412,172),(369,335),(331,498)]), \
             patch('rlyeh_assistant.fast_runtime.time.sleep'), \
             patch('rlyeh_assistant.fast_runtime.time.monotonic', side_effect=iter(i*.2 for i in range(100))):
            state, _ = self.runner.stable(10, ('RouteMap',), 'RelicReward')
        self.assertEqual(state, 'RouteMap')
        self.assertGreaterEqual(self.ctrl.screenshot.call_count, 5)
        self.ctrl.click.assert_not_called()

    def test_map_hud_waits_for_node_positions_to_settle(self):
        import time
        self.runner.policy.strategy = Mock()
        self.recog.recognize.return_value = Recognition('RouteMap', {})
        with patch('rlyeh_assistant.fast_runtime.available_cells',
                   side_effect=[[(600,253)],[(450,253)]] + [[(389,253)]]*8), \
             patch('rlyeh_assistant.fast_runtime.time.sleep'), \
             patch('rlyeh_assistant.fast_runtime.time.monotonic', side_effect=iter(i*.25 for i in range(100))):
            state, _ = self.runner.stable(20)
        self.assertEqual(state, 'RouteMap')
        self.assertGreaterEqual(self.ctrl.screenshot.call_count, 4)
        self.ctrl.click.assert_not_called()

    def test_popup_between_recognition_and_click_cancels_action(self):
        for state in ['UNKNOWN', 'BLOCKED', 'Home']:
            self.runner.stable = Mock(return_value=('ThemeTop', self.image))
            self.recog.recognize.return_value = Recognition(state, {})
            with self.assertRaisesRegex(RuntimeError, 'pre_click_state_changed'):
                self.runner.run_once('test')
            self.ctrl.click.assert_not_called()
            self.assertFalse(self.runner.pending.exists())

    def test_popup_after_click_never_retries(self):
        self.recog.recognize.side_effect = [Recognition(s,{}) for s in ['ThemeTop','ThemeTop','ThemeTop','BLOCKED']]
        with patch('rlyeh_assistant.fast_runtime.time.sleep'):
            with self.assertRaisesRegex(RuntimeError, 'blocked_screen'):
                self.runner.run_once('test')
        self.ctrl.click.assert_called_once()
        self.assertFalse(self.runner.pending.exists())

    def test_old_pending_does_not_block_current_run(self):
        self.runner.pending.write_text('invalid historical JSON')
        self.runner.stable = Mock(return_value=('RunResult', self.image))
        self.recog.recognize.return_value = Recognition('RunResult', {})
        self.runner.execute = False
        self.assertFalse(self.runner.run_once('test', require_fresh=False))
        self.assertFalse(self.runner.pending.exists())

    def test_two_runner_lifecycles_reset_result_and_stop_at_limit(self):
        # Condensed virtual policy tests completion boundaries, not game rules.
        current = ['ThemeTop']
        self.recog.recognize.side_effect = lambda *_: Recognition(current[0], {})
        def click(*_, before_contact):
            before_contact()
            current[0] = 'ThemeSelect' if current[0] == 'RunResult' else 'RunResult'
            return {}
        self.ctrl.click.side_effect = click
        self.runner.policy.choose = lambda state, _: Action((10,10), ('ThemeSelect',) if state == 'RunResult' else ('RunResult',))
        with patch('rlyeh_assistant.fast_runtime.time.sleep'):
            completed = run_batch(2, lambda i: self.runner.run_once(f'run-{i}', require_fresh=True), Mock(), Mock())
        self.assertEqual(completed, 2)
        self.assertEqual(self.ctrl.click.call_count, 4)
        self.assertEqual(current[0], 'ThemeSelect')
        self.assertEqual(sum(c.args[0] == 'RUN_COMPLETE' for c in self.runner.log.call_args_list), 2)
        self.assertFalse(self.runner.pending.exists())


if __name__ == '__main__':
    unittest.main()
