"""Read-only startup and per-screen gates. No repair, purchase, or input here."""
import configparser
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from .image_io import read_image
from .vision import normalize, resource_file, skip_controls, control_visible, unhover

LOCALIZER_SHA256 = '45C1A7F7048FE1DF2C6BE7293B64AC882869807717A6783B2D3DE85293C74EAE'
REFERENCE = [1281, 670]
TICKET_BOX = (1180, 571, 59, 22)


def _extract_ticket_glyphs(gray, threshold):
    mask = (gray >= threshold).astype(np.uint8) * 255
    columns = np.flatnonzero(mask.any(axis=0))
    if not len(columns):
        return None
    groups = np.split(columns, np.where(np.diff(columns)>1)[0]+1)
    glyphs = []
    for group in groups:
        if not len(group):
            continue
        part = mask[:,group[0]:group[-1]+1]
        ys = np.flatnonzero(part.any(axis=1))
        part = part[ys[0]:ys[-1]+1]
        if not 3 <= part.shape[1] <= 12 or not 8 <= part.shape[0] <= 16:
            return None
        glyphs.append(cv2.resize(part,(12,16),interpolation=cv2.INTER_NEAREST)>0)
    return glyphs if 1 <= len(glyphs) <= 5 else None


def ticket_glyphs(image):
    x,y,w,h = TICKET_BOX
    patch = image[y:y+h,x:x+w]
    if patch.shape[:2] != (h,w):
        raise RuntimeError('ticket_count_unreadable')
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY) if patch.ndim == 3 else patch
    peak = int(gray.max())
    if peak < 165:
        raise RuntimeError('ticket_count_unreadable')
    for threshold in (190, max(175, int(peak * .83)), max(150, int(peak * .78)), max(140, int(peak * .72)), max(132, int(peak * .66))):
        glyphs = _extract_ticket_glyphs(gray, threshold)
        if glyphs is not None:
            return glyphs
    raise RuntimeError('ticket_count_unreadable')


def positive_ticket_balance(digits):
    """A recognized nonzero leading digit proves a conservative balance.

    Unknown trailing glyphs never become a fabricated exact count. Geometry and
    glyph dimensions are still checked by ticket_glyphs before this function.
    """
    if not 1 <= len(digits) <= 5 or digits[0] is None:
        raise RuntimeError('ticket_count_unreadable')
    if digits[0] == 0:
        if len(digits) == 1:
            raise RuntimeError('tickets_exhausted:no_purchase_or_fallback')
        raise RuntimeError('ticket_count_unreadable')
    if any(d is None for d in digits):
        return {'tickets_at_least': digits[0] * 10**(len(digits)-1), 'tickets_exact': False}
    return {'tickets': int(''.join(str(d) for d in digits)), 'tickets_exact': True}


def runtime_profile(profile, use_skip_tickets=True):
    """Keep the battle identity/decision anchors when skip availability is irrelevant."""
    import copy
    profile = copy.deepcopy(profile)
    anchors = profile['states']['NormalBattleDetail']['anchors']
    selected = [a for a in anchors if a['template'] in ('NormalBattleDetail-0.png', 'NormalBattleDetail-3.png')]
    if len(selected) != 2:
        raise RuntimeError('normal_battle_anchors_changed')
    # The transparent title icon can overlap a map node. Accept a second,
    # independent layout only with the decision button plus both skip controls.
    controls = skip_controls(anchors)
    if len(controls) == 2:
        profile['states']['NormalBattleWithSkip'] = dict(
            anchors=[dict(a, control=True) for a in controls + [
                next(a for a in selected if a['template'] == 'NormalBattleDetail-3.png')]],
            canonical='NormalBattleDetail', suppresses=['RouteMap'])
    profile['states']['NormalBattleDetail']['anchors'] = selected
    # Identify the page independently of settings/buttons that we can repair.
    profile['states']['BattleAuto']['anchors'] = [a for a in profile['states']['BattleAuto']['anchors'] if a['template'] != 'BattleAuto-2.png']
    profile['states']['DeckSelect']['anchors'] = [a for a in profile['states']['DeckSelect']['anchors'] if a['template'] != 'DeckSelect-0.png']
    # Rest recovery counts ("1 회복") and coin amounts ("300 획득") can vary by
    # theme/difficulty; keep stable text anchors without hardcoded numbers.
    for rest_state, drop in (('RestChoices', 'RestChoices-2.png'), ('RestElderSelected', 'RestElderSelected-2.png')):
        if rest_state in profile['states']:
            kept = [a for a in profile['states'][rest_state]['anchors'] if a['template'] != drop]
            if kept:
                profile['states'][rest_state]['anchors'] = kept
    for coin_state in ('RestCoins', 'RestCoinsBottom', 'RestCoinsSelected', 'RestCoinsBottomSelected'):
        if coin_state in profile['states']:
            for a in profile['states'][coin_state]['anchors']:
                if a['template'].endswith('-0.png') and a['box'][2] >= 250:
                    a['crop_width'] = 185
    return profile


