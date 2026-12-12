import io,json,os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from contextlib import nullcontext
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from rlyeh_assistant.app_data import data_home,save_settings,load_settings,positive_count,prune_diagnostics
from rlyeh_assistant.gui_process import Worker,reason_text,status_text
from rlyeh_assistant.session_control import SessionControl
from rlyeh_assistant.fast_runtime import FastRunner,RetryNavigation
from rlyeh_assistant.preflight import ScreenChecks,runtime_profile
from rlyeh_assistant.controller import Controller
from rlyeh_assistant.recognizer import Recognition
from rlyeh_assistant.help_view import render_document
from rlyeh_assistant.ipc import StopSignal

class UsabilityTests(unittest.TestCase):
    def test_settings_roundtrip_preserves_skip_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(save_settings(tmp,{'skip_tickets':False,'count':'20'}));self.assertFalse(load_settings(tmp)['skip_tickets'])
            self.assertEqual(load_settings(tmp)['count'],'20')
    def test_count_has_user_message_and_no_arbitrary_upper_limit(self):
        for value in ('','abc','0','-1'):
            with self.assertRaisesRegex(ValueError,'1 이상의 정수'):positive_count(value)
        self.assertEqual(positive_count('1000'),1000)
    def test_retention_never_removes_fixtures_or_old_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=data_home(tmp)
            for sub in ('runtime/logs','captures','gui'):(home/sub).mkdir(parents=True,exist_ok=True)
            old=home/'runtime/logs/old.log';old.write_text('old');os.utime(old,(0,0))
            evidence=home/'captures/evidence.png';evidence.write_text('keep');os.utime(evidence,(0,0))
            self.assertEqual(prune_diagnostics(tmp),1);self.assertTrue(evidence.exists())
    def test_stop_works_with_unwritable_files(self):
        worker=Worker(ROOT);worker.process=Mock();worker.process.poll.return_value=None
        worker.stop_path=Mock();worker.stop_path.write_text.side_effect=PermissionError()
        worker.stop_signal=Mock();worker._record=Mock()
        self.assertTrue(worker.stop());worker.stop_signal.set.assert_called_once();worker.stop_path.write_text.assert_not_called()
    def test_stop_pipe_fallback_is_visible_and_does_not_throw(self):
        worker=Worker(ROOT);worker.process=Mock();worker.process.poll.return_value=None;worker.stop_signal=Mock();worker.stop_signal.set.side_effect=RuntimeError()
        worker._record=Mock();self.assertTrue(worker.stop());self.assertIn('stop',worker.process.stdin.write.call_args.args[0])
    def test_pause_command_uses_pipe_when_disk_unavailable(self):
        worker=Worker(ROOT);worker.process=Mock();worker.process.poll.return_value=None;worker._record=Mock()
        worker.control_path=Mock();worker.control_path.with_suffix.side_effect=PermissionError()
        self.assertTrue(worker.set_paused(False,{'use_skip_tickets':False}))
        self.assertIn('false',worker.process.stdin.write.call_args.args[0]);worker.control_path.with_suffix.assert_not_called()
    def test_event_stop_cross_handle(self):
        import uuid
        signal=StopSignal('Local\\RAA.Stop.'+uuid.uuid4().hex);reader=StopSignal(signal.name,create=False)
        try:self.assertFalse(reader.is_set());signal.set();self.assertTrue(reader.is_set())
        finally:reader.close();signal.close()
    def test_pause_option_apply_does_not_change_batch_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            control=SessionControl(Path(tmp)/'control.json');control.pause('tickets_exhausted')
            control.commands.put({'sequence':1,'action':'resume','options':dict(difficulty='normal',priority=['special','normal','event','exceed'],blessing='middle',event_position='bottom',use_skip_tickets=False,shop_wait=30)})
            self.assertFalse(control.poll())
            runner=FastRunner(ROOT,Mock(),Mock(),Mock(),{},Mock(),control=control,screen_checks=Mock())
            runner.apply_options();self.assertFalse(runner.policy.use_skip_tickets);self.assertEqual(runner.shop_wait,30);self.assertEqual(runner.policy.strategy.blessing,'middle')
    def test_legacy_resume_fits_before_cursor_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            control=SessionControl(Path(tmp)/'c');control.paused=False
            ctrl=Mock(input_method='SendMessageCursorLease',window={'hwnd':10,'pid':20,'executable':'game','client':[1293,783]})
            guard=Mock();guard.suspend_deadline.return_value=nullcontext()
            runner=FastRunner(ROOT,ctrl,Mock(),guard,{},Mock(),control=control)
            runner.stable=Mock(return_value=('RelicReward',None))
            def cursor(window):self.assertEqual(window['client'],[1281,670]);return False
            with patch('rlyeh_assistant.fast_runtime.fit_game_client',return_value=(dict(ctrl.window,client=[1281,670]),True)),patch('rlyeh_assistant.fast_runtime.cursor_in_game',side_effect=cursor):
                self.assertEqual(runner.manual_pause('RelicReward')[0],'RelicReward')
    def test_capture_recovers_one_stale_size_without_input(self):
        ctrl=object.__new__(Controller);ctrl.window={'client':[1281,670]};ctrl.native=Mock();ctrl.guard=Mock()
        job1=Mock();job1.get.return_value=np.zeros((783,1293,3),np.uint8)
        job2=Mock();job2.get.return_value=np.zeros((670,1281,3),np.uint8)
        ctrl.guard.wait.side_effect=[job1,job2]
        with patch('rlyeh_assistant.controller.check_identity'),patch('rlyeh_assistant.controller.time.sleep'):
            self.assertEqual(ctrl.screenshot().shape,(670,1281,3))
        ctrl.native.post_touch_down.assert_not_called()
    def test_capture_reconnects_on_third_read_and_never_sends_input(self):
        ctrl=object.__new__(Controller);ctrl.window={'client':[1281,670]};ctrl.native=Mock();ctrl.guard=Mock()
        connected=Mock();good=Mock();good.get.return_value=np.zeros((670,1281,3),np.uint8)
        ctrl.guard.wait.side_effect=[RuntimeError('native_job_failed'),RuntimeError('native_job_timeout'),connected,good]
        with patch('rlyeh_assistant.controller.check_identity'),patch('rlyeh_assistant.controller.time.sleep'):
            self.assertEqual(ctrl.screenshot().shape,(670,1281,3))
        ctrl.native.post_connection.assert_called_once();ctrl.native.post_touch_down.assert_not_called()
    def test_unwritable_program_folder_uses_user_data_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'program';user=Path(tmp)/'userdata';original=Path.write_text
            def write(path,*a,**kw):
                if path.parent==root/'local':raise PermissionError('read only program')
                return original(path,*a,**kw)
            with patch.dict(os.environ,{'LOCALAPPDATA':str(user)}),patch.object(Path,'write_text',write):
                home=data_home(root)
            self.assertTrue(home.is_relative_to(user));self.assertTrue(save_settings(root,{'skip_tickets':False}))
    def test_battle_setting_is_action_with_bounded_attempts(self):
        image=np.zeros((670,1281,3),np.uint8);ctrl=Mock(window={'client':[1281,670]});ctrl.screenshot.return_value=image
        recog=Mock();recog.recognize.return_value=Recognition('BattleAuto',{})
        checks=Mock();checks.battle_adjustment.return_value=('auto',(1151,32))
        runner=FastRunner(ROOT,ctrl,recog,Mock(),{'reference_size':[1281,670]},Mock(),screen_checks=checks)
        ctrl.click.return_value = {}
        for _ in range(3):
            self.assertEqual(runner.prepare_action('BattleAuto')[0].point, (1151,32))
        self.assertFalse(runner.battle_adjustments)
        for _ in range(2):
            runner.deliver('BattleAuto', runner.prepare_action('BattleAuto')[0])
        with self.assertRaisesRegex(RuntimeError,'battle_setting_unconfirmed'):runner.prepare_action('BattleAuto')
    def test_confirmed_battle_setup_is_not_toggled_by_end_animation(self):
        im=np.zeros((670,1281,3),np.uint8);ctrl=Mock(window={'client':[1281,670]});ctrl.screenshot.return_value=im
        recog=Mock();recog.recognize.return_value=Recognition('BattleAuto',{})
        checks=Mock();checks.battle_adjustment.side_effect=[None,('speed',(1077,33))]
        runner=FastRunner(ROOT,ctrl,recog,Mock(),{'reference_size':[1281,670]},Mock(),screen_checks=checks)
        self.assertIsNone(runner.prepare_action('BattleAuto')[0].point)
        self.assertIsNone(runner.prepare_action('BattleAuto')[0].point)
        checks.battle_adjustment.assert_called_once()
    def test_new_profile_removes_setting_dependency_but_preserves_result_rules(self):
        original=json.loads((ROOT/'resources/profile.json').read_text());new=runtime_profile(original)
        self.assertEqual(len(new['states']['BattleAuto']['anchors']),2)
        self.assertEqual(len(new['states']['DeckSelect']['anchors']),2)
        self.assertEqual(new['states']['BattleVictoryKo'],original['states']['BattleVictoryKo'])
    def test_preflight_preparation_is_not_start_failure(self):
        message=status_text({'event':'PREFLIGHT','passed':None,'preparation_required':True})
        self.assertIn('검사 보류',message);self.assertNotIn('불가',message)
    def test_internal_reason_has_user_action(self):
        self.assertIn('날짜', reason_text('no_fast_action:DateChanged'))
        for name in (
            'window_changed:client', 'event_cost_currency_unrecognized', 'no_progress',
            'no_fast_action:DateChanged', 'unrecognized_route_node', 'ambiguous_available_cells',
            'unrecognized_map_side_panel', 'event_choices_unrecognized', 'event_selection_not_confirmed',
            'unrecognized_event_choices', 'unrecognized_exceed_effect', 'resume_state_unrecognized',
            'unsupported_aspect_ratio', 'recognition_timeout', 'empty_capture',
        ):
            text = reason_text(name)
            self.assertNotEqual(text, name)
            self.assertNotIn('상세 원인: ' + name, text)
    def test_navigation_retry_is_one_shot_and_cost_actions_never_retry(self):
        from rlyeh_assistant.policy import Action
        im=np.zeros((670,1281,3),np.uint8)
        for state,expected in [('ThemeTop',True),('NormalBattleDetail',False),('EventChoices',False)]:
            with self.subTest(state=state),tempfile.TemporaryDirectory() as tmp:
                ctrl=Mock(window={'client':[1281,670]},input_method='Offline');ctrl.click.return_value={};ctrl.screenshot.return_value=im
                runner=FastRunner(Path(tmp),ctrl,Mock(),Mock(),{'reference_size':[1281,670]},Mock(),execute=True)
                runner.prepare_action=Mock(return_value=(Action((10,10),('Next',),18),im))
                calls=[0]
                def stable(*a,**kw):
                    calls[0]+=1
                    if calls[0]==1:return state,im
                    if calls[0]==2:
                        self.assertEqual(runner.retry_navigation,expected)
                        if expected:raise RetryNavigation()
                    self.assertFalse(runner.retry_navigation)
                    raise RuntimeError('test_boundary')
                runner.stable=stable
                with self.assertRaisesRegex(RuntimeError,'test_boundary'):runner.run_once('probe')
                self.assertEqual(ctrl.click.call_count,2 if expected else 1)
    def test_stable_returns_ongoing_battle_even_when_result_is_target(self):
        im=np.zeros((670,1281,3),np.uint8);ctrl=Mock(window={'client':[1281,670]});ctrl.screenshot.return_value=im
        recog=Mock();recog.recognize.return_value=Recognition('BattleAuto',{})
        runner=FastRunner(ROOT,ctrl,recog,Mock(),{},Mock())
        with patch('rlyeh_assistant.fast_runtime.time.sleep'):
            state,_=runner.stable(time.monotonic()+1,('BattleVictory','BattleDefeat'),'BattleAuto',im,allow_same=True)
        self.assertEqual(state,'BattleAuto');self.assertEqual(ctrl.screenshot.call_count,2)
    def test_progressing_battle_is_observed_past_240_seconds(self):
        from rlyeh_assistant.policy import Action
        im=np.zeros((670,1281,3),np.uint8)
        with tempfile.TemporaryDirectory() as tmp:
            ctrl=Mock(window={'client':[1281,670]},input_method='Offline');ctrl.screenshot.return_value=im
            runner=FastRunner(Path(tmp),ctrl,Mock(),Mock(),{'reference_size':[1281,670]},Mock(),execute=True)
            runner.prepare_action=Mock(return_value=(Action(None,('BattleVictory',),240),im))
            frames=[0]
            def stable(*args,**kw):
                frames[0]+=1
                if frames[0]>1:self.assertTrue(kw['allow_same'])
                return 'BattleAuto',np.full_like(im,255 if frames[0]%2 else 0)
            runner.stable=stable;runner.recover=Mock(side_effect=AssertionError('progressing battle paused'))
            with patch('rlyeh_assistant.fast_runtime.time.sleep'),patch('rlyeh_assistant.fast_runtime.time.monotonic',side_effect=iter(range(0,2000,80))):
                with self.assertRaisesRegex(RuntimeError,'action_limit'):runner.run_once('probe',max_actions=5)
            self.assertGreater(frames[0],4);runner.recover.assert_not_called();ctrl.click.assert_not_called()
    def test_help_links_are_clickable_and_code_is_escaped(self):
        out=render_document('[안내](docs/USER_GUIDE.md)\n```\n<unsafe>\n```')
        self.assertIn('href="docs/USER_GUIDE.md"',out);self.assertIn('&lt;unsafe&gt;',out)

if __name__=='__main__':unittest.main()
