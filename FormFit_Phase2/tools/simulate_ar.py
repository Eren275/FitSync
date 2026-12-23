"""Test picture for the Unity AR view without a camera.

Draws a moving ArUco marker into a plain scene, runs the REAL marker detector on it
and streams it through a small hub, exactly like vision_service.py does.

    python tools/simulate_ar.py                  (then start FITSYNC_AR.exe)
    python tools/simulate_ar.py --screen S08 --rule squat --port 65440
"""
import argparse
import base64
import math
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import CAMERA_HFOV, MARKER_SIZE_M  # noqa: E402
from hub_server import Hub  # noqa: E402
from protocol import connect  # noqa: E402
from vision_service import MarkerFinder  # noqa: E402

EXERCISE = {"squat": "goblet_squat", "press": "db_shoulder_press", "curl": "db_bicep_curl",
            "hinge": "db_romanian_deadlift", "box_squat": "box_squat"}


def scene(t, w=1280, h=720, distance=0.75):
    """Camera picture (not mirrored) with a printed marker held towards the camera."""
    img = np.full((h, w, 3), (96, 88, 80), np.uint8)
    img[int(h * .72):] = (70, 78, 92)
    marker = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), 0, 600)
    sheet = cv2.cvtColor(cv2.copyMakeBorder(marker, 120, 120, 120, 120, cv2.BORDER_CONSTANT, value=255),
                         cv2.COLOR_GRAY2BGR)
    f = w / 2 / math.tan(math.radians(CAMERA_HFOV / 2))
    yaw, half = math.radians(25 * math.sin(t)), MARKER_SIZE_M / 2 * 840 / 600
    pts = []
    for x, y in ((-half, -half), (half, -half), (half, half), (-half, half)):
        px, pz = x * math.cos(yaw) + 0.12, distance + x * math.sin(yaw)
        pts.append((f * px / pz + w / 2, f * (y + 0.14) / pz + h / 2))
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [840, 0], [840, 840], [0, 840]]), np.float32(pts))
    mask = cv2.warpPerspective(np.full((840, 840), 255, np.uint8), m, (w, h))
    warped = cv2.warpPerspective(sheet, m, (w, h))
    img[mask > 0] = warped[mask > 0]
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=65434)
    ap.add_argument("--screen", default="S07")
    ap.add_argument("--rule", choices=sorted(EXERCISE), default="squat")
    ap.add_argument("--seconds", type=float, default=600)
    a = ap.parse_args()
    hub = Hub("127.0.0.1", a.port, verbose=False)
    hub.start()
    s = hub.session
    s.screen, s.exercise, s.reps, s.sets = a.screen, EXERCISE[a.rule], 4, 2
    if a.screen == "S08":
        s.cue = "knees_in"
    s.tick = lambda *_: None                      # keep the requested screen
    vis, finder, t0 = connect("vision", port=a.port, verbose=False), MarkerFinder(), time.time()
    found = total = 0
    while time.time() - t0 < a.seconds:
        t = time.time() - t0
        img = scene(t)
        markers = finder.find(img)
        total, found = total + 1, found + bool(markers)
        small = cv2.resize(cv2.flip(img, 1), (800, 450))
        jpg = base64.b64encode(cv2.imencode(".jpg", small)[1]).decode("ascii")
        vis.send({"type": "frame", "jpg": jpg, "w": 800, "h": 450, "hfov": CAMERA_HFOV, "markers": markers})
        vis.send({"type": "objects", "items": [{"id": "DB-01", "label": "dumbbell", "conf": 0.8, "hidden": False,
                                                "box": [0.72, 0.42, 0.84, 0.56]}]})
        time.sleep(0.05)
    print(f"marker found in {found}/{total} pictures")
    hub.stop()


if __name__ == "__main__":
    main()
