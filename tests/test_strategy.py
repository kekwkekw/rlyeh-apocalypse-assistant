"""Decisions must follow the requested order and stop on unknown visual evidence."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from rlyeh_assistant.strategy import Strategy
from rlyeh_assistant.policy import FastPolicy


class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        images = self.root / 'fixtures-private/image'
        images.mkdir(parents=True)
        rng = np.random.default_rng(91)
        self.patterns = {name: rng.integers(0,256,(24,24,3),dtype=np.uint8)
                         for name in ('normal','special','hard','eldritch')}
        for name, image in self.patterns.items():
            cv2.imwrite(str(images / (name+'.png')), image)
        spec = {'route_icons':{name:[name+'.png'] for name in ('normal','special')},
                'difficulty':{name:{'box':[20,y,24,24], 'point':[100,y], 'template':name+'.png'}
                              for name,y in [('normal',100),('hard',200),('eldritch',300)]}}
        (self.root/'fixtures-private/strategy.json').write_text(json.dumps(spec))
        self.image = np.zeros((670,1281,3),np.uint8)

    def tearDown(self):
        self.tmp.cleanup()

    def test_priority_changes_the_selected_node(self):
        self.image[188:212,288:312] = self.patterns['normal']
        self.image[188:212,588:612] = self.patterns['special']
        cells = [(300,200),(600,200)]
        self.assertEqual(Strategy(self.root).route_point(self.image,cells),(600,200))
        alternate = Strategy(self.root,priority=('normal','event','special','exceed'))
        self.assertEqual(alternate.route_point(self.image,cells),(300,200))
        self.assertEqual(alternate.route_point(self.image,cells+[(900,200)]),(300,200))

    def test_highest_only_skips_verified_locked_rows(self):
        self.image[100:124,20:44] = self.patterns['normal']
        self.image[200:224,20:44] = self.patterns['hard']
        strategy = Strategy(self.root, difficulty='highest')
        with self.assertRaisesRegex(RuntimeError, 'difficulty_unreadable:eldritch'):
            strategy.difficulty_point(self.image)
        self.assertEqual(Strategy(self.root, difficulty='hard').difficulty_point(self.image), (100, 200))
        strategy.spec['difficulty']['eldritch']['locked_template'] = 'special.png'
        self.image[300:324,20:44] = self.patterns['special']
        self.assertEqual(strategy.difficulty_choice(self.image), ((100, 200), 'hard', ('eldritch',)))
        strategy.difficulty = 'eldritch'
        with self.assertRaisesRegex(RuntimeError, 'difficulty_locked'):
            strategy.difficulty_point(self.image)
        self.image[300:324,20:44] = self.patterns['eldritch']
        self.assertEqual(strategy.difficulty_point(self.image), (100, 300))
        self.image[300:312,20:44] = 0
        with self.assertRaisesRegex(RuntimeError, 'difficulty_unreadable'):
            strategy.difficulty_point(self.image)

    def test_name_cannot_override_missing_difficulty_symbol(self):
        strategy = Strategy(self.root, difficulty='highest')
        strategy.spec['difficulty']['eldritch']['symbol_box'] = [60, 300, 24, 24]
        self.image[300:324,20:44] = self.patterns['eldritch']
        with self.assertRaisesRegex(RuntimeError, 'difficulty_unreadable:eldritch'):
            strategy.difficulty_point(self.image)
        self.image[300:324,60:84] = 245
        self.assertEqual(strategy.difficulty_point(self.image), (100, 300))

    def test_rest_uses_formation_only_with_empty_slot_signal(self):
        policy = FastPolicy(strategy=Strategy(self.root))
        self.assertEqual(policy.choose('RestChoices',self.image).drag_to,(800,340))
        self.image[345:360,430:450] = (0,255,0)
        action = policy.choose('RestChoices',self.image)
        self.assertEqual(action.targets,('RestFormationSelected',))
        self.assertIsNone(action.drag_to)

    def test_invalid_or_duplicate_preferences_rejected(self):
        for opts in ({'difficulty':'impossible'}, {'priority':('normal',)*4}, {'blessing':'random'}):
            with self.assertRaises(ValueError):
                Strategy(self.root,**opts)

    def test_exceed_uses_known_effect_despite_unknown_alternative(self):
        spec_path = self.root/'fixtures-private/strategy.json'
        spec = json.loads(spec_path.read_text())
        spec['exceed_effects'] = {name: {'template':name+'.png','rank':rank}
                                  for rank,name in enumerate(('hard','normal','special'))}
        spec_path.write_text(json.dumps(spec))
        for x,name in ((208,'normal'),(508,'hard'),(808,'special')):
            self.image[288:349,x+65:x+85] = (80, 45, 215)
            self.image[290:314,x+20:x+44] = self.patterns[name]
        strategy = Strategy(self.root)
        self.assertEqual(strategy.exceed_point(self.image),(640,380))
        self.image[290:314,828:852] = 0
        self.assertEqual(strategy.exceed_point(self.image),(640,380))
        # When all three Exceed cards are unreviewed, fall back to the center card.
        self.image[290:314, :]=0
        self.image[284:290, 260:975] = (80, 45, 215)
        self.assertEqual(strategy.exceed_point(self.image), (640, 380))
        for x in (208, 508, 808):
            broken = self.image.copy()
            broken[280:365, x:x+265] = 0
            with self.assertRaisesRegex(RuntimeError, 'exceed_cards_unreadable'):
                strategy.exceed_point(broken)
        with self.assertRaisesRegex(RuntimeError, 'exceed_cards_unreadable'):
            strategy.exceed_point(np.zeros_like(self.image))

    def _make_theme_corners(self):
        left = np.full((26,24,3), 20, np.uint8)
        left[3:8, 3:20] = (180,235,245)
        left[3:22, 3:8] = (180,235,245)
        right = np.flip(left, axis=1).copy()
        right = np.pad(right, ((0,0),(2,0),(0,0)), mode='edge')
        cv2.imwrite(str(self.root/'fixtures-private/image/selected-left.png'), left)
        cv2.imwrite(str(self.root/'fixtures-private/image/selected-right.png'), right)
        return left, right

    def test_selected_theme_handles_shifted_y_and_color_shift(self):
        left, right = self._make_theme_corners()
        strategy = Strategy(self.root)
        # Shifted y=454 (outside old [400:450] ROI) and different card tint + tight 350px pulse span.
        canvas = np.full((670,1281,3), (40,20,15), np.uint8)
        canvas[454:480, 30:54] = left[:, :, ::-1]
        canvas[454:480, 380:406] = right[:, :, ::-1]
        self.assertEqual(strategy.selected_theme_point(canvas), (205, 544))
        # Ambiguous span must still be rejected.
        bad = np.full((670,1281,3), (40,20,15), np.uint8)
        bad[420:446, 30:54] = left
        bad[420:446, 300:326] = right
        with self.assertRaisesRegex(RuntimeError, 'selected_theme_ambiguous'):
            strategy.selected_theme_point(bad)

    def test_selected_theme_rejects_dimmed_or_partial_corners(self):
        left, right = self._make_theme_corners()
        strategy = Strategy(self.root)
        dimmed = np.full((670,1281,3), 10, np.uint8)
        dimmed[420:446, 20:44] = (left * 0.4).astype(np.uint8)
        dimmed[420:446, 385:411] = (right * 0.4).astype(np.uint8)
        with self.assertRaisesRegex(RuntimeError, 'selected_theme_not_visible'):
            strategy.selected_theme_point(dimmed)
        partial = np.full((670,1281,3), 20, np.uint8)
        partial[420:446, 20:44] = left
        with self.assertRaisesRegex(RuntimeError, 'selected_theme_not_visible'):
            strategy.selected_theme_point(partial)

    def test_selected_theme_ignores_inner_skip_badge_and_flat_background(self):
        left, right = self._make_theme_corners()
        strategy = Strategy(self.root)
        # Bright badge text inside the inner card quadrants (e.g. Lv / 스킵 가능)
        # must not degrade correlation when the arrow contracts inward.
        canvas = np.full((670,1281,3), 25, np.uint8)
        canvas[421:447, 23:47] = left
        canvas[421:447, 383:409] = right
        canvas[430:447, 383:400] = (240, 240, 255)  # bright badge in inner bottom-left of right corner
        canvas[430:447, 32:47] = (230, 230, 230)    # bright Lv text in inner bottom-right of left corner
        self.assertEqual(strategy.selected_theme_point(canvas), (203, 511))
        # Completely flat canvas must cleanly reject without NaN/Inf.
        flat = np.full((670,1281,3), 20, np.uint8)
        with self.assertRaisesRegex(RuntimeError, 'selected_theme_not_visible'):
            strategy.selected_theme_point(flat)

    def test_starter_point_ignores_level_suffix_and_falls_back_to_blessing_slot(self):
        rng = np.random.default_rng(7)
        tpl = np.full((27, 137, 3), 25, np.uint8)
        tpl[4:23, 6:82] = rng.integers(140, 250, (19, 76, 3), dtype=np.uint8)
        tpl[4:23, 98:132] = 230  # simulated "Lv.1"
        cv2.imwrite(str(self.root / 'fixtures-private/image/starter-attack.png'), tpl)
        canvas = np.full((670, 1281, 3), 25, np.uint8)
        canvas[430:457, 800:937] = tpl
        canvas[430:457, 895:937] = (40, 40, 180)  # simulated "Lv.5" change
        self.assertEqual(Strategy(self.root, blessing='left').starter_point(canvas), (800 + 137 // 2, 340))
        # Dimmed or absent starter falls back to the configured blessing slot.
        dimmed = (canvas * 0.45).astype(np.uint8)
        self.assertEqual(Strategy(self.root, blessing='middle').starter_point(dimmed), (640, 340))
        self.assertEqual(Strategy(self.root, blessing='right').starter_point(np.zeros_like(canvas)), (869, 340))

    def test_route_point_accepts_scaled_blurred_icon(self):
        # Smooth geometric icon (realistic stroke width) stays above 0.82 after 0.75x round-trip.
        icon = np.full((24, 24, 3), 30, np.uint8)
        cv2.circle(icon, (12, 12), 8, (220, 220, 220), 3)
        cv2.line(icon, (6, 18), (18, 6), (220, 220, 220), 3)
        cv2.imwrite(str(self.root / 'fixtures-private/image/normal.png'), icon)
        canvas = np.full((670, 1281, 3), 30, np.uint8)
        canvas[188:212, 288:312] = icon
        small = cv2.resize(canvas, (round(1281 * 0.75), round(670 * 0.75)), interpolation=cv2.INTER_AREA)
        restored = cv2.resize(small, (1281, 670), interpolation=cv2.INTER_CUBIC)
        self.assertEqual(Strategy(self.root).route_point(restored, [(300, 200)]), (300, 200))

    def test_policy_transitions_include_observed_direct_targets(self):
        policy = FastPolicy(strategy=Strategy(self.root), use_skip_tickets=True)
        nbd = policy.choose('NormalBattleDetail', self.image)
        for target in ('PostBattleRelic', 'RouteMap', 'StageIntro'):
            self.assertIn(target, nbd.targets)
        relic = policy.choose('RelicReward', self.image)
        for target in ('BlessingUpgradeResult', 'RelicAcquired', 'RunResult'):
            self.assertIn(target, relic.targets)
        victory = policy.choose('BattleVictory', self.image)
        for target in ('ChallengeLevelUp', 'ExceedRewardNotice'):
            self.assertIn(target, victory.targets)
        event = policy.choose('EventDetail', self.image)
        self.assertIn('BattleAuto', event.targets)


if __name__ == '__main__':
    unittest.main()
