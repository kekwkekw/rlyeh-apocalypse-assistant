"""Maa templates and color guards over normalized client pixels; no OCR."""
from dataclasses import dataclass
import cv2
import numpy as np
import time
from maa.pipeline import JTemplateMatch, JRecognitionType
from maa.resource import Resource
from maa.tasker import Tasker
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
        self.resource = Resource()
        self.resource.use_cpu()
        guard.wait(self.resource.post_bundle(root / "fixtures-private"))
        self.tasker = Tasker()
        if not self.tasker.bind(self.resource, controller.native):
            raise RuntimeError("tasker_bind_failed")

    def recognize(self, image, client):
        reference = self.profile["reference_size"]
        # DesktopDup can return the entire display: never interpret it as client input.
        if [image.shape[1], image.shape[0]] != client:
            raise RuntimeError("capture_not_client_sized")
        point_to_client((0, 0), reference, client)
        scaled = client[0] < reference[0]
        interp = cv2.INTER_CUBIC if scaled else cv2.INTER_AREA
        img = cv2.resize(image, tuple(reference), interpolation=interp)
        matches, all_scores = [], {}
        for name, spec in self.profile["states"].items():
            matched = True
            scores = []
            for anchor in spec["anchors"]:
                x, y, w, h = anchor['box']
                reference_image = self.templates[anchor['template']]
                patch = img[y:y+h, x:x+w]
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
                if patch.shape != reference_image.shape:
                    raise RuntimeError('invalid_private_anchor')
                crop_width = anchor.get('crop_width')
                if crop_width is not None:
                    patch = patch[:, :crop_width]
                    reference_image = reference_image[:, :crop_width]
                mae_limit = anchor.get('max_mae', 12.0) + (7.0 if scaled else 0.0)
                mae = float(cv2.absdiff(patch, reference_image).mean())
                if not anchor.get('grayscale') and mae > mae_limit:
                    matched = False
                    scores.append(None)
                    break
                if anchor.get('grayscale') or crop_width is not None or scaled:
                    # JPEG/desktop scaling changes thin antialiased edges. Match the
                    # luminance and keep the modal brightness rejection.
                    bright = reference_image.max(axis=2) > 190
                    if bright.any() and float(patch[bright].mean()) < float(reference_image[bright].mean()) * .65:
                        matched = False
                        break
                    a = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
                    b = cv2.cvtColor(reference_image, cv2.COLOR_BGR2GRAY)
                    score = float(cv2.matchTemplate(a,b,cv2.TM_CCOEFF_NORMED)[0,0])
                    scores.append(score)
                    base_thr = anchor.get('threshold', .75 if anchor.get('grayscale') else .94)
                    min_score = max(.80, base_thr - .12) if (scaled and not anchor.get('grayscale')) else base_thr
                    if not (score >= min_score):
                        matched = False
                        break
                    continue
                params = JTemplateMatch(template=[anchor["template"]], roi=tuple(anchor["roi"]),
                                        threshold=[anchor.get("threshold", 0.94)])
                job = self.tasker.post_recognition(JRecognitionType.TemplateMatch, params, img)
                # A miss is a valid recognition outcome, not a retryable input error.
                deadline = time.monotonic() + 3
                while not job.done:
                    self.guard.check()
                    if time.monotonic() > deadline:
                        raise RuntimeError("recognition_timeout")
                    time.sleep(0.01)
                detail = job.get()
                hit = bool(detail and detail.nodes and detail.nodes[-1].recognition.hit)
                score = None
                if detail and detail.nodes:
                    best = detail.nodes[-1].recognition.best_result
                    if best is not None:
                        score = getattr(best, "score", None)
                # CCOEFF is insensitive to dimming. Also compare the absolute colors
                # at reviewed static locations so a modal overlay cannot authorize input.
                scores.append(score)
                matched &= hit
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
