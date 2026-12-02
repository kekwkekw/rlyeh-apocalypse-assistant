"""Single navigation PoC runner; the separately bounded Fast runner is fast.py."""
import time
from .recognizer import point_to_client
from .window import check_identity


def run_transition(controller, recognizer, profile, transition_name, log):
    action = profile["transitions"][transition_name]
    if action.get("kind") != "navigation" or action.get("max_clicks") != 1:
        raise RuntimeError("only_single_navigation_click_is_validated")
    source, target = action["from"], action["to"]
    if source == target or any(profile["states"][s].get("blocked") for s in (source, target)):
        raise RuntimeError("invalid_transition")
    for name in (source, target):
        if len(profile["states"][name]["anchors"]) < 2:
            raise RuntimeError("two_independent_anchors_required")
    # Stable precondition twice. A reused header alone cannot authorize a click.
    for _ in range(2):
        before = recognizer.recognize(controller.screenshot(), controller.window["client"])
        log("recognition", state=before.state, scores=before.scores)
        if before.state != source:
            raise RuntimeError(f"precondition:{before.state}")
        time.sleep(0.3)
    check_identity(controller.window)
    point = point_to_client(action["point"], profile["reference_size"], controller.window["client"])
    focus = controller.click(*point)
    log("click", point=point, input_method=controller.input_method, **focus)
    deadline = time.monotonic() + min(float(action.get("timeout_seconds", 8)), 15)
    stable = 0
    while time.monotonic() < deadline:
        after = recognizer.recognize(controller.screenshot(), controller.window["client"])
        log("recognition", state=after.state, scores=after.scores)
        if after.state == "BLOCKED":
            raise RuntimeError("blocked_dialog")
        stable = stable + 1 if after.state == target else 0
        if stable >= 2:
            log("PASS", transition=transition_name)
            return
        # UNKNOWN may be an animation; observation only, never click to recover.
        if after.state not in (source, target, "UNKNOWN"):
            raise RuntimeError("unexpected_state")
        time.sleep(0.3)
    raise RuntimeError("next_state_timeout:no_retry")
