"""Offline execution invariants. No controller or desktop connection."""
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from rlyeh_assistant.controller import Controller
from rlyeh_assistant.fast_runtime import FastRunner, InputCancelled, run_batch
from rlyeh_assistant.policy import Action, NAVIGATION
from rlyeh_assistant.progress import RunProgress
from rlyeh_assistant.preflight import ScreenChecks
from rlyeh_assistant.recognizer import Recognition, Recognizer
from rlyeh_assistant.session_control import SessionControl
from rlyeh_assistant.vision import resource_file, normalize


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.frame = np.zeros((670, 1281, 3), np.uint8)
        self.ctrl = ctrl = object.__new__(Controller)
        ctrl.guard, ctrl.native = Mock(), Mock()
        ctrl.held, ctrl.lease = False, None
        ctrl.window = {'hwnd': 4, 'client': [1281, 670]}
        ctrl.input_method = 'AnchoredTouch'
        ctrl.screenshot = Mock(return_value=self.frame)
        ctrl._touch_pause, ctrl._hold_cursor, ctrl._record_touch_target = Mock(), Mock(), Mock()
        self.control = SessionControl()
        self.rec = Mock()
        self.rec.recognize.return_value = Recognition('ThemeTop', {})
        self.runner = FastRunner(self.root, ctrl, self.rec, ctrl.guard,
                                 {'reference_size': [1281, 670]}, Mock(),
                                 execute=True, allow_start=True, control=self.control)
        self.action = self.runner.plan('ThemeTop', self.frame)
        stack.enter_context(patch('rlyeh_assistant.controller.check_identity',
                                  return_value={'foreground': 42, 'origin': (0, 0)}))
        stack.enter_context(patch('rlyeh_assistant.controller.cursor_position', return_value=(0, 0)))
        stack.enter_context(patch('rlyeh_assistant.controller.set_cursor_position'))
        stack.enter_context(patch('rlyeh_assistant.fast_runtime.save_image'))
        stack.enter_context(patch('rlyeh_assistant.fast_runtime.time.sleep'))

    def test_pause_during_activation_or_cursor_lease_vetoes_click_and_drag(self):
        for mode in ('AnchoredTouch', 'SendMessageCursorLease'):
            for drag in (None, (640, 300)):
                with self.subTest(mode=mode, drag=drag):
                    self.ctrl.input_method = mode
                    self.control.paused = False
                    def pause(*args, **kwargs):
                        self.control.commands.put({'action': 'pause', 'sequence': self.control.sequence + 1})
                    self.ctrl._touch_pause.side_effect = self.ctrl._hold_cursor.side_effect = pause
                    with self.assertRaisesRegex(InputCancelled, 'manual'):
                        self.runner.deliver('ThemeTop', Action((640, 510), (), drag_to=drag))
                    self.assertTrue(self.control.paused)
                    self.assertIsNone(self.ctrl.lease)
                    self.ctrl.native.post_touch_down.assert_not_called()
                    self.ctrl.native.post_touch_up.assert_not_called()

    def test_pause_during_final_capture_is_also_observed(self):
        def capture():
            self.control.pause('manual')
            return self.frame
        self.ctrl.screenshot.side_effect = capture
        with self.assertRaisesRegex(InputCancelled, 'manual'):
            self.runner.deliver('ThemeTop', self.action)
        self.ctrl.native.post_touch_down.assert_not_called()

    def test_unexpected_popup_or_changed_target_never_gets_contact(self):
        self.rec.recognize.return_value = Recognition('BLOCKED', {})
        with self.assertRaisesRegex(InputCancelled, 'pre_click_state_changed'):
            self.runner.deliver('ThemeTop', self.action)
        self.rec.recognize.return_value = Recognition('ThemeTop', {})
        with self.assertRaisesRegex(InputCancelled, 'pre_click_target_changed'):
            self.runner.deliver('ThemeTop', Action((1, 1), self.action.targets))
        self.ctrl.native.post_touch_down.assert_not_called()

    def test_balance_disappearing_between_plan_and_down_prevents_consumption(self):
        self.rec.recognize.return_value = Recognition('NormalBattleDetail', {})
        self.runner.screen_checks = Mock()
        self.runner.screen_checks.check.side_effect = [{}, RuntimeError('tickets_exhausted')]
        preview = self.runner.plan('NormalBattleDetail', self.frame)
        with self.assertRaisesRegex(InputCancelled, 'tickets_exhausted'):
            self.runner.deliver('NormalBattleDetail', preview)
        self.ctrl.native.post_touch_down.assert_not_called()

    def test_positive_ticket_count_alone_never_enables_skip(self):
        checks = object.__new__(ScreenChecks)
        checks.use_skip_tickets = True
        checks.ticket_balance = Mock(return_value={'tickets': 5})
        patch = np.random.default_rng(42).integers(0, 255, (25, 40, 3), np.uint8)
        checks.skip_controls = [({'box': [x, 500, 40, 25]}, patch) for x in [1100, 1150]]
        self.frame[500:525,1100:1140] = patch
        with self.assertRaisesRegex(RuntimeError, 'skip_button_unrecognized'):
            checks.check('NormalBattleDetail', self.frame)
        self.frame[500:525,1150:1190] = patch
        self.assertEqual(checks.check('NormalBattleDetail', self.frame)['tickets'], 5)
        checks.use_skip_tickets = False
        self.assertEqual(checks.check('NormalBattleDetail', self.frame)['skip_tickets'], 'disabled')
        self.assertEqual(checks.ticket_balance.call_count, 2)

    def test_theme_corner_animation_does_not_move_to_another_card(self):
        self.rec.recognize.return_value = Recognition('ThemeSelect', {})
        self.runner.policy.strategy = Mock()
        self.runner.policy.strategy.selected_theme_point.side_effect = [(203, 511), (203, 506), (208, 511), (203, 530), (603, 511)]
        first = self.runner.plan('ThemeSelect', self.frame)
        self.runner.authorize('ThemeSelect', first)
        for _ in range(3):
            with self.assertRaisesRegex(InputCancelled, 'pre_click_target_changed'):
                self.runner.authorize('ThemeSelect', first)

    def test_pause_after_down_still_releases_contact(self):
        self.ctrl.native.post_touch_down.side_effect = lambda *_: self.control.pause('manual')
        self.runner.deliver('ThemeTop', self.action)
        self.ctrl.native.post_touch_down.assert_called_once()
        self.ctrl.native.post_touch_up.assert_called_once()
        self.assertFalse(self.ctrl.held)
        self.assertTrue(self.control.poll())

    def test_delivery_failure_does_not_commit_event_or_retry(self):
        action = Action((640, 394), ('EventChoiceSelected',), event=Mock())
        self.runner.plan = Mock(return_value=action)
        self.rec.recognize.return_value = Recognition('EventChoices', {})
        self.ctrl.native.post_touch_down.side_effect = RuntimeError('unknown_delivery')
        with self.assertRaisesRegex(RuntimeError, 'unknown_delivery'):
            self.runner.deliver('EventChoices', action)
        self.assertIsNone(self.runner.policy.pending_choice)
        self.ctrl.native.post_touch_down.assert_called_once()
        self.ctrl.native.post_touch_up.assert_called_once()

    def test_camera_pan_cancels_stale_plan_and_sends_only_settled_point(self):
        self.ctrl.input_method = 'Offline'
        old, moving, final = (Action((x,253), ('NormalBattleDetail',)) for x in (600,544,391))
        self.runner.plan = Mock(side_effect=[old, moving, final])
        self.runner.prepare_action = Mock(side_effect=[(moving,self.frame), (moving,self.frame), (final,self.frame)])
        self.runner.stable = Mock(side_effect=[('RouteMap',self.frame)] * 3 + [RuntimeError('done')])
        sent = []
        def submit(state, action):
            if action == moving:
                raise InputCancelled('pre_click_target_changed:RouteMap')
            sent.append(action.point)
        self.runner.deliver = Mock(side_effect=submit)
        with self.assertRaisesRegex(RuntimeError, 'done'):
            self.runner.run_once('map', max_actions=4)
        self.assertEqual(sent, [(391,253)])
        self.assertEqual(self.runner.stable.call_args_list[1].kwargs['targets'], NAVIGATION)
        with self.assertRaisesRegex(RuntimeError, 'pre_click_target_changed'):
            self.runner.recheck_map(3)

    def test_map_recheck_can_finish_on_detail_without_replaying_route(self):
        # The live sequence after PostBattleRelic: moving map, unreadable
        # frame, then a stable event panel. Never issue the stale map click.
        self.rec.recognize.side_effect = [Recognition(s, {}) for s in
                                          ('RouteMap','UNKNOWN','EventDetail','EventDetail')]
        with patch('rlyeh_assistant.fast_runtime.time.sleep'):
            state, image, attempts = self.runner.recheck_map(1)
        self.assertEqual((state, attempts), ('EventDetail', 0))
        self.assertEqual(self.runner.plan(state, image).point, (1179,554))
        self.assertEqual(self.ctrl.native.mock_calls, [])
        self.assertEqual(self.rec.recognize.call_count, 4)

    def test_map_recheck_rejects_unrelated_screen(self):
        self.rec.recognize.return_value = Recognition('ThemeSelect', {})
        with patch('rlyeh_assistant.fast_runtime.time.sleep'), self.assertRaisesRegex(RuntimeError,'unexpected_transition'):
            self.runner.recheck_map(0)
        self.assertFalse(self.runner.map_in_motion('pre_click_state_changed:RouteMap->ThemeSelect'))
        self.assertFalse(self.runner.map_in_motion('pre_click_state_changed:RouteMap->BLOCKED'))
        self.assertTrue(self.runner.map_in_motion('pre_click_state_changed:RouteMap->EventDetail'))

    def test_return_without_result_stops_finite_and_unlimited(self):
        self.ctrl.input_method = 'Offline'
        for count in (2, None):
            stream = iter(['BattleVictory', 'ChallengeLevelUp', 'ThemeSelect'])
            self.runner.stable = Mock(side_effect=lambda *a, **kw: (next(stream), self.frame))
            self.runner.deliver = Mock()
            self.runner.prepare_action = Mock(side_effect=lambda s: (self.runner.plan(s, self.frame), self.frame))
            gap, log = Mock(), Mock()
            with self.assertRaisesRegex(RuntimeError, 'returned_without_result'):
                run_batch(count, lambda i: self.runner.run_once(str(i)), gap, log)
            self.assertEqual([call.args[0] for call in self.runner.deliver.call_args_list],
                             ['BattleVictory', 'ChallengeLevelUp'])
            gap.assert_not_called()
            log.assert_not_called()

    def test_manual_resume_cannot_lose_active_run(self):
        self.ctrl.input_method = 'Offline'
        self.control.pause('manual')
        self.runner.manual_pause = Mock(return_value=('ThemeTop', self.frame))
        with self.assertRaisesRegex(RuntimeError, 'returned_without_result'):
            self.runner.run_once('resume', initial=('RouteMap', self.frame))
        self.ctrl.native.post_click.assert_not_called()

    def test_unexpected_identified_state_is_not_a_transition(self):
        self.rec.recognize.return_value = Recognition('ThemeTop', {})
        with self.assertRaisesRegex(RuntimeError, 'unexpected_transition'):
            self.runner.stable(float('inf'), ('BattleAuto',), 'NormalBattleDetail', self.frame)

    def test_result_is_consumed_once_and_entry_requires_a_return(self):
        progress = RunProgress()
        for state in ('RunResult', 'ChallengeLevelUp'):
            self.assertFalse(progress.observe(state))
        self.assertTrue(progress.observe('ThemeTop'))
        with self.assertRaisesRegex(RuntimeError, 'run_already_complete'):
            progress.observe('ThemeTop')
        progress = RunProgress()
        progress.observe('RunResult')
        with self.assertRaisesRegex(RuntimeError, 'unexpected_after_result'):
            progress.observe('DifficultySelect')
        progress = RunProgress()
        progress.delivered('DifficultySelect')
        with self.assertRaisesRegex(RuntimeError, 'returned_without_result'):
            progress.observe('ThemeSelect')

    def test_profiles_do_not_mix_source_and_packaged_files(self):
        self.assertEqual(resource_file(self.root, 'profile.json').parent.name, 'fixtures-private')
        (self.root / 'resources').mkdir()
        for name in ('strategy.json', 'preflight.json', 'profile.json'):
            self.assertEqual(resource_file(self.root, name), self.root / 'resources' / name)

    def test_ambiguous_modes_do_not_use_declaration_order(self):
        rec = object.__new__(Recognizer)
        pair = ['ThemeTop', 'ThemeTopResume']
        scores = {'ThemeTop': [.97], 'ThemeTopResume': [.96]}
        self.assertEqual(rec._resolve_variants(pair, scores), pair)
        scores['ThemeTopResume'] = [.85]
        self.assertEqual(rec._resolve_variants(pair[::-1], scores), ['ThemeTop'])
        self.assertEqual(rec._resolve_variants(['ExceedDetail', 'BossDetail'],
                         {'ExceedDetail': [.97], 'BossDetail': [.85]}), ['ExceedDetail'])

    def test_depart_button_accepts_only_the_enabled_artwork(self):
        checks = object.__new__(ScreenChecks)
        checks.root = self.root
        checks.spec = {'screen_checks': {'DeckSelect': [
            dict(box=[1147,606,51,29], hover_center=[1169,620], template='button.png',
                 name='depart_button', max_mae=12)]}}
        cv2.putText(self.frame, 'Go', (1150,630), cv2.FONT_HERSHEY_SIMPLEX,
                    1, (255,255,255), 2, cv2.LINE_AA)
        template = self.frame[606:635,1147:1198]
        with patch('rlyeh_assistant.preflight.read_image', return_value=template):
            for scale in (1, 1.04):
                image = cv2.warpAffine(self.frame, cv2.getRotationMatrix2D((1169,620),0,scale),
                                       (1281,670), flags=cv2.INTER_CUBIC)
                self.assertEqual(checks.check('DeckSelect',image)['depart_button'], 'matched')
                with self.assertRaisesRegex(RuntimeError, 'depart_unavailable'):
                    checks.check('DeckSelect', image // 3)

    def test_map_texture_is_not_an_event_choice(self):
        from rlyeh_assistant.events import rows
        noise = np.random.default_rng(22).integers(15, 110, self.frame.shape, dtype=np.uint8)
        self.assertEqual(rows(noise), [])

    def test_hovered_button_keeps_other_state_requirements(self):
        directory = self.root / 'fixtures-private' / 'image'
        directory.mkdir(parents=True)
        for name, p in (('next', (1152, 598)), ('title', (144, 30))):
            x, y = p
            cv2.putText(self.frame, name, (x-50, y+11), cv2.FONT_HERSHEY_SIMPLEX,
                        1, (255, 255, 255), 2, cv2.LINE_AA)
            crop = self.frame[y-22:y+22, x-84:x+83]
            (directory / (name + '.png')).write_bytes(cv2.imencode('.png', crop)[1].tobytes())
        anchors = [dict(template='next.png', box=[1068,576,167,44], hover_center=[1152,598]),
                   dict(template='title.png', box=[60,8,167,44])]
        profile = dict(reference_size=[1281,670], states={'BomSelect': dict(anchors=anchors)})
        rec = Recognizer(self.root, None, None, profile)
        enlarged = cv2.warpAffine(self.frame, cv2.getRotationMatrix2D((1152,598), 0, 1.04),
                                  (1281,670), flags=cv2.INTER_CUBIC)
        self.frame[550:] = enlarged[550:]
        self.assertEqual(rec.recognize(self.frame, [1281,670]).state, 'BomSelect')
        self.frame[:70] = 0
        self.assertEqual(rec.recognize(self.frame, [1281,670]).state, 'UNKNOWN')

    def test_dimmed_or_wrong_sized_capture_is_not_a_button(self):
        directory = self.root / 'fixtures-private' / 'image'
        directory.mkdir(parents=True)
        block = np.random.default_rng(11).integers(0, 256, (30, 116, 3), dtype=np.uint8)
        (directory / 'button.png').write_bytes(cv2.imencode('.png', block)[1].tobytes())
        anchor = dict(box=[1080, 551, 116, 30], template='button.png')
        profile = dict(reference_size=[1281, 670], states={'ThemeTop': dict(anchors=[anchor])})
        self.frame[551:581,1080:1196] = block
        rec = Recognizer(self.root, None, None, profile)
        self.assertEqual(rec.recognize(self.frame, [1281, 670]).state, 'ThemeTop')
        dim = normalize((self.frame * .45).astype('uint8'), (1280, 670))
        self.assertEqual(rec.recognize(dim, [1280, 670]).state, 'UNKNOWN')
        with self.assertRaisesRegex(RuntimeError, 'capture_not_client_sized'):
            rec.recognize(dim, [1281, 670])
