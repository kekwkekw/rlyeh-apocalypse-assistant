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

    def test_highest_skips_unrecognized_locked_rows(self):
        self.image[100:124,20:44] = self.patterns['normal']
        self.image[200:224,20:44] = self.patterns['hard']
        self.assertEqual(Strategy(self.root,difficulty='highest').difficulty_point(self.image),(100,200))
        with self.assertRaisesRegex(RuntimeError,'difficulty_locked'):
            Strategy(self.root,difficulty='eldritch').difficulty_point(self.image)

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
            self.image[290:314,x+20:x+44] = self.patterns[name]
        strategy = Strategy(self.root)
        self.assertEqual(strategy.exceed_point(self.image),(640,380))
        self.image[290:314,828:852] = 0
        self.assertEqual(strategy.exceed_point(self.image),(640,380))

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


if __name__ == '__main__':
    unittest.main()
