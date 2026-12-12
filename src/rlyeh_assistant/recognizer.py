"""OpenCV templates and color guards over normalized client pixels; no OCR."""
from dataclasses import dataclass
import cv2
import numpy as np
from .vision import normalize, unhover, label_matches, control_visible
from .events import EventLayout
from .image_io import read_image


def point_to_client(point, reference, client):
    if abs(reference[0] / reference[1] - client[0] / client[1]) > 0.01:
        raise RuntimeError("unsupported_aspect_ratio")
    x, y = point
    if not (0 <= x < reference[0] and 0 <= y < reference[1]):
        raise RuntimeError("invalid_reference_point")
    return round(x * client[0] / reference[0]), round(y * client[1] / reference[1])


@dataclass
class Recognition:
    state: str
    scores: dict


class Recognizer:
    def __init__(self, root, controller, guard, profile):
        self.guard, self.profile = guard, profile
        self.events = EventLayout(root, profile['event_layout']) if 'event_layout' in profile else None
        self.event_context = None
        self.image_dir = root / "fixtures-private" / "image"
        self.templates = {}
        for spec in profile['states'].values():
            for anchor in spec['anchors']:
                filename = anchor['template']
                if filename not in self.templates:
                    template = read_image(self.image_dir / filename)
                    if template is None:
                        raise RuntimeError('invalid_private_anchor:' + filename)
                    self.templates[filename] = template

    def _resolve_variants(self, matches, scores):
        # Only the first (distinctive) label differs for these two families.
        # Do not score unrelated states against one another.
        for left, right in ((('ThemeTop', 'ThemeTopHover'), ('ThemeTopResume',)),
                            (('ExceedDetail',), ('BossBattleCommon', 'BossDetail', 'FinalBossDetail'))):
            a, b = ([s for s in family if s in matches] for family in (left, right))
            if not a or not b:
                continue
            first, second = (max(scores[s][0] for s in group) for group in (a, b))
            if max(first, second) >= .92 and abs(first - second) >= .04:
                remove = b if first > second else a
                matches = [s for s in matches if s not in remove]
        return matches

    def recognize(self, image, client):
        reference = self.profile["reference_size"]
        # DesktopDup can return the entire display: never interpret it as client input.
        if [image.shape[1], image.shape[0]] != client:
            raise RuntimeError("capture_not_client_sized")
        point_to_client((0, 0), reference, client)
        scaled = tuple(client) != tuple(reference)
        img = normalize(image, reference)
        matches, all_scores = [], {}
        for name, spec in self.profile["states"].items():
            matched = True
            scores = []
            for anchor in spec["anchors"]:
                x, y, w, h = anchor['box']
                reference_image = self.templates[anchor['template']]
                patch = img[y:y+h, x:x+w]
                if anchor.get('control'):
                    matched = control_visible(img, anchor, reference_image)
                    scores.append(float(matched))
                    if not matched:
                        break
                    continue
                if anchor.get('search'):
                    sx,sy,sw,sh = anchor['roi']
                    search = img[sy:sy+sh,sx:sx+sw]
                    _,score,_,location = cv2.minMaxLoc(cv2.matchTemplate(search,reference_image,cv2.TM_CCOEFF_NORMED))
                    min_score = max(.84, anchor.get('threshold',.94) - (.06 if scaled else 0.0))
                    if not (score >= min_score):
                        matched = False
                        scores.append(score)
                        break
                    px,py = location
                    patch = search[py:py+h,px:px+w]
                center = anchor.get('hover_center')
                if name == 'DifficultySelect':
                    center = (640, 155 if y < 250 else 423)
                if center and not label_matches(patch, reference_image):
                    # Only reviewed controls expand on hover. Re-evaluate the
                    # same artwork at its normal scale, keeping all other anchors.
                    candidate = unhover(img, anchor['box'], tuple(center))
                    if label_matches(candidate, reference_image):
                        scores.append(1.0)
                        continue
                if patch.shape != reference_image.shape:
                    raise RuntimeError('invalid_private_anchor')
                crop_width = anchor.get('crop_width')
                if crop_width is not None:
                    patch = patch[:, :crop_width]
                    reference_image = reference_image[:, :crop_width]
                gray = anchor.get('grayscale', False)
                base = anchor.get('threshold', .75 if gray else .94)
                # Fixed crops and the same scorer at every resolution.
                # Only account for the measured loss on resampled frames.
                mae_limit = anchor.get('max_mae', 12.) + (7 if scaled else 0)
                if not gray and cv2.absdiff(patch, reference_image).mean() > mae_limit:
                    matched = False
                    scores.append(None)
                    break
                bright = reference_image.max(axis=2) > 190
                if bright.any() and patch[bright].mean() < reference_image[bright].mean() * .65:
                    matched = False
                    break
                a, b = (cv2.cvtColor(t, cv2.COLOR_BGR2GRAY) for t in (patch, reference_image))
                score = float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0])
                scores.append(score)
                if score < base and not gray and scaled:
                    # Suppress high-frequency differences from resampling, but
                    # require independent agreement before accepting a weak hit.
                    a, b = (cv2.GaussianBlur(t, (5, 5), 1.) for t in (a, b))
                    soft = cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0]
                    matched = score >= max(.80, base - .12) and soft >= base - .04
                else:
                    matched = score >= base
                if not matched:
                    break
            all_scores[name] = scores
            for color in spec.get('colors', []):
                x,y,w,h=color['box']
                hsv=cv2.cvtColor(img[y:y+h,x:x+w],cv2.COLOR_BGR2HSV)
                mask=cv2.inRange(hsv,np.array(color['low']),np.array(color['high']))
                matched &= int(cv2.countNonZero(mask)) >= color['min_pixels']
            if matched:
                matches.append(name)
        if any(self.profile["states"][s].get("blocked", False) for s in matches):
            return Recognition("BLOCKED", all_scores)
        suppressed = {parent for s in matches for parent in self.profile["states"][s].get("suppresses", [])}
        matches = [s for s in matches if s not in suppressed]
        matches = self._resolve_variants(matches, all_scores)
        canonical = {self.profile['states'][s].get('canonical', s) for s in matches}
        if canonical == {'RestDetail'}:
            self.event_context = 'rest'
        elif canonical == {'EventDetail'}:
            self.event_context = 'event'
        elif canonical.intersection({'RouteMap','NormalBattleDetail','SpecialBattleDetail','LegionDetail',
                                      'BossDetail','StageIntro','ThemeTop','ThemeSelect','BattleAuto'}):
            self.event_context = None
        if self.events is not None and self.event_context != 'rest' and canonical.issubset({'EventNext'}):
            event = self.events.classify(img)
            if event:
                return Recognition(event, all_scores)
        return Recognition(canonical.pop() if len(canonical) == 1 else 'UNKNOWN', all_scores)
