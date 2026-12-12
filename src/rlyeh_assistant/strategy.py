"""User choices and local visual evidence for difficulty and route selection."""
import json
from pathlib import Path

import cv2
import numpy as np
from .image_io import read_image
from .vision import resource_file, label_matches, unhover

DEFAULT_PRIORITY = ('special', 'normal', 'event', 'exceed')
DIFFICULTIES = ('normal', 'hard', 'eldritch', 'highest')
from .app_data import DEFAULT_DIFFICULTY


class Strategy:
    def __init__(self, root, difficulty=DEFAULT_DIFFICULTY, priority=DEFAULT_PRIORITY, blessing='left', event_position='top'):
        if difficulty not in DIFFICULTIES or sorted(priority) != sorted(DEFAULT_PRIORITY):
            raise ValueError('invalid_strategy')
        if blessing not in ('left', 'middle', 'right'):
            raise ValueError('invalid_blessing_position')
        if event_position not in ('top', 'bottom'):
            raise ValueError('invalid_event_position')
        self.difficulty = difficulty
        self.priority = tuple(priority)
        self.blessing = blessing
        self.event_position = event_position
        self.spec = json.loads(resource_file(root, 'strategy.json').read_text())
        self.images = Path(root) / 'fixtures-private/image'
        self.route_templates = {}
        for kind, filenames in self.spec['route_icons'].items():
            self.route_templates[kind] = []
            for filename in filenames:
                template = read_image(self.images/filename,cv2.IMREAD_GRAYSCALE)
                if template is None:
                    raise RuntimeError('missing_route_template:'+filename)
                # Map perspective and rasterization shift icon size by a few pixels.
                self.route_templates[kind].extend(cv2.resize(template,None,fx=s,fy=s)
                                                  for s in (.98,1.0,1.02))

    def starter_point(self, image):
        template = read_image(self.images / 'starter-attack.png', cv2.IMREAD_GRAYSCALE)
        if template is None:
            raise RuntimeError('missing_strategy_template')
        # Match only the left "공격 강화" wording so Lv.1..Lv.5 upgrades remain valid.
        prefix = template[:, :88] if template.shape[1] >= 120 else template
        roi = image[400:490]
        roi_gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
        score, point = self._match(roi_gray, prefix)
        if score >= .86:
            x, y = point
            patch = roi_gray[y:y+prefix.shape[0], x:x+prefix.shape[1]]
            bright = prefix > 170
            if not bright.any() or float(patch[bright].mean()) >= float(prefix[bright].mean()) * .65:
                return x + template.shape[1]//2, 340
        # If the attack starter is absent on a future theme, fall back to the
        # user's configured blessing card slot rather than halting on a mandatory choice.
        return {'left': 411, 'middle': 640, 'right': 869}[self.blessing], 340

    @staticmethod
    def _match(image, template, mask=None):
        if template is None:
            raise RuntimeError('missing_strategy_template')
        result = (cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED)
                  if mask is None else
                  cv2.matchTemplate(image, template, cv2.TM_CCOEFF_NORMED, mask=mask))
        if mask is not None:
            result = np.nan_to_num(result, nan=-1.0, posinf=-1.0, neginf=-1.0)
        _, score, _, point = cv2.minMaxLoc(result)
        return score, point

    def selected_theme_point(self, image):
        roi_top, roi_bottom = 380, 490
        roi = image[roi_top:roi_bottom]
        roi_gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if roi.ndim == 3 else roi
        points = []
        for name, is_left in (('selected-left.png', True), ('selected-right.png', False)):
            template = read_image(self.images / name, cv2.IMREAD_GRAYSCALE)
            if template is None:
                raise RuntimeError('missing_strategy_template')
            # Exclude the inner card quadrant so Lv/skip-available badges cannot
            # drop correlation when the golden corner arrow contracts inward.
            mask = np.full(template.shape, 255, np.uint8)
            if template.shape[0] > 9 and template.shape[1] > 9:
                if is_left:
                    mask[9:, 9:] = 0
                else:
                    mask[9:, :-9] = 0
            score, point = self._match(roi_gray, template, mask=mask)
            if score < .85:
                raise RuntimeError('selected_theme_not_visible')
            x, y = point
            patch = roi_gray[y:y+template.shape[0], x:x+template.shape[1]]
            bright = template > 190
            if bright.any() and float(patch[bright].mean()) < float(template[bright].mean()) * .65:
                raise RuntimeError('selected_theme_not_visible')
            points.append((x, y + roi_top))
        left, right = points
        # Reviewed returned Zeus card has a 361px anchor-origin span (359..383px across pulse).
        # The clickable card is wider because the corner crops have padding.
        if not 348 <= right[0]-left[0] <= 412 or abs(right[1]-left[1]) > 4:
            raise RuntimeError('selected_theme_ambiguous')
        click_y = min(620, max(460, (left[1] + right[1]) // 2 + 90))
        return (left[0]+right[0])//2, click_y

    def difficulty_choice(self, image):
        names = ('eldritch', 'hard', 'normal') if self.difficulty == 'highest' else (self.difficulty,)
        locked = []
        for name in names:
            spec = self.spec['difficulty'][name]
            x, y, w, h = spec['box']
            patch = image[y:y+h, x:x+w]
            template = read_image(self.images / spec['template'])
            opened = (label_matches(patch, template) or
                      label_matches(unhover(image, spec['box'], tuple(spec['point'])), template))
            if opened and 'symbol_box' in spec:
                sx, sy, sw, sh = spec['symbol_box']
                symbol = image[sy:sy+sh, sx:sx+sw]
                if np.count_nonzero(symbol.min(axis=2) > 150) < sw * sh * .06:
                    raise RuntimeError('difficulty_unreadable:' + name)
            # Only independently reviewed lock images may authorize a downgrade.
            closed = ('locked_template' in spec and
                      label_matches(patch, read_image(self.images / spec['locked_template'])))
            if opened == closed:
                raise RuntimeError('difficulty_unreadable:' + name)
            if opened:
                return tuple(spec['point']), name, tuple(locked)
            locked.append(name)
        raise RuntimeError('difficulty_locked:' + self.difficulty)

    def difficulty_point(self, image):
        return self.difficulty_choice(image)[0]

    def route_point(self, image, cells):
        ranked = []
        for x, y in cells:
            crop = image[max(0,y-65):y+65, max(0,x-90):x+90]
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            hits = []
            for kind, templates in self.route_templates.items():
                for template in templates:
                    score = cv2.minMaxLoc(cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED))[1]
                    if score >= .82:
                        hits.append(kind)
                        break
            kinds = set(hits)
            if len(kinds) != 1:
                continue
            kind = kinds.pop()
            rank = self.priority.index(kind) if kind in self.priority else len(self.priority)
            ranked.append((rank, y, x))
        if not ranked:
            raise RuntimeError('unrecognized_route_node')
        _, y, x = min(ranked)
        return x, y

    def exceed_point(self, image):
        """Prefer reviewed effects with no damage-output penalty; fall back to center card."""
        choices = []
        for x in (208, 508, 808):
            # Missing card content must never trigger the unknown-effect fallback.
            for block in (image[284:303, x:x+265], image[310:359, x:x+265]):
                red, green = block[:, :, 2], block[:, :, 1]
                ink = (red > 115) & (cv2.subtract(red, green) > 40)
                if np.count_nonzero(ink) < 100 or (block.max(axis=2) < 100).mean() < .4:
                    raise RuntimeError('exceed_cards_unreadable')
            crop = image[280:365, x:x+265]
            hits = []
            for name, spec in self.spec.get('exceed_effects', {}).items():
                template = read_image(self.images / spec['template'])
                score, (px, py) = self._match(crop, template)
                patch = crop[py:py+template.shape[0], px:px+template.shape[1]]
                if score >= .94 and cv2.absdiff(patch, template).mean() <= 12:
                    hits.append((spec['rank'], name))
            if len(hits) != 1:
                continue
            rank, name = hits[0]
            choices.append((rank, x+132, name))
        if not choices:
            return 640, 380
        _, x, _ = min(choices)
        return x, 380
