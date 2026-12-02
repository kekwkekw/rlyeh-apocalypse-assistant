"""Crop user-reviewed local anchors. Manifest and images stay private.

Usage: python tools/build-fixtures.py fixtures-private/manifest.json
Manifest: {reference_size:[w,h], states:{name:{source, crops:[[x,y,w,h],...],
blocked:false}}, transitions:{...}}. Source files must be local/captures PNGs.
"""
import json
import sys
from pathlib import Path
import cv2

root = Path(__file__).resolve().parents[1]
manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
image_dir = root / "fixtures-private" / "image"
image_dir.mkdir(parents=True, exist_ok=True)
profile = {"reference_size": manifest["reference_size"], "states": {}, "transitions": manifest["transitions"]}
for name, state in manifest["states"].items():
    if state.get('retired'):
        continue  # Keep historical examples for replay, outside runtime recognition.
    source = (root / "local" / "captures" / state["source"]).resolve()
    source.relative_to(root / "local" / "captures")
    image = cv2.imread(str(source))
    if image is None or [image.shape[1], image.shape[0]] != manifest["reference_size"]:
        raise ValueError("source size mismatch")
    anchors = []
    for i, (x,y,w,h) in enumerate(state["crops"]):
        if min(x,y) < 0 or min(w,h) < 8 or x+w > image.shape[1] or y+h > image.shape[0]:
            raise ValueError("invalid ROI")
        filename = f"{name}-{i}.png"
        crop = image[y:y+h, x:x+w]
        if crop.std() < 5:
            raise ValueError("anchor lacks visual detail")
        if not cv2.imwrite(str(image_dir / filename), crop):
            raise OSError(filename)
        anchors.append({"template": filename, "roi": [max(0,x-3),max(0,y-3),w+6,h+6],
                        "box": [x,y,w,h], "threshold":state.get('threshold',0.94),
                        "max_mae":state.get('anchor_mae',{}).get(str(i),12.0)})
        if str(i) in state.get('search_roi',{}):
            anchors[-1].update(roi=state['search_roi'][str(i)], search=True)
    profile["states"][name] = {"anchors": anchors, "blocked": state.get("blocked", False), "suppresses": state.get("suppresses", []), "colors":state.get("colors",[])}
    if 'canonical' in state:
        profile['states'][name]['canonical'] = state['canonical']
if 'event_layout' in manifest:
    profile['event_layout'] = manifest['event_layout']
    for asset in manifest['event_assets']:
        source = (root/'local/captures'/asset['source']).resolve()
        source.relative_to(root/'local/captures')
        image = cv2.imread(str(source))
        x,y,w,h = asset['box']
        if image is None or min(x,y) < 0 or min(w,h) < 8 or x+w > image.shape[1] or y+h > image.shape[0]:
            raise ValueError('invalid event asset')
        destination = (image_dir/asset['template']).resolve()
        destination.relative_to(image_dir.resolve())
        if not cv2.imwrite(str(destination),image[y:y+h,x:x+w]):
            raise OSError(destination)
(root / "fixtures-private" / "profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
print("Built private anchors:", list(profile["states"]))
