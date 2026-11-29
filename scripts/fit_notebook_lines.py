"""Extract pen strokes and locate horizontal notebook rules."""
import cv2
import numpy as np


WIDTH = 768
RULES_AT_ANCHOR = [112, 152, 191, 231, 271, 312, 352]
ORIGINAL_NOTEBOOK_RULES = (72, 112, 152, 191, 231, 271, 312, 352, 393, 434, 474,
                           514, 554, 594, 634, 674, 715, 754, 794, 833, 871)


def extract_ink(image):
    rgb = np.asarray(image.convert('RGB'))
    color = rgb.astype(np.int16)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    contrast = background - gray
    neutral_or_warm = (color[:, :, 2] <= color[:, :, 1] - 3) | (gray < 67)
    core = (gray < 133) & (contrast > 49) & neutral_or_warm
    support = cv2.dilate(core.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    support &= (gray < 173) & (contrast > 31)
    alpha = np.where(support, np.clip(contrast / np.maximum(background - 28, 1), 0, 0.96), 0)
    return (alpha * 255).astype(np.uint8)


def trace_rules(paper, anchors=None):
    gray = np.array(paper.convert('L')).astype(np.float32)
    signal = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((13, 5), np.uint8)) - gray
    sample_x = np.arange(72, 649, 6)
    anchor = int(np.argmin(abs(sample_x - 360)))
    rules = []
    for first_y in RULES_AT_ANCHOR if anchors is None else anchors:
        found = np.empty(len(sample_x))
        found[anchor] = first_y
        for direction in [-1, 1]:
            for i in range(anchor + direction, -1 if direction < 0 else len(sample_x), direction):
                x = sample_x[i]
                expected = int(found[i - direction])
                candidates = np.arange(expected - 4, expected + 5)
                scores = signal[candidates, x-2:x+3].mean(axis=1) - 2*abs(candidates - expected)
                found[i] = candidates[np.argmax(scores)]
        # A smooth curve avoids stepping up or down between adjacent columns.
        interpolated = np.interp(np.arange(WIDTH), sample_x, found)
        rules.append(cv2.GaussianBlur(interpolated.reshape(1, -1), (21, 1), 3).ravel())
    return rules


def ink_groups(scaled):
    """Group strokes with the same horizontal footprint, including fractions."""
    occupied = np.flatnonzero((scaled > 14).any(axis=0))
    return [group for group in np.split(occupied, np.flatnonzero(np.diff(occupied) > 2) + 1) if group.size]
