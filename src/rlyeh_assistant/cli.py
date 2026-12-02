import argparse
import json
import time
import sys
from datetime import datetime, timezone
from pathlib import Path
from .window import find_game, info
from .safety import StopGuard
from .controller import Controller, CAPTURES, INPUTS, initialize, save_image

ROOT = Path(__file__).resolve().parents[2]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="MaaFramework PoC. F8 stops. Private artifacts only.")
    parser.add_argument("command", choices=["window", "capture", "recognize", "transition"])
    parser.add_argument("--capture", choices=CAPTURES, default="FramePool")
    parser.add_argument("--input", choices=INPUTS, default="SendMessageCursorLease")
    parser.add_argument("--name", default="capture")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--profile", type=Path, default=ROOT / "fixtures-private" / "profile.json")
    parser.add_argument("--execute", action="store_true", help="Enable the named single navigation transition")
    args = parser.parse_args()
    if not args.name.replace('-', '').replace('_', '').isalnum():
        parser.error("name must contain only letters/numbers/hyphen/underscore")
    guard = StopGuard(ROOT)
    initialize(ROOT)
    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    log_path = ROOT / "local" / "logs" / f"{run}.jsonl"
    def log(event, **data):
        row = dict(time=datetime.now(timezone.utc).isoformat(), event=event, **data)
        line = json.dumps(row, ensure_ascii=False)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, flush=True)
    try:
        window = find_game()
        log("window", **window)
        if args.command == "window":
            return
        if args.command == "transition" and args.execute and args.capture != "FramePool":
            raise RuntimeError("only_FramePool_validated_for_actions")
        ctrl = Controller(window, guard, args.capture, args.input)
        if args.command == "capture":
            for index in range(max(1, min(args.samples, 10))):
                started = time.perf_counter()
                image = ctrl.screenshot()
                elapsed = (time.perf_counter() - started) * 1000
                path = ROOT / "local" / "captures" / f"{args.name}-{args.capture}-{index}.png"
                save_image(path, image)
                log("capture", method=args.capture, shape=list(image.shape), latency_ms=round(elapsed, 1),
                    mean=round(float(image.mean()), 2), std=round(float(image.std()), 2), path=str(path),
                    foreground_after=info(window["hwnd"])["foreground"])
                time.sleep(0.2)
            return
        from .recognizer import Recognizer
        profile = json.loads(args.profile.read_text(encoding="utf-8-sig"))
        recog = Recognizer(ROOT, ctrl, guard, profile)
        if args.command == "recognize" or not args.execute:
            result = recog.recognize(ctrl.screenshot(), window["client"])
            log("recognition", state=result.state, scores=result.scores, dry_run=True)
            return
        from .machine import run_transition
        run_transition(ctrl, recog, profile, args.name, log)
    except Exception as exc:
        log("STOP", reason=str(exc))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
