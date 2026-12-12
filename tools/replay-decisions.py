"""Replay captured frames through the Fast preview path. No window or input device."""
import argparse
import csv
import json
from pathlib import Path
import random
import sys
import time

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from rlyeh_assistant.fast_runtime import FastRunner
from rlyeh_assistant.image_io import read_image
from rlyeh_assistant.preflight import ScreenChecks, runtime_profile
from rlyeh_assistant.recognizer import Recognizer
from rlyeh_assistant.strategy import Strategy
from rlyeh_assistant.vision import resource_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('captures', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--limit', type=int, default=24, help='per filename group')
    parser.add_argument('--position', choices=['top', 'bottom'], default='top')
    args = parser.parse_args()
    cv2.setNumThreads(1)
    profile = runtime_profile(json.loads(resource_file(ROOT, 'profile.json').read_text()))
    rec = Recognizer(ROOT, None, None, profile)
    runner = FastRunner(ROOT, None, rec, None, profile, lambda *a, **kw: None,
                        allow_start=True, screen_checks=ScreenChecks(ROOT),
                        strategy=Strategy(ROOT, difficulty='highest', event_position=args.position))
    groups = {}
    for f in sorted(args.captures.glob('fast-*.png')):
        groups.setdefault(f.stem.split('-')[-1], []).append(f)
    if not groups or args.limit < 1:
        parser.error('positive sample size and private captures required')
    rng = random.Random(42)
    first = ('ThemeSelect', 'DifficultySelect', 'ExceedEnhancement',
             'NormalBattleDetail', 'DeckSelect', 'RunResult')
    with args.output.open('x', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['file', 'hint', 'width', 'scale', 'state', 'action', 'ms'])
        for label in sorted(groups, key=lambda k: k not in first):
            files = groups[label]
            for path in rng.sample(files, min(args.limit, len(files))):
                original = read_image(path)
                if original is None:
                    raise ValueError(path)
                if abs(original.shape[1] / original.shape[0] - 1281 / 670) > .009:
                    continue
                for size in (1, .75, .80, .85, .95):
                    image = original if size == 1 else cv2.resize(
                        original, (round(1281 * size), round(670 * size)), interpolation=cv2.INTER_AREA)
                    rec.event_context = None
                    start = time.monotonic()
                    state = rec.recognize(image, list(image.shape[1::-1])).state
                    action = '-'
                    if state not in ('UNKNOWN', 'BLOCKED'):
                        try:
                            action = str(runner.plan(state, image).point)
                        except RuntimeError as exc:
                            action = str(exc)
                    writer.writerow([path.name, label, original.shape[1], size, state, action,
                                     round(1000 * (time.monotonic() - start), 2)])
                stream.flush()


if __name__ == '__main__':
    main()
