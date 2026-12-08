import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from rlyeh_assistant.preflight import startup_checks, positive_ticket_balance, ticket_glyphs, runtime_profile, TICKET_BOX
from rlyeh_assistant.fast_runtime import FastRunner,run_batch
from rlyeh_assistant.recognizer import Recognition
from rlyeh_assistant.gui_process import Worker


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        (self.root/'local').mkdir();self.game=self.root/'game'
        dll=self.game/'BepInEx/plugins/Rlyeh.Localizer/Rlyeh.Localizer.dll'
        dll.parent.mkdir(parents=True);dll.write_bytes(b'fake test dll')
        self.sha=hashlib.sha256(dll.read_bytes()).hexdigest().upper()
        cfg=self.game/'BepInEx/config';cfg.mkdir()
        self.cfg=cfg/'local.rlyeh.korean.cfg'
        self.cfg.write_text('[Local]\nTranslateUi=true\n')
        (self.game/'BepInEx/LogOutput.log').write_text('Loading [Rlyeh Local Korean 0.1.0]\nhdTrans ready 0.9.5')
        self.window=dict(executable=str(self.game/'game.exe'),client=[1281,670],dpi=120,iconic=False,origin=[20,30])

    def tearDown(self):self.temp.cleanup()

    def check(self,**kwargs):
        with patch('rlyeh_assistant.preflight.LOCALIZER_SHA256',self.sha):
            return startup_checks(self.root,self.window,(1500,100),**kwargs)

    def test_current_baseline_passes_and_reports_deferred_checks(self):
        self.assertEqual(len(self.check()['deferred']),3)

    def test_old_files_do_not_block_start(self):
        for filename,reason in [('STOP','stop_latched'),('fast-pending.json','pending_input')]:
            path=self.root/'local'/filename;path.write_text('{}')
            self.check()
            self.assertTrue(path.exists());path.unlink()

    def test_resized_minimized_dpi_fail(self):
        for key,value in [('client',[1280,720]),('iconic',True)]:
            old=self.window[key];self.window[key]=value
            with self.assertRaisesRegex(RuntimeError,'unsupported_window'):self.check()
            self.window[key]=old

    def test_legacy_cursor_gate_independent_of_patch(self):
        with self.assertRaisesRegex(RuntimeError,'cursor_inside'):
            startup_checks(self.root,self.window,(100,100))
        self.cfg.write_text('[Local]\nTranslateUi=false\n')
        self.check()

    def test_patch_binary_is_not_pinned(self):
        startup_checks(self.root,self.window,(1500,100))

    def test_touch_allows_cursor_over_covered_game_rectangle(self):
        with patch('rlyeh_assistant.preflight.LOCALIZER_SHA256',self.sha):
            result = startup_checks(self.root,self.window,(100,100),input_method='AnchoredTouch')
        self.assertEqual(len(result['deferred']),3)


class ResourceGateTests(unittest.TestCase):
    def test_partial_count_requires_known_nonzero_leading_digit(self):
        self.assertEqual(positive_ticket_balance([2,None,None,9]),
                         {'tickets_at_least':2000,'tickets_exact':False})
        self.assertEqual(positive_ticket_balance([1]),{'tickets':1,'tickets_exact':True})
        self.assertEqual(positive_ticket_balance([1,2,3,4,5]),{'tickets':12345,'tickets_exact':True})
        self.assertEqual(positive_ticket_balance([1,None,None,None,0]),
                         {'tickets_at_least':10000,'tickets_exact':False})
        for digits in ([],[None],[None,9],[0,None],[0,1],[1,2,3,4,5,6]):
            with self.assertRaisesRegex(RuntimeError,'ticket_count_unreadable'):
                positive_ticket_balance(digits)
        with self.assertRaisesRegex(RuntimeError,'tickets_exhausted'):
            positive_ticket_balance([0])

    def test_ticket_glyphs_rejects_dimmed_patch(self):
        im = np.zeros((670, 1281, 3), np.uint8)
        x, y, w, h = TICKET_BOX
        im[y+4:y+16, x+10:x+18] = 120  # dimmed below peak 165 guard
        with self.assertRaisesRegex(RuntimeError, 'ticket_count_unreadable'):
            ticket_glyphs(im)

    def test_runtime_profile_removes_hardcoded_rest_numbers(self):
        sample = {
            'states': {
                'NormalBattleDetail': {'anchors': [
                    {'template': 'NormalBattleDetail-0.png', 'box': [0, 0, 10, 10]},
                    {'template': 'NormalBattleDetail-3.png', 'box': [0, 0, 10, 10]},
                ]},
                'BattleAuto': {'anchors': [{'template': 'BattleAuto-0.png', 'box': [0, 0, 10, 10]}, {'template': 'BattleAuto-2.png', 'box': [0, 0, 10, 10]}]},
                'DeckSelect': {'anchors': [{'template': 'DeckSelect-0.png', 'box': [0, 0, 10, 10]}, {'template': 'DeckSelect-1.png', 'box': [0, 0, 10, 10]}]},
                'RestChoices': {'anchors': [{'template': 'RestChoices-0.png', 'box': [0, 0, 10, 10]}, {'template': 'RestChoices-2.png', 'box': [0, 0, 10, 10]}]},
                'RestElderSelected': {'anchors': [{'template': 'RestElderSelected-0.png', 'box': [0, 0, 10, 10]}, {'template': 'RestElderSelected-2.png', 'box': [0, 0, 10, 10]}]},
                'RestCoins': {'anchors': [{'template': 'RestCoins-0.png', 'box': [342, 419, 286, 32]}]},
            }
        }
        updated = runtime_profile(sample)
        self.assertEqual([a['template'] for a in updated['states']['RestChoices']['anchors']], ['RestChoices-0.png'])
        self.assertEqual([a['template'] for a in updated['states']['RestElderSelected']['anchors']], ['RestElderSelected-0.png'])
        self.assertEqual(updated['states']['RestCoins']['anchors'][0].get('crop_width'), 185)

    def test_zero_or_unknown_tickets_cancel_before_pending_and_entire_batch(self):
        for reason in ('tickets_exhausted','ticket_count_unreadable','setup_not_reviewed'):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'local').mkdir()
                im=np.zeros((670,1281,3),np.uint8)
                ctrl=Mock(window={'client':[1281,670]});ctrl.screenshot.return_value=im
                recog=Mock();recog.recognize.return_value=Recognition('NormalBattleDetail',{})
                checks=Mock();checks.check.side_effect=RuntimeError(reason)
                runner=FastRunner(root,ctrl,recog,Mock(),{'reference_size':[1281,670]},Mock(),execute=True,screen_checks=checks)
                runner.stable=Mock(return_value=('NormalBattleDetail',im));between=Mock()
                with self.assertRaisesRegex(RuntimeError,reason):
                    run_batch(2,lambda _:runner.run_once('test'),between,Mock())
                ctrl.click.assert_not_called();between.assert_not_called()
                self.assertFalse(runner.pending.exists())

    def test_gui_rejects_unbounded_counts_without_spawning(self):
        worker=Worker(Path('.'))
        with patch('rlyeh_assistant.gui_process.subprocess.Popen') as spawn:
            for n in (0,-1):
                with self.assertRaises(ValueError):worker.start(n)
            spawn.assert_not_called()


if __name__=='__main__':unittest.main()
