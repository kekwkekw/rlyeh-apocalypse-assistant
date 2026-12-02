"""Read-only startup and per-screen gates. No repair, purchase, or input here."""
import configparser
import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from .image_io import read_image

LOCALIZER_SHA256 = '45C1A7F7048FE1DF2C6BE7293B64AC882869807717A6783B2D3DE85293C74EAE'
REFERENCE = [1281, 670]
TICKET_BOX = (1180, 571, 59, 22)


def ticket_glyphs(image):
    x,y,w,h = TICKET_BOX
    patch = image[y:y+h,x:x+w]
    if patch.shape[:2] != (h,w):
        raise RuntimeError('ticket_count_unreadable')
    mask = cv2.inRange(patch, (190,190,190), (255,255,255))
    columns = np.flatnonzero(mask.any(axis=0))
    groups = np.split(columns, np.where(np.diff(columns)>1)[0]+1)
    glyphs = []
    for group in groups:
        if not len(group):
            continue
        part = mask[:,group[0]:group[-1]+1]
        ys = np.flatnonzero(part.any(axis=1))
        part = part[ys[0]:ys[-1]+1]
        if not 3 <= part.shape[1] <= 11 or not 9 <= part.shape[0] <= 15:
            raise RuntimeError('ticket_count_unreadable')
        glyphs.append(cv2.resize(part,(12,16),interpolation=cv2.INTER_NEAREST)>0)
    if not 1 <= len(glyphs) <= 4:
        raise RuntimeError('ticket_count_unreadable')
    return glyphs


def positive_ticket_balance(digits):
    """A recognized nonzero leading digit proves a conservative balance.

    Unknown trailing glyphs never become a fabricated exact count. Geometry and
    glyph dimensions are still checked by ticket_glyphs before this function.
    """
    if not 1 <= len(digits) <= 4 or digits[0] is None:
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
    profile['states']['NormalBattleDetail']['anchors'] = selected
    # Identify the page independently of settings/buttons that we can repair.
    profile['states']['BattleAuto']['anchors'] = [a for a in profile['states']['BattleAuto']['anchors'] if a['template'] != 'BattleAuto-2.png']
    profile['states']['DeckSelect']['anchors'] = [a for a in profile['states']['DeckSelect']['anchors'] if a['template'] != 'DeckSelect-0.png']
    return profile


class ScreenChecks:
    def __init__(self, root, use_skip_tickets=True):
        self.root = Path(root)
        self.use_skip_tickets = use_skip_tickets
        self.spec = json.loads((self.root/'fixtures-private/preflight.json').read_text())
        if use_skip_tickets and set(self.spec['ticket_digits']) != set('0123456789'):
            raise RuntimeError('ticket_digit_templates_incomplete')
        if any(not self.spec.get('screen_checks',{}).get(s) for s in ('DeckSelect','BattleAuto')):
            raise RuntimeError('setup_templates_incomplete')

    def ticket_balance(self, image):
        digits = []
        for glyph in ticket_glyphs(image):
            scores = sorted((min(float(np.mean(glyph != np.array(sample,dtype=bool)))
                                 for sample in samples), digit)
                            for digit,samples in self.spec['ticket_digits'].items())
            digits.append(int(scores[0][1]) if scores[0][0] <= .10 and scores[1][0]-scores[0][0] >= .035 else None)
        return positive_ticket_balance(digits)

    def tickets(self, image):
        balance = self.ticket_balance(image)
        if not balance['tickets_exact']:
            raise RuntimeError('ticket_count_unreadable')
        return balance['tickets']

    def battle_adjustment(self,image):
        image=cv2.resize(image,tuple(REFERENCE),interpolation=cv2.INTER_AREA)
        for spec in self.spec['screen_checks']['BattleAuto']:
            x,y,w,h=spec['box']
            ref=read_image(self.root/'fixtures-private/image'/spec['template'])
            patch=image[y:y+h,x:x+w]
            if ref is None:raise RuntimeError('missing_battle_setting_template')
            if float(cv2.absdiff(ref,patch).mean())>spec.get('max_mae',8):
                return spec['name'],(x+w//2,y+h//2)
        return None

    def check(self, state, image):
        image = cv2.resize(image, tuple(REFERENCE), interpolation=cv2.INTER_AREA)
        if state == 'NormalBattleDetail':
            if not self.use_skip_tickets:
                return {'skip_tickets': 'disabled', 'battle': 'normal_ui'}
            return self.ticket_balance(image)
        if state=='BattleAuto':
            return {'battle_settings':'adjust_on_run' if self.battle_adjustment(image) else 'matched'}
        checks = self.spec.get('screen_checks',{}).get(state,[])
        for spec in checks:
            x,y,w,h = spec['box']
            ref = read_image(self.root/'fixtures-private/image'/spec['template'])
            patch = image[y:y+h,x:x+w]
            if ref is None or ref.shape != patch.shape or float(cv2.absdiff(ref,patch).mean()) > spec.get('max_mae',8):
                raise RuntimeError('depart_unavailable' if state=='DeckSelect' else 'setup_not_reviewed:'+state+':'+spec['name'])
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
