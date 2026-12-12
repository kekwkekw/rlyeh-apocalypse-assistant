"""Shared geometry and visual evidence for recognition and decision making."""
from pathlib import Path

import cv2


def resource_file(root, name):
    # Source builds and the packager use resources. Installed builds only
    # contain fixtures-private. Never mix two revisions if a file is missing.
    root = Path(root)
    base = root / 'resources'
    return (base if base.is_dir() else root / 'fixtures-private') / name


def normalize(image, reference=(1281, 670)):
    if image.shape[1::-1] == tuple(reference):
        return image
    mode = cv2.INTER_CUBIC if image.shape[1] < reference[0] else cv2.INTER_AREA
    return cv2.resize(image, tuple(reference), interpolation=mode)


def unhover(image, box, center):
    """Undo the 104% row highlight around its center, clipped to the anchor."""
    x, y, w, h = box
    transform = cv2.getRotationMatrix2D(center, 0, 1 / 1.04)
    transform[:, 2] -= (x, y)
    return cv2.warpAffine(image, transform, (w, h), flags=cv2.INTER_CUBIC)


def skip_controls(anchors):
    return [a for a in anchors if a['template'] in ('NormalBattleDetail-1.png', 'NormalBattleDetail-2.png')]


def control_visible(image, anchor, template):
    x, y, w, h = anchor['box']
    patch = image[y:y+h, x:x+w]
    if template is None or template.shape != patch.shape:
        return False
    # A few luminous pixels of the miniature ticket disappear on downsampling.
    # Match its complete color pattern, not a per-pixel highlight threshold.
    a, b = (cv2.GaussianBlur(t, (5, 5), 1.) for t in (patch, template))
    return (cv2.absdiff(patch, template).mean() < 19
            and cv2.absdiff(a, b).mean() < 8
            and cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0] >= .96)


def label_matches(patch, template, *, icon=False):
    """Require both structure and absolute color, even on a softened edge."""
    if template is None or patch.shape != template.shape:
        return False
    if cv2.absdiff(patch, template).mean() > (26 if icon else 23):
        return False
    bright = template.max(axis=2) > 170
    if bright.any() and patch[bright].mean() < template[bright].mean() * .68:
        return False
    a, b = (cv2.GaussianBlur(t, (5, 5), 1.0) for t in (patch, template))
    return (cv2.absdiff(a, b).mean() <= 10
            and cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0] >= .95)
