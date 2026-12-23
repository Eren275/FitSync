"""The $1 Unistroke Recognizer (Wobbrock, Wilson & Li, UIST 2007).

Used twice in FITSYNC:
  * objects   the path of a tracked dumbbell (from YOLO) is one stroke
  * skeleton  one repetition becomes one stroke: the path of the wrists followed
              by the path of the shoulders, so their relative position is kept

Steps: resample to N points -> rotate -> scale -> translate -> golden section
search for the best angle.  Two documented changes to the original paper:
  * full rotation invariance is switched off, because "up" and "down" are
    different exercises; the search stays within +-20 degrees
  * thin strokes (a straight lift) are scaled uniformly, as $N does, because
    non-uniform scaling would blow up the noise of a line
"""
import json
import math
from pathlib import Path

from config import ONE_DOLLAR_DIR

N = 64
SIZE = 250.0
HALF_DIAGONAL = 0.5 * math.hypot(SIZE, SIZE)
PHI = 0.5 * (math.sqrt(5) - 1)


def path_length(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def resample(pts, n=N):
    pts = [tuple(p[:2]) for p in pts]
    step, acc = path_length(pts) / (n - 1), 0.0
    if step == 0:
        return [pts[0]] * n
    out, i = [pts[0]], 1
    while i < len(pts):
        d = math.dist(pts[i - 1], pts[i])
        if d and acc + d >= step:
            t = (step - acc) / d
            q = (pts[i - 1][0] + t * (pts[i][0] - pts[i - 1][0]),
                 pts[i - 1][1] + t * (pts[i][1] - pts[i - 1][1]))
            out.append(q)
            pts.insert(i, q)
            acc = 0.0
        else:
            acc += d
        i += 1
    while len(out) < n:
        out.append(pts[-1])
    return out[:n]


def centroid(pts):
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def rotate(pts, angle):
    cx, cy = centroid(pts)
    c, s = math.cos(angle), math.sin(angle)
    return [((x - cx) * c - (y - cy) * s + cx, (x - cx) * s + (y - cy) * c + cy) for x, y in pts]


def normalise(pts):
    pts = resample(pts)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    big = max(w, h) or 1e-9
    if min(w, h) / big < 0.3:
        sx = sy = SIZE / big
    else:
        sx, sy = SIZE / w, SIZE / h
    pts = [(x * sx, y * sy) for x, y in pts]
    cx, cy = centroid(pts)
    return [(x - cx, y - cy) for x, y in pts]


def distance_at(pts, template, angle):
    return sum(math.dist(a, b) for a, b in zip(rotate(pts, angle), template)) / len(template)


def best_distance(pts, template, limit=math.radians(20), tol=math.radians(2)):
    a, b = -limit, limit
    x1, x2 = PHI * a + (1 - PHI) * b, (1 - PHI) * a + PHI * b
    f1, f2 = distance_at(pts, template, x1), distance_at(pts, template, x2)
    while abs(b - a) > tol:
        if f1 < f2:
            b, x2, f2 = x2, x1, f1
            x1 = PHI * a + (1 - PHI) * b
            f1 = distance_at(pts, template, x1)
        else:
            a, x1, f1 = x1, x2, f2
            x2 = (1 - PHI) * a + PHI * b
            f2 = distance_at(pts, template, x2)
    return min(f1, f2)


class OneDollar:
    def __init__(self):
        self.templates = []                      # (label, normalised points)

    def add(self, label, pts):
        self.templates.append((label, normalise(pts)))

    @property
    def labels(self):
        return sorted({t[0] for t in self.templates})

    def recognize(self, pts):
        """-> (label, score 0..1) of the closest template."""
        if len(pts) < 5 or not self.templates:
            return None, 0.0
        p = normalise(pts)
        d, label = min((best_distance(p, t), name) for name, t in self.templates)
        return label, round(max(0.0, 1 - d / HALF_DIAGONAL), 3)


# ------------------------------------------------------------------ objects
# the object path we expect for every exercise rule (image y grows downwards)
EXPECTED_OBJECT = {"squat": "lower", "box_squat": "lower", "hinge": "lower",
                   "press": "raise", "curl": "raise"}


def builtin_object_strokes():
    """Geometric starting templates; recorded ones are added to them."""
    k = [i / 32 for i in range(33)]
    there_back = [math.sin(math.pi * t) for t in k]
    strokes = []
    for bend in (-0.15, 0.0, 0.15):
        strokes.append(("raise", [(bend * v, -v) for v in there_back]))
        strokes.append(("lower", [(bend * v, v) for v in there_back]))
    for sx in (-1, 1):
        strokes.append(("swing", [(sx * math.sin(2 * math.pi * t), 0.0) for t in k]))
        strokes.append(("swing", [(sx * v, 0.0) for v in there_back]))
        for start in range(0, 360, 45):
            a0 = math.radians(start)
            strokes.append(("circle", [(math.cos(a0 + sx * 2 * math.pi * t),
                                        math.sin(a0 + sx * 2 * math.pi * t)) for t in k]))
    return strokes


def is_loop(pts):
    """A deliberate circle: ends near its start and is about as wide as it is high."""
    xs, ys = [p[0] * 16 / 9 for p in pts], [p[1] for p in pts]       # picture is 16:9
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    size = max(w, h)
    gap = math.dist((xs[0], ys[0]), (xs[-1], ys[-1]))
    return size >= 0.15 and min(w, h) / size > 0.55 and gap < 0.45 * size


# ----------------------------------------------------------------- skeleton
def rep_to_stroke(frames):
    """One repetition (landmark frames) -> one stroke: wrists, then shoulders."""
    def mid(lm, a, b):
        return (lm[a][0] + lm[b][0]) / 2, (lm[a][1] + lm[b][1]) / 2
    return [mid(lm, 15, 16) for lm in frames] + [mid(lm, 11, 12) for lm in frames]


def save_stroke(kind, label, pts, folder=ONE_DOLLAR_DIR, name=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    n = len(list(folder.glob(f"{kind}__{label}__*.json"))) + 1
    path = folder / (name or f"{kind}__{label}__{n:02d}.json")
    path.write_text(json.dumps({"kind": kind, "label": label,
                                "points": [[round(x, 4), round(y, 4)] for x, y in pts]}), encoding="utf-8")
    return path


def load(kind, folder=ONE_DOLLAR_DIR):
    rec = OneDollar()
    if kind == "object":
        for label, pts in builtin_object_strokes():
            rec.add(label, pts)
    for f in sorted(Path(folder).glob(f"{kind}__*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        rec.add(d["label"], d["points"])
    return rec
