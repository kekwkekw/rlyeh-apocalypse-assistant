"""Private replay evidence for positional choices and cost restrictions."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from rlyeh_assistant.events import EventLayout
from rlyeh_assistant.policy import FastPolicy


@unittest.skipUnless((ROOT/'local/captures/zeus-wager-FramePool-0.png').exists(), 'private captures required')
class EventTests(unittest.TestCase):
    def setUp(self):
        spec = json.loads((ROOT/'resources/profile.json').read_text())
        self.layout = EventLayout(ROOT,spec['event_layout'])

    def image(self,name):
        return cv2.imread(str(ROOT/'local/captures'/name))

    def policy(self,position='top'):
        p = FastPolicy(strategy=SimpleNamespace(event_position=position))
        p.event_layout = self.layout
        return p

    def test_top_bottom_and_single_choice(self):
        for source,top,bottom in [('zeus-wager-FramePool-0.png',394,481),
                                  ('fast-1794810027682141000-r1-STOP.png',394,481),
                                  ('fast-1794515914447280100-STOP.png',357,530),
                                  ('event-stable-FramePool-0.png',437,437)]:
            image = self.image(source)
            for position,y in [('top',top),('bottom',bottom)]:
                action = self.policy(position).choose('EventChoices',image)
                self.assertEqual(action.point,(640,y))
                self.assertIsNone(action.drag_to)

    def test_new_wording_accepted_but_rest_and_dim_overlay_rejected(self):
        image = self.image('zeus-wager-FramePool-0.png')
        image[140:295,285:990] = 0
        image[370:420,335:815] = 0
        self.assertEqual(self.layout.classify(image),'EventChoices')
        self.assertIsNone(self.layout.classify((image*.45).astype('uint8')))
        self.assertIsNone(self.layout.classify(self.image('rest-next-after.png')))

    def test_unknown_currency_stops_before_selection(self):
        image = self.image('zeus-wager-FramePool-0.png')
        image[376:413,828:900] = (20,20,190)
        with self.assertRaisesRegex(RuntimeError,'event_cost_currency_unrecognized'):
            self.policy().choose('EventChoices',image)

    def test_selected_row_reconstructed_from_current_screen(self):
        image = self.image('zeus-wager-FramePool-0.png')
        selected = self.image('zeus-wager-selected-FramePool-0.png')
        p = self.policy('top')
        choice = p.choose('EventChoices', image)
        self.assertIsNone(p.pending_choice)
        p.delivered('EventChoices', choice)
        with self.assertRaisesRegex(RuntimeError, 'event_selection_mismatch'):
            p.choose('EventChoiceSelected', selected)
        with self.assertRaisesRegex(RuntimeError, 'event_selection_mismatch'):
            self.policy('top').choose('EventChoiceSelected', selected)
        p = self.policy('bottom')
        p.delivered('EventChoices', p.choose('EventChoices', image))
        self.assertEqual(p.choose('EventChoiceSelected',selected).point,(1152,553))
        p = self.policy('top')
        p.delivered('EventChoices', p.choose('EventChoices',self.image('fast-1794515914447280100-STOP.png')))
        after = self.image('buy-repair-200-after.png')
        self.assertEqual(p.choose('EventChoiceSelected', after).point, (1152,553))
        # A resampled edge in another row must not invalidate the choice.
        from rlyeh_assistant.vision import normalize
        def reduced(frame):
            return normalize(cv2.resize(frame, (1089, 570), interpolation=cv2.INTER_AREA))
        q = self.policy('top')
        q.delivered('EventChoices', q.choose('EventChoices', reduced(self.image('fast-1794515914447280100-STOP.png'))))
        self.assertEqual(q.choose('EventChoiceSelected', reduced(after)).point, (1152, 553))
        for x in (450, 907):
            modified = after.copy()
            modified[350:363,x:x+12] = 255
            with self.assertRaisesRegex(RuntimeError, 'event_selection_mismatch'):
                p.choose('EventChoiceSelected', modified)
