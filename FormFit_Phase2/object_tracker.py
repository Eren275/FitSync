"""YOLO object detection + tracking with persistent IDs (DB-01, DB-02, ...).

The detector is YOLOv8s trained for this project on dumbbells and bottles, because
the usual COCO models have no dumbbell class.  How it was trained and tested is in
models/yolo_dumbbell.json.  It runs on the CPU with onnxruntime, so the team does
not need PyTorch.
"""
import json
import math
from collections import deque

import cv2
import numpy as np

from config import MODEL_DIR, OBJECT_CONFIDENCE

MODEL = MODEL_DIR / "yolo_dumbbell.onnx"
PREFIX = {"dumbbell": "DB", "kettlebell": "KB"}        # other labels (bottle) are not tracked


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def centre(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


class YoloDetector:
    def __init__(self, path=MODEL, conf=OBJECT_CONFIDENCE, prop=None):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        self.net = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self.input = self.net.get_inputs()[0].name
        self.names = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))["names"]
        self.conf = conf
        self.prop = prop                  # e.g. "bottle": a stand-in that counts as a dumbbell

    def detect(self, bgr):
        """-> [(label, confidence, (x0, y0, x1, y1))], boxes normalised to 0..1."""
        h, w = bgr.shape[:2]
        k = 640 / max(h, w)
        small = cv2.resize(bgr, (round(w * k), round(h * k)))
        canvas = np.full((640, 640, 3), 114, np.uint8)
        canvas[:small.shape[0], :small.shape[1]] = small
        blob = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
        out = self.net.run(None, {self.input: blob})[0][0].T
        scores = out[:, 4:4 + len(self.names)]
        cls = scores.argmax(1)
        best = scores[np.arange(len(scores)), cls]
        keep = best >= self.conf
        out, cls, best = out[keep], cls[keep], best[keep]
        if not len(out):
            return []
        boxes = np.column_stack([out[:, 0] - out[:, 2] / 2, out[:, 1] - out[:, 3] / 2, out[:, 2], out[:, 3]])
        result = []
        for i in np.array(cv2.dnn.NMSBoxes(boxes.tolist(), best.tolist(), self.conf, 0.5)).flatten():
            x, y, bw, bh = boxes[i]
            label = self.names[cls[i]]
            if label == self.prop:
                label = "dumbbell"
            result.append((label, float(best[i]),
                           (max(0.0, x / k / w), max(0.0, y / k / h),
                            min(1.0, (x + bw) / k / w), min(1.0, (y + bh) / k / h))))
        return result


class Track:
    def __init__(self, tid, label, conf, box, now):
        self.id, self.label, self.conf, self.box = tid, label, conf, box
        self.seen, self.hits = now, 1
        self.velocity = (0.0, 0.0)
        self.path = deque([(now, *centre(box))], maxlen=120)

    def predicted(self, now):
        dt = min(now - self.seen, 0.5)
        dx, dy = self.velocity[0] * dt, self.velocity[1] * dt
        b = self.box
        return b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy

    def update(self, conf, box, now):
        (x0, y0), (x1, y1) = centre(self.box), centre(box)
        dt = max(now - self.seen, 1e-3)
        self.velocity = ((x1 - x0) / dt, (y1 - y0) / dt)
        self.conf, self.box, self.seen = conf, box, now
        self.hits += 1
        self.path.append((now, x1, y1))


class ObjectTracker:
    """Greedy matching on overlap + distance.  A hidden object keeps its ID."""

    def __init__(self, keep=4.0, max_jump=0.22, confirm=2):
        self.keep, self.max_jump, self.confirm = keep, max_jump, confirm
        self.tracks = []

    def _new_id(self, label):
        used = {t.id for t in self.tracks}
        i = 1
        while f"{PREFIX[label]}-{i:02d}" in used:
            i += 1
        return f"{PREFIX[label]}-{i:02d}"

    def update(self, detections, now):
        dets = [d for d in detections if d[0] in PREFIX]
        pairs = []
        for ti, t in enumerate(self.tracks):
            p = t.predicted(now)
            for di, (label, _, box) in enumerate(dets):
                dist = math.dist(centre(p), centre(box))
                overlap = iou(p, box)
                if label == t.label and (overlap > 0.1 or dist < self.max_jump):
                    pairs.append((overlap - dist, ti, di))
        used_t, used_d = set(), set()
        for _, ti, di in sorted(pairs, reverse=True):
            if ti in used_t or di in used_d:
                continue
            self.tracks[ti].update(dets[di][1], dets[di][2], now)
            used_t.add(ti)
            used_d.add(di)
        self.tracks = [t for t in self.tracks if now - t.seen <= self.keep]
        for di, (label, conf, box) in enumerate(dets):
            if di not in used_d:
                self.tracks.append(Track(self._new_id(label), label, conf, box, now))
        return self.items(now)

    def items(self, now):
        return [{"id": t.id, "label": t.label, "conf": round(t.conf, 2),
                 "box": [round(v, 4) for v in t.box], "hidden": now - t.seen > 0.6}
                for t in self.tracks if t.hits >= self.confirm]

    def stroke(self, since, until):
        """Path of the object that moved most in a time window (for $1)."""
        best, size = [], 0.0
        for t in self.tracks:
            pts = [(x, y) for ts, x, y in t.path if since <= ts <= until]
            if len(pts) >= 5:
                ext = max(max(p[i] for p in pts) - min(p[i] for p in pts) for i in (0, 1))
                if ext > size:
                    best, size = pts, ext
        return best if size >= 0.06 else []
