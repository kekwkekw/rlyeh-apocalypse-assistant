"""Standard Rogue event layout, independent of story and choice wording."""
from pathlib import Path
from dataclasses import dataclass, field
import cv2
import numpy as np
from .image_io import read_image
from .vision import label_matches


def _rows(image, expanded=False):
    edges = cv2.Canny(image, 40, 100)
    near = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    # Evaluate all possible row centers at once. Both circular ends and
    # both straight edges must be present, independent of the choice wording.
    centers = np.arange(335, 548)
    dy = np.arange(-34, 35, 2)
    radius, offset = (37, 312) if expanded else (36, 300)
    dx = np.rint(np.sqrt(radius**2 - dy**2)).astype(int)
    support = np.minimum.reduce([
        (near[centers[:, None] + dy, cx + sign * dx] > 0).mean(axis=1)
        for cx, sign in ((640-offset, -1), (640+offset, 1))])
    horizontal = cv2.dilate(edges[:, 350:920], np.ones((3, 1), np.uint8))
    line = np.minimum.reduce([(horizontal[centers + d] > 0).mean(axis=1) for d in (-radius, radius)])
    hits = [(float(s + l), int(y)) for y, s, l in zip(centers, support, line)
            if s >= .94 and l >= .46]
    chosen = []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    for score, y in sorted(hits, reverse=True):
        # Dense terrain can satisfy both Canny contours during a map fade.
        # An event row has a dark interior on BOTH sides of the capsule.
        def darker_inside(sign):
            inner = gray[y+31*sign-1:y+31*sign+2, 360:920].mean(axis=0)
            outer = gray[y+40*sign-1:y+40*sign+2, 360:920].mean(axis=0)
            return (outer > inner + 8).mean() >= .65

        if not (darker_inside(-1) and darker_inside(1)):
            continue
        if all(abs(y-other) > 30 for other in chosen):
            chosen.append(y)
    return sorted(chosen)


def row_layout(image):
    # Unity enlarges a hovered row by 4%, even under a different foreground
    # app. Include both sizes in one layout so a hovered first row cannot
    # silently turn into a request for the second row.
    normal = _rows(image)
    enlarged = [y for y in _rows(image, True) if all(abs(y-z)>30 for z in normal)]
    return sorted(normal+enlarged), enlarged


def rows(image):
    return row_layout(image)[0]


def normalized_rows(image, enlarged):
    if not enlarged:
        return image
    result = image.copy()
    for y in enlarged:
        strip = image[y-39:y+40]
        result[y-39:y+40] = cv2.warpAffine(strip, cv2.getRotationMatrix2D((640,39),0,1/1.04),
                                           (image.shape[1],79))
    return result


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


@dataclass(frozen=True)
class EventChoice:
    position: str
    rows: tuple[int, ...]
    y: int
    currency: str
    strips: bytes = field(repr=False)
    hovered: tuple[bool, ...] = ()

    def matches(self, other):
        if (other is None or self.position != other.position or self.currency != other.currency
                or len(self.rows) != len(other.rows) or abs(self.y - other.y) > 2
                or any(abs(a - b) > 2 for a, b in zip(self.rows, other.rows))):
            return False
        # Compare at the same absolute y even if the outline detector jitters.
        # Low-amplitude resampling noise is harmless. A changed glyph or
        # amount must not be diluted by averaging over the entire row.
        a = np.frombuffer(self.strips, np.uint8).reshape(len(self.rows), 32, -1)
        b = np.frombuffer(other.strips, np.uint8).reshape(len(other.rows), 32, -1)
        for i, (y, yy) in enumerate(zip(self.rows, other.rows)):
            d = y - yy
            if self.hovered and other.hovered and self.hovered[i] != other.hovered[i]:
                # Compare glyphs after inverse scaling. Ignore dim background
                # differences, but require every bright feature in both images.
                first, second = (v[i].reshape(32,-1,3).max(axis=2) for v in (a,b))
                def covered(src,dst):
                    bright = src[2:-2] > 155
                    near = cv2.dilate(dst,np.ones((5,3),np.uint8))[2:-2]
                    return bool(bright.any()) and not np.any(bright & (near < 105))
                if not (covered(first,second) and covered(second,first)):
                    return False
                continue
            if abs(d)>1:
                return False
            delta = cv2.absdiff(a[i, 1:31], b[i, 1+d:31+d])
            if delta.max() > 18 or delta.mean() > 1:
                return False
        return True

    @classmethod
    def read(cls, image, layout, position, confirming):
        visible, enlarged = row_layout(image)
        if not 1 <= len(visible) <= 3 or scroll_needed(image, position):
            raise RuntimeError('event_choices_unrecognized')
        y = visible[0 if position == 'top' else -1]
        highlighted = [row for row in visible if selected(image, row)]
        if confirming and len(highlighted) != 1:
            raise RuntimeError('event_selection_not_confirmed')
        if highlighted != ([y] if confirming else []):
            raise RuntimeError('event_selection_mismatch')
        image = normalized_rows(image, enlarged)
        currency = layout.cost(image, y)
        # Compare the choice text, icon and amount, excluding animated
        # narrative text and the four moving selection marks.
        strips = b''.join(image[row-16:row+16, 334:943].tobytes() for row in visible)
        return cls(position, tuple(visible), y, currency, strips, tuple(r in enlarged for r in visible))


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
            coin |= score >= .80 and label_matches(crop[py:py+h,x:x+w], template, icon=True)
        amount = image[y-12:y+12,900:938]
        badge = (np.mean(amount.max(axis=2)<65) > .70
                 and np.mean(amount.max(axis=2)>120) > .015)
        if coin:
            return 'apocalypse_coin'
        if badge:
            raise RuntimeError('event_cost_currency_unrecognized')
        return 'no_cost_badge'
