import json
import sys
import tempfile
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from rlyeh_assistant.session_control import SessionControl, validate_resume, user_at_game
from rlyeh_assistant.policy import FastPolicy, Action
from rlyeh_assistant.preflight import ScreenChecks, runtime_profile
from rlyeh_assistant.fast_runtime import FastRunner, run_batch
from rlyeh_assistant.recognizer import Recognition
from rlyeh_assistant.gui_process import Worker
from rlyeh_assistant.safety import StopGuard


class FeatureTests(unittest.TestCase):
    def test_touch_shop_ignores_covered_cursor_but_detects_game_interaction(self):
        info = dict(hwnd=1, foreground=2, origin=[0,0], client=[1281,670])
        with patch('rlyeh_assistant.window.check_identity',return_value=info), \
             patch('rlyeh_assistant.window.cursor_position',return_value=(500,300)), \
             patch('rlyeh_assistant.window.root_window_at',return_value=2) as hit:
            self.assertFalse(user_at_game({},allow_covered_cursor=True))
            self.assertFalse(user_at_game({}))  # Hover alone is not interaction.
            hit.return_value=1
            self.assertFalse(user_at_game({},allow_covered_cursor=True))
            hit.return_value=2;info['foreground']=1
            self.assertTrue(user_at_game({},allow_covered_cursor=True))

    def test_skip_off_only_changes_normal_battle_execution(self):
        on,off=FastPolicy(),FastPolicy(use_skip_tickets=False)
        self.assertEqual(on.choose('NormalBattleDetail',None).point,(1180,552))
        self.assertEqual(off.choose('NormalBattleDetail',None).targets,('BattleAuto',))
        for state in ('SpecialBattleDetail','BossDetail','BattleAuto','RogueShop'):
            self.assertEqual(on.choose(state,None),off.choose(state,None))

    def test_skip_off_does_not_require_positive_tickets(self):
        checks=object.__new__(ScreenChecks)
        checks.use_skip_tickets=False
        checks.ticket_balance=Mock(side_effect=RuntimeError('tickets_exhausted'))
        report=checks.check('NormalBattleDetail',np.zeros((670,1281,3),np.uint8))
        self.assertEqual(report['skip_tickets'],'disabled')
        checks.ticket_balance.assert_not_called()
        checks.use_skip_tickets=True
        with self.assertRaisesRegex(RuntimeError,'tickets_exhausted'):
            checks.check('NormalBattleDetail',np.zeros((670,1281,3),np.uint8))

    def test_skip_off_profile_keeps_victory_rules_and_original_untouched(self):
        original=json.loads((ROOT/'resources/profile.json').read_text())
        changed=runtime_profile(original,False)
        self.assertEqual(len(original['states']['NormalBattleDetail']['anchors']),4)
        self.assertEqual(len(changed['states']['NormalBattleDetail']['anchors']),2)
        for key in ('BattleVictory','BattleVictoryHover'):
            self.assertEqual(original['states'][key],changed['states'][key])

    def test_commands_are_idempotent_and_shop_pause_survives_old_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'command.json';control=SessionControl(p)
            p.write_text(json.dumps({'sequence':1,'action':'pause'}));self.assertTrue(control.poll())
            p.write_text(json.dumps({'sequence':2,'action':'resume'}));self.assertFalse(control.poll())
            control.pause('shop_interaction');self.assertTrue(control.poll())
            p.write_text(json.dumps({'sequence':3,'action':'resume'}));self.assertFalse(control.poll())

    def test_resume_cannot_silently_count_manual_abandon_as_completion(self):
        validate_resume('RogueShop','RouteMap')
        validate_resume('RogueShop','ThemeTop')

    def test_pause_excludes_elapsed_time_but_keeps_stop_checks(self):
        guard=object.__new__(StopGuard)
        guard.deadline=200;guard.paused_seconds=0;guard.deadline_suspended=False;guard.check=Mock()
        with patch('rlyeh_assistant.safety.time.monotonic',side_effect=[100,135]):
            with guard.suspend_deadline():
                self.assertTrue(guard.deadline_suspended)
        self.assertEqual(guard.deadline,235)
        self.assertEqual(guard.paused_seconds,35)
        self.assertFalse(guard.deadline_suspended)
        guard.check.assert_called_once()

    def test_gui_passes_skip_shop_and_resume_to_owned_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            worker=Worker(Path(tmp))
            with patch('rlyeh_assistant.gui_process.subprocess.Popen') as popen,patch('rlyeh_assistant.gui_process.threading.Thread'):
                popen.return_value.pid=1234
                worker.start(2,use_skip_tickets=False,shop_wait=30,resume=True)
            args=popen.call_args.args[0]
            self.assertIn('--no-skip-tickets',args)
            self.assertIn('--resume',args);self.assertNotIn('--start',args)
            self.assertEqual(args[args.index('--shop-wait')+1],'30')
            self.assertEqual(args[args.index('--input-method')+1], 'AnchoredTouch')

    def test_gui_retains_explicit_legacy_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            worker=Worker(Path(tmp))
            with patch('rlyeh_assistant.gui_process.subprocess.Popen') as popen,patch('rlyeh_assistant.gui_process.threading.Thread'):
                popen.return_value.pid=1234
                worker.start(1,input_method='SendMessageCursorLease')
            args=popen.call_args.args[0]
            self.assertEqual(args[args.index('--input-method')+1], 'SendMessageCursorLease')

    def test_foreground_touch_pauses_gui_without_clicking_and_cli_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctrl=Mock(input_method='AnchoredTouch',window={'hwnd':7})
            control=SessionControl(Path(tmp)/'test.control.json')
            runner=FastRunner(Path(tmp),ctrl,Mock(),Mock(),{},Mock(),control=control)
            with patch('rlyeh_assistant.fast_runtime.check_identity',return_value={'foreground':7}):
                runner.pause_for_game_foreground()
                self.assertTrue(control.paused);self.assertEqual(control.reason,'game_foreground')
                runner.control=SessionControl()
                with self.assertRaisesRegex(RuntimeError,'touch_requires_background'):
                    runner.pause_for_game_foreground()
            ctrl.click.assert_not_called()

    def test_pause_resume_preserves_exact_two_completions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'local').mkdir()
            image=np.zeros((670,1281,3),np.uint8);state=['RogueShop']
            control=SessionControl();control.pause('manual')
            guard=Mock();guard.suspend_deadline.side_effect=lambda:nullcontext()
            ctrl=Mock(window={'client':[1281,670]});ctrl.screenshot.return_value=image
            recog=Mock();recog.recognize.side_effect=lambda *_:Recognition(state[0],{})
            events=[]
            def log(event,**fields):
                events.append(event)
                if event=='PAUSED':
                    state[0]='RouteMap';control.paused=False
            runner=FastRunner(root,ctrl,recog,guard,{'reference_size':[1281,670]},log,
                              execute=True,allow_start=True,control=control)
            runner.policy.choose=lambda s,_:Action((10,10),('ThemeSelect',) if s=='RunResult' else ('RunResult',))
            def click(*_, before_contact):
                before_contact()
                state[0]='ThemeSelect' if state[0]=='RunResult' else 'RunResult'
                return {}
            ctrl.click.side_effect=click
            with patch('rlyeh_assistant.fast_runtime.time.sleep'):
                completed=run_batch(2,lambda i:runner.run_once(str(i),require_fresh=i>1),Mock(),log)
            self.assertEqual(completed,2)
            self.assertEqual(events.count('PAUSED'),1)
            self.assertEqual(events.count('RUN_COMPLETE'),2)
            self.assertEqual(ctrl.click.call_count,4)
            self.assertFalse(runner.pending.exists())

    def test_shop_interaction_latches_pause_and_never_exits_shop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'local').mkdir()
            image=np.zeros((670,1281,3),np.uint8)
            control=SessionControl();guard=Mock();guard.suspend_deadline.side_effect=lambda:nullcontext()
            ctrl=Mock(window={'client':[1281,670]});ctrl.screenshot.return_value=image
            recog=Mock();recog.recognize.return_value=Recognition('RogueShop',{})
            runner=FastRunner(root,ctrl,recog,guard,{'reference_size':[1281,670]},Mock(),
                              execute=True,control=control,shop_wait=30)
            runner.manual_pause=Mock(return_value=('RouteMap',image))
            with patch('rlyeh_assistant.fast_runtime.user_at_game',return_value=True):
                state,_=runner.wait_at_shop(image)
            self.assertEqual(state,'RouteMap');self.assertTrue(control.paused)
            self.assertTrue(runner.shop_waited)
            ctrl.click.assert_not_called()

    def test_shop_timeout_returns_only_after_recheck_and_does_not_repeat_wait(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'local').mkdir()
            image=np.zeros((670,1281,3),np.uint8)
            control=SessionControl();guard=Mock();guard.suspend_deadline.side_effect=lambda:nullcontext()
            ctrl=Mock(window={'client':[1281,670]});ctrl.screenshot.return_value=image
            recog=Mock();recog.recognize.return_value=Recognition('RogueShop',{})
            runner=FastRunner(root,ctrl,recog,guard,{'reference_size':[1281,670]},Mock(),
                              execute=True,control=control,shop_wait=30)
            runner.stable=Mock(return_value=('RogueShop',image))
            with patch('rlyeh_assistant.fast_runtime.user_at_game',return_value=False),patch('rlyeh_assistant.fast_runtime.time.monotonic',side_effect=[100,131,132]):
                state,_=runner.wait_at_shop(image)
            self.assertEqual(state,'RogueShop');self.assertTrue(runner.shop_waited)
            self.assertFalse(control.paused);runner.stable.assert_called_once()
            ctrl.click.assert_not_called()


if __name__=='__main__':unittest.main()
