"""Replay real private captures through Maa and Fast; native input is disconnected.

Event families are deliberately withheld to model unregistered events. This is
fault injection, not a claim to have encountered a new random event live.
"""
import copy
import json
from pathlib import Path
import sys
import tempfile
import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from rlyeh_assistant.controller import Controller, initialize
from rlyeh_assistant.fast_runtime import FastRunner
from rlyeh_assistant.recognizer import Recognizer
from offline_support import Guard, Controller


class Replay:
    def __init__(self, controller, image):
        self.native, self.window, self.image = controller.native, controller.window, image
        self.input_method = 'Offline'
        self.clicks = 0
    def screenshot(self):
        return self.image.copy()
    def click(self, *_):
        self.clicks += 1
        raise AssertionError('REPLAY_ATTEMPTED_INPUT')
    def release_input(self):
        pass


initialize(ROOT)
guard = Guard()
controller = Controller()
profile = json.loads((ROOT / 'fixtures-private/profile.json').read_text())
manifest = json.loads((ROOT / 'fixtures-private/manifest.json').read_text())
cases = [
    ('unregistered_mission_popup', 'unregistered-mission-after.png', [], None),
    ('blocked_help', 'blocked-help-after.png', [], None),
    ('unknown_cost_currency', manifest['states']['WagerChoices']['source'], [], 'EventChoices'),
    ('unregistered_rest', manifest['states']['RestChoices']['source'], ['RestChoices','RestElderSelected'], None),
    ('popup_before_planned_click', 'unregistered-mission-after.png', [], 'ThemeTop'),
]
results = []
for name, source, withheld, planned in cases:
    local_profile = copy.deepcopy(profile)
    for state in withheld:
        local_profile['states'].pop(state)
    image = cv2.imread(str(ROOT / 'local/captures' / source))
    if image is None:
        raise RuntimeError('missing_replay_image')
    if name == 'unknown_cost_currency':
        image[376:413,828:900] = (20,20,190)
    replay = Replay(controller, image)
    recog = Recognizer(ROOT, replay, guard, local_profile)
    observed = recog.recognize(image, replay.window['client']).state
    with tempfile.TemporaryDirectory(dir=ROOT / 'local', prefix='replay-') as temporary:
        task_root = Path(temporary)
        (task_root / 'local').mkdir()
        runner = FastRunner(task_root, replay, recog, guard, local_profile, lambda *_a, **_k: None,
                            execute=True, allow_start=True)
        if planned:
            runner.stable = lambda *_a, **_k: (planned, image)
        try:
            runner.run_once(name)
            reason = 'DID_NOT_STOP'
        except RuntimeError as exc:
            reason = str(exc)
        passed = replay.clicks == 0 and (reason in ('event_cost_currency_unrecognized','blocked_screen','next_state_timeout','unrecognized_event_choices')
                                        or reason.startswith('pre_click_state_changed:'))
        row = dict(case=name, source=source, withheld=withheld, recognition=observed,
                   stop_reason=reason, attempted_clicks=replay.clicks, passed=passed)
        results.append(row)
        print(json.dumps(row), flush=True)
(ROOT / 'local/unknown-replay-verification.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
if not all(row['passed'] for row in results):
    raise SystemExit(2)
