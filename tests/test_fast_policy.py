import sys,unittest
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from rlyeh_assistant.policy import FastPolicy,available_cells

class FastPolicyTests(unittest.TestCase):
    def test_unknown_and_premium_have_no_action(self):
        for state in ('UNKNOWN','BLOCKED','PremiumShop','PurchaseConfirmation'):
            with self.assertRaisesRegex(RuntimeError,'no_fast_action'):
                FastPolicy().choose(state,np.zeros((670,1281,3),np.uint8))

    def test_next_button_does_not_authorize_unknown_choice(self):
        img=np.zeros((670,1281,3),np.uint8)
        cv2.rectangle(img,(305,360),(975,431),(220,220,220),1)
        with self.assertRaisesRegex(RuntimeError,'unrecognized_event_choices'):
            FastPolicy().choose('EventNext',img)

    def test_auto_battle_only_observes(self):
        action=FastPolicy().choose('BattleAuto',None)
        self.assertIsNone(action.point);self.assertIn('BattleVictory',action.targets)

    def test_new_run_requires_explicit_option(self):
        for state in ('ThemeSelect','ThemeTop','DifficultySelect'):
            with self.assertRaisesRegex(RuntimeError,'no_fast_action'):
                FastPolicy().choose(state,None)
        action=FastPolicy(allow_start=True).choose('DifficultySelect',None)
        self.assertEqual(action.point,(640,421))
        self.assertEqual(action.targets,('StarterRelicSelect',))

    def test_missing_route_never_falls_back_to_coordinates(self):
        with self.assertRaises(RuntimeError):
            available_cells(np.zeros((670,1281,3),np.uint8))

if __name__=='__main__':unittest.main()
