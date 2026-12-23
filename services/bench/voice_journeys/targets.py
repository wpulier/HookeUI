"""Offline journey fixture. Boxes are normalized to the eyepiece, polygons to the full frame."""
from __future__ import annotations

import math
from pathlib import Path
import tempfile

import cv2
import numpy as np


# The scripted responses use x=.38 and .59 of the 714 px padded disc.
TARGETS = ((554, 353), (704, 353))
RADIUS = 43
SIZE = (1280, 720)


def generate(folder: Path) -> Path:
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".mp4", delete=False) as temp:
        video = Path(temp.name)
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 30, SIZE, False)
    if not writer.isOpened():
        raise RuntimeError("Could not encode the synthetic test recording")
    base = np.zeros(SIZE[::-1], np.uint8)
    cv2.circle(base, (640, 360), 350, 54, -1)
    for (x, y), radius in [*((center, RADIUS) for center in TARGETS),
                           ((844, 383), 30), ((574, 232), 24), ((628, 450), 18), ((450, 415), 12)]:
        cv2.circle(base, (x, y), radius, 232, -1)
        cv2.circle(base, (x + 4, y - 2), round(radius * .4), 142, -1)
    try:
        # The simulator starts at frame 2650. Move a distractor continuously so
        # the media path must deliver changing frames while the two targets stay put.
        for i in range(3120):
            frame = base.copy()
            cv2.circle(frame, (round(630 + 85 * math.sin(i * .07)), 280), 16, 179, -1)
            writer.write(frame)
    finally:
        writer.release()
    return video


def overlaps(polygons: list) -> list[float]:
    """Intersection over union in anchor-frame pixels. Penalize both misses and excess area."""
    mask = np.zeros(SIZE[::-1], np.uint8)
    for polygon in polygons:
        if len(polygon) >= 3:
            cv2.fillPoly(mask, [np.rint(polygon).astype(np.int32)], 1)
    scores = []
    for center in TARGETS:
        expected = np.zeros_like(mask)
        cv2.circle(expected, center, RADIUS, 1, -1)
        scores.append(cv2.countNonZero(mask & expected) / cv2.countNonZero(mask | expected))
    return scores
