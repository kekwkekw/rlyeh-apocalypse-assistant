"""Standard Rogue event layout, independent of story and choice wording."""
from pathlib import Path
import cv2
import numpy as np
from .image_io import read_image


def rows(image):
    edges = cv2.Canny(image, 40, 100)
    near = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    hits = []
    for y in range(335, 548):
        support = []
        for cx, sign in ((340, -1), (940, 1)):
            points = [(round(cx + sign * (36**2-dy**2)**.5), y+dy)
                      for dy in range(-34, 35, 2)]
            support.append(np.mean([near[py, px] > 0 for px, py in points]))
        line = min(np.mean(np.any(edges[py-1:py+2,350:920] > 0, axis=0))
                   for py in (y-36, y+36))
        if min(support) >= .94 and line >= .46:
            hits.append((min(support)+line, y))
    chosen = []
    for score, y in sorted(hits, reverse=True):
        if all(abs(y-other) > 30 for other in chosen):
            chosen.append(y)
    return sorted(chosen)


def selected(image, y):
    for x in (277, 969):
        for offset in (-54, 28):
            hsv = cv2.cvtColor(image[y+offset:y+offset+30,x:x+36], cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, np.array([18,50,180]), np.array([40,200,255]))
            if cv2.countNonZero(mask) < 10:
                return False
    return True


def scroll_needed(image, position):
    track = image[317:582,1007:1011].mean(axis=1)
    gray = np.ptp(track, axis=1) <= 3
    if gray.mean() < .95:
        return False
    end = track[:8] if position == 'top' else track[-8:]
    return float(end.mean()) < 60


class EventLayout:
    def __init__(self, root, spec):
        directory = Path(root)/'fixtures-private/image'
        self.anchors = [(a['box'], read_image(directory/a['template']))
                        for a in spec['anchors']]
        self.coins = [read_image(p) for p in sorted(directory.glob('event-coin*.png'))]
        self.rest = read_image(directory/'event-rest-formation.png')
        if self.rest is None or not self.coins or any(t is None for t in self.coins) or any(t is None for _,t in self.anchors):
            raise RuntimeError('missing_event_layout_template')

    def classify(self, image):
        if self.rest is not None:
            score = cv2.minMaxLoc(cv2.matchTemplate(image[317:582,330:470],self.rest,cv2.TM_CCOEFF_NORMED))[1]
            if score >= .94:
                return None  # Rest remains a separate user-requested policy.
        for (x,y,w,h), template in self.anchors:
            patch = image[y:y+h,x:x+w]
            a = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY) if patch.ndim == 3 else patch
            b = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY) if template.ndim == 3 else template
            bright = b > 170
            if bright.any() and float(a[bright].mean()) < float(b[bright].mean()) * .65:
                return None
            if not (cv2.matchTemplate(a,b,cv2.TM_CCOEFF_NORMED)[0,0] >= .84):
                return None
        choices = rows(image)
        if not 1 <= len(choices) <= 3:
            return None
        return 'EventChoiceSelected' if any(selected(image,y) for y in choices) else 'EventChoices'

    def cost(self, image, y):
        crop = image[y-22:y+22,828:900]
        coin = False
        for template in self.coins:
            _,score,_,(x,py) = cv2.minMaxLoc(cv2.matchTemplate(crop,template,cv2.TM_CCOEFF_NORMED))
            h,w = template.shape[:2]
            coin |= score >= .94 and cv2.absdiff(crop[py:py+h,x:x+w],template).mean() <= 12
        amount = image[y-12:y+12,900:938]
        badge = (np.mean(amount.max(axis=2)<65) > .70
                 and np.mean(amount.max(axis=2)>120) > .015)
        if coin:
            return 'apocalypse_coin'
        if badge:
            raise RuntimeError('event_cost_currency_unrecognized')
        return 'no_cost_badge'