class ScreenChecks:
    def __init__(self, root, use_skip_tickets=True):
        self.root = Path(root)
        self.use_skip_tickets = use_skip_tickets
        self.spec = json.loads(resource_file(self.root, 'preflight.json').read_text())
        profile = json.loads(resource_file(self.root, 'profile.json').read_text())
        controls = skip_controls(profile['states']['NormalBattleDetail']['anchors'])
        self.skip_controls = [(a, read_image(self.root/'fixtures-private/image'/a['template']))
                              for a in controls]
        if use_skip_tickets and set(self.spec['ticket_digits']) != set('0123456789'):
            raise RuntimeError('ticket_digit_templates_incomplete')
        if any(not self.spec.get('screen_checks',{}).get(s) for s in ('DeckSelect','BattleAuto')):
            raise RuntimeError('setup_templates_incomplete')

    def _score_glyphs(self, glyphs, max_err=.10, min_gap=.035):
        digits = []
        for glyph in glyphs:
            scores = sorted((min(float(np.mean(glyph != np.array(sample,dtype=bool)))
                                 for sample in samples), digit)
                            for digit,samples in self.spec['ticket_digits'].items())
            digits.append(int(scores[0][1]) if scores[0][0] <= max_err and scores[1][0]-scores[0][0] >= min_gap else None)
        return positive_ticket_balance(digits)

    def ticket_balance(self, image):
        x,y,w,h = TICKET_BOX
        patch = image[y:y+h,x:x+w]
        if patch.shape[:2] != (h,w):
            raise RuntimeError('ticket_count_unreadable')
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY) if patch.ndim == 3 else patch
        peak = int(gray.max())
        if peak < 165:
            raise RuntimeError('ticket_count_unreadable')
        last_error = None
        for threshold, max_err, min_gap in (
            (190, .10, .035),
            (max(175, int(peak * .83)), .14, .035),
            (max(150, int(peak * .78)), .14, .030),
            (max(140, int(peak * .72)), .15, .030),
            (max(132, int(peak * .66)), .15, .025),
        ):
            glyphs = _extract_ticket_glyphs(gray, threshold)
            if glyphs is None:
                continue
            try:
                return self._score_glyphs(glyphs, max_err=max_err, min_gap=min_gap)
            except RuntimeError as exc:
                if str(exc).startswith('tickets_exhausted'):
                    raise
                last_error = exc
        raise last_error or RuntimeError('ticket_count_unreadable')

    def tickets(self, image):
        balance = self.ticket_balance(image)
        if not balance['tickets_exact']:
            raise RuntimeError('ticket_count_unreadable')
        return balance['tickets']

    def battle_adjustment(self,image):
        image=normalize(image,REFERENCE)
        for spec in self.spec['screen_checks']['BattleAuto']:
            x,y,w,h=spec['box']
            ref=read_image(self.root/'fixtures-private/image'/spec['template'])
            patch=image[y:y+h,x:x+w]
            if ref is None:raise RuntimeError('missing_battle_setting_template')
            if float(cv2.absdiff(ref,patch).mean())>spec.get('max_mae',8):
                return spec['name'],(x+w//2,y+h//2)
        return None

    def check(self, state, image):
        image = normalize(image, REFERENCE)
        if state == 'NormalBattleDetail':
            if not self.use_skip_tickets:
                return {'skip_tickets': 'disabled', 'battle': 'normal_ui'}
            balance = self.ticket_balance(image)
            if len(self.skip_controls) != 2 or not all(
                    control_visible(image, a, t) for a, t in self.skip_controls):
                raise RuntimeError('skip_button_unrecognized')
            return balance
        if state=='BattleAuto':
            return {'battle_settings':'adjust_on_run' if self.battle_adjustment(image) else 'matched'}
        checks = self.spec.get('screen_checks',{}).get(state,[])
        for spec in checks:
            x,y,w,h = spec['box']
            ref = read_image(self.root/'fixtures-private/image'/spec['template'])
            patch = image[y:y+h,x:x+w]
            if ref is not None and ref.shape == patch.shape:
                limit = spec.get('max_mae', 8)
                if cv2.absdiff(ref, patch).mean() <= limit:
                    continue
                center = spec.get('hover_center')
                if center and cv2.absdiff(ref, unhover(image, spec['box'], tuple(center))).mean() <= limit:
                    continue
            if state == 'DeckSelect':
                raise RuntimeError('depart_unavailable')
            raise RuntimeError('setup_not_reviewed:' + state + ':' + spec['name'])
        return {s['name']: 'matched' for s in checks}


def startup_checks(root, window, cursor, *, pending_allowed=False, input_method='SendMessageCursorLease'):
    root = Path(root)
    w,h = window['client']
    if window['iconic'] or min(w,h) <= 0 or abs(w/h-REFERENCE[0]/REFERENCE[1]) > .01:
        raise RuntimeError('unsupported_window:client_aspect_or_minimized')
    x,y=window['origin']; w,h=window['client']
    if input_method != 'AnchoredTouch' and x <= cursor[0] < x+w and y <= cursor[1] < y+h:
        raise RuntimeError('cursor_inside_game:move_outside_before_start')
    if input_method=='AnchoredTouch' and window.get('foreground',0)==window.get('hwnd',-1):
        raise RuntimeError('touch_requires_background')
    return {'window':'matched', 'input_method':input_method,
            'patch':'Korean UI recognition; no binary version pin',
            'deferred':['ticket balance at normal battle','depart button','auto battle settings']}
