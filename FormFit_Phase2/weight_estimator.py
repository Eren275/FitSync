"""Contribution 2: how heavy is the dumbbell?  Uses only the webcam.

A picture shows no mass, so two kinds of evidence are used and the answer is "unknown"
when neither is good enough:

  1. number   the weight printed or moulded on the dumbbell is read (text recognition,
              four rotations, because a dumbbell is rarely held upright)
  2. my set   the person's own dumbbells are registered once with their weight.  Later
              they are recognised by length and colour, also when no number is visible.

The length in centimetres comes from the skeleton: MediaPipe gives the same joints in
pixels and in metres, so the body is the ruler and no marker is needed.

    python weight_estimator.py --learn 5       register your 5 kg dumbbell (webcam)
    python weight_estimator.py --list | --forget
    python weight_estimator.py --image photo.jpg
"""
import argparse
import json
import math
import re
from collections import Counter, deque

import cv2
import numpy as np

from config import DATA_DIR

MY_SET = DATA_DIR / "my_dumbbells.json"
LB = 0.45359237
# sizes that are sold; a bare number must be one of them
KG = [1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 7.5, 8, 9, 10, 12, 12.5, 14, 15, 16, 17.5, 18, 20, 22, 22.5, 24, 25, 26, 27.5,
      28, 30, 32, 32.5, 34, 35, 36, 38, 40, 42.5, 45, 50]
LBS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100]
WITH_UNIT = re.compile(r"(?<![\d.])(\d{1,3}(?:[.,]\d{1,2})?)\s*(KGS?|LBS?|POUNDS?)(?![A-Z])")
UNIT_ONLY = {"kg": re.compile(r"^KGS?\W*$"), "lb": re.compile(r"^[LI1]BS?\W*$")}      # "Ibs" is a common misreading
BARE = re.compile(r"^\W*(\d{1,3}(?:[.,]\d{1,2})?)\W*$")
VOTES, NEEDED = 12, 3               # the same answer in 3 of the last 12 looks
SAME_LENGTH, SAME_COLOUR = 0.12, 0.35


def parse(text, unit="kg"):
    """'5 LBS' -> (2.27, True, '5 lb').  -> (kg, unit was printed, label) or None"""
    t = text.upper().replace(",", ".").strip()
    m = WITH_UNIT.search(t)
    if m:
        v, pounds = float(m[1]), m[2][0] != "K"
        if 0.4 <= v <= (150 if pounds else 70):
            return round(v * LB, 2) if pounds else v, True, f"{v:g} {'lb' if pounds else 'kg'}"
        return None
    m = BARE.match(t)
    if m and float(m[1]) in (LBS if unit == "lb" else KG):
        v = float(m[1])
        return round(v * LB, 2) if unit == "lb" else v, False, f"{v:g} {unit}"
    return None


class NumberReader:
    """Reads the weight on a cut-out of the dumbbell."""

    def __init__(self, unit="kg", min_score=0.75):
        from rapidocr_onnxruntime import RapidOCR
        self.ocr = RapidOCR(intra_op_num_threads=2)
        self.unit, self.min_score = unit, min_score

    def read(self, crop, step=None):
        """-> {'kg', 'label', 'score', 'unit'} or None

        step=None looks at all sizes and rotations (a single photo).  With a running number
        only two of the eight views are read, so live video stays fast; WeightEstimator then
        asks for the same answer in several pictures instead.
        """
        views = [(z, turn) for z in ((480, 0), (640, 40)) for turn in
                 (None, cv2.ROTATE_180, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE)]
        if step is not None:
            views = [views[(2 * step + i) % 8] for i in (0, 1)]
        h, w = crop.shape[:2]
        if max(h, w) < 60:                         # too small, a guess would be noise
            return None
        seen = {}                                  # label -> [kg, unit printed, scores]
        for (size, border), turn in views:         # moulded digits need another scale than printed ones
            k = size / max(h, w)
            img = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA)
            if border:
                img = cv2.copyMakeBorder(img, border, border, border, border, cv2.BORDER_REPLICATE)
            res, _ = self.ocr(img if turn is None else cv2.rotate(img, turn), use_cls=False)
            texts = [(t, float(c)) for _, t, c in res or []]
            unit = next((u for t, c in texts for u in ("kg", "lb") if c >= 0.7 and UNIT_ONLY[u].match(t.strip().upper())), None)
            for text, score in texts:
                p = parse(text, unit or self.unit)
                if p and score >= self.min_score:
                    e = seen.setdefault(p[2], [p[0], p[1] or bool(unit), []])
                    e[1] = e[1] or p[1]
                    e[2].append(score)
        # one look can be a misread logo or half of a longer number, so a bare number needs two
        good = {k: e for k, e in seen.items() if e[1] or len(e[2]) >= 2 or step is not None}
        if not good:
            return None
        # "5" next to "35" is a part of it: prefer the longer number
        label = max(good, key=lambda k: (good[k][1], sum(good[k][2]) + 0.5 * len(k.split()[0].replace(".", ""))))
        kg, printed, scores = good[label]
        return {"kg": kg, "label": label, "score": round(max(scores), 2), "unit": printed}


# ------------------------------------------------------------------ size and colour
def pixels_per_metre(lm, w, h):
    """The body as a ruler: the same limbs in pixels and in metres (parts parallel to the picture)."""
    if not lm or len(lm[0]) < 6:
        return None
    ratios = []
    for a, b in ((11, 12), (23, 24), (11, 23), (12, 24), (23, 25), (24, 26), (11, 13), (12, 14)):
        if min(lm[a][2], lm[b][2]) < 0.6:
            continue
        px = math.hypot((lm[a][0] - lm[b][0]) * w, (lm[a][1] - lm[b][1]) * h)
        m = math.hypot(lm[a][3] - lm[b][3], lm[a][4] - lm[b][4])
        if m > 0.10:
            ratios.append(px / m)
    if len(ratios) < 3:
        return None
    return float(np.median(ratios))


def look(frame, box, lm):
    """Length in cm (None if unknown) and colour histogram of the dumbbell in one picture."""
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    crop = frame[int(max(0, y0)):int(y1), int(max(0, x0)):int(x1)]
    if crop.size == 0:
        return None
    ppm = pixels_per_metre(lm, w, h)
    long, short = max(x1 - x0, y1 - y0), max(1.0, min(x1 - x0, y1 - y0))
    # only a side-on dumbbell shows its real length; end-on or diagonal pictures are skipped
    cm = 100 * long / ppm if ppm and long / short >= 1.6 else None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    ch, cw = hsv.shape[:2]
    if cw >= ch:                                   # the ends have the colour, the middle has the hand
        ends = np.concatenate([hsv[:, :max(1, cw // 4)].reshape(-1, 3), hsv[:, -max(1, cw // 4):].reshape(-1, 3)])
    else:
        ends = np.concatenate([hsv[:max(1, ch // 4)].reshape(-1, 3), hsv[-max(1, ch // 4):].reshape(-1, 3)])
    hist = cv2.calcHist([ends.reshape(-1, 1, 3)], [0, 1, 2], None, [8, 3, 3], [0, 180, 0, 256, 0, 256]).flatten()
    return {"cm": cm, "colour": (hist / max(1.0, hist.sum())).round(4).tolist()}


def colour_distance(a, b):
    """0 = same colours, 1 = nothing in common (Bhattacharyya)."""
    return math.sqrt(max(0.0, 1 - float(np.sqrt(np.array(a) * np.array(b)).sum())))


def load_set(path=MY_SET):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def match_set(seen, mine):
    """-> the registered dumbbell that fits, or None when none or more than one fits."""
    if not seen or seen["cm"] is None:
        return None
    fits = []
    for d in mine:
        off = abs(seen["cm"] - d["cm"]) / d["cm"]
        col = colour_distance(seen["colour"], d["colour"])
        if off <= SAME_LENGTH and col <= SAME_COLOUR:
            fits.append((off / SAME_LENGTH + col / SAME_COLOUR, d))
    fits.sort(key=lambda f: f[0])
    if not fits or (len(fits) > 1 and fits[1][0] - fits[0][0] < 0.25 and fits[1][1]["kg"] != fits[0][1]["kg"]):
        return None
    return fits[0][1]


class WeightEstimator:
    """Collects looks at each tracked dumbbell until the same answer comes back often enough."""

    def __init__(self, unit="kg", path=MY_SET, reader=None):
        self.path, self.mine = path, load_set(path)
        self.reader = reader or NumberReader(unit)
        self.votes, self.known, self.steps = {}, {}, {}

    def update(self, tid, frame, box, lm, mirrored=False):
        """-> {'kg', 'label', 'source'} or None (unknown).  mirrored: digits must be turned back first"""
        h, w = frame.shape[:2]
        crop = frame[int(max(0, box[1]) * h):int(box[3] * h), int(max(0, box[0]) * w):int(box[2] * w)]
        got = None
        if crop.size:
            self.steps[tid] = self.steps.get(tid, -1) + 1
            r = self.reader.read(cv2.flip(crop, 1) if mirrored else crop, self.steps[tid])
            if r:
                got = (r["kg"], r["label"], "number")
            elif self.mine:
                d = match_set(look(frame, box, lm), self.mine)
                got = (d["kg"], f"{d['kg']:g} kg", "my set") if d else None
        v = self.votes.setdefault(tid, deque(maxlen=VOTES))
        v.append(got)
        (best, n), = Counter(x for x in v if x).most_common(1) or [(None, 0)]
        if n >= NEEDED:
            self.known[tid] = {"kg": best[0], "label": best[1], "source": best[2]}
        return self.known.get(tid)

    def forget(self, alive):
        for tid in [t for t in self.votes if t not in alive]:
            self.votes.pop(tid)
            self.known.pop(tid, None)
            self.steps.pop(tid, None)


# ------------------------------------------------------------------ registration
def learn(kg, camera=0, looks=25):
    import mediapipe as mp
    from face_service import open_camera
    from object_tracker import YoloDetector
    from vision_service import to_list
    det, cap, got = YoloDetector(), open_camera(camera), []
    print("Stand 1.5 to 2.5 m away and hold the dumbbell sideways in front of you. Turn it slowly. Q stops.")
    with mp.solutions.holistic.Holistic(model_complexity=1) as holistic:
        while cap.isOpened() and len(got) < looks:
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            lm = to_list(holistic.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
            for label, _, box in sorted(det.detect(frame), key=lambda d: -d[1])[:1]:
                s = look(frame, box, lm) if label == "dumbbell" else None
                if s and s["cm"]:
                    got.append(s)
                h, w = frame.shape[:2]
                cv2.rectangle(frame, (int(box[0] * w), int(box[1] * h)), (int(box[2] * w), int(box[3] * h)), (191, 212, 45), 3)
            cv2.putText(frame, f"{kg:g} kg: {len(got)}/{looks}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 200), 2)
            cv2.imshow("FITSYNC dumbbell", frame)
            if cv2.waitKey(1) == ord("q"):
                break
    cap.release()
    cv2.destroyAllWindows()
    if len(got) < 10:
        raise SystemExit("Not enough clear pictures. Hold it sideways, with light from the front, and try again.")
    cm = float(np.median([g["cm"] for g in got]))
    mine = [d for d in load_set() if d["kg"] != kg]
    mine.append({"kg": kg, "cm": round(cm, 1), "colour": np.mean([g["colour"] for g in got], 0).round(4).tolist()})
    MY_SET.write_text(json.dumps(sorted(mine, key=lambda d: d["kg"])), encoding="utf-8")
    print(f"Saved: {kg:g} kg, about {cm:.0f} cm long.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--learn", type=float, metavar="KG")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--forget", action="store_true", help="delete the registered dumbbells")
    ap.add_argument("--image")
    ap.add_argument("--unit", choices=["kg", "lb"], default="kg", help="meaning of a number without unit")
    a = ap.parse_args()
    if a.learn:
        learn(a.learn)
    elif a.forget:
        MY_SET.unlink(missing_ok=True)
        print("deleted")
    elif a.image:
        from object_tracker import YoloDetector
        img = cv2.imread(a.image)
        if img is None:
            raise SystemExit("cannot open the picture")
        reader, (h, w) = NumberReader(a.unit), img.shape[:2]
        for label, conf, b in YoloDetector().detect(img):
            if label == "dumbbell":
                print(f"dumbbell {conf:.2f}:", reader.read(img[int(b[1] * h):int(b[3] * h), int(b[0] * w):int(b[2] * w)])
                      or "weight not readable")
    else:
        for d in load_set():
            print(f"{d['kg']:g} kg  {d['cm']:.0f} cm")
        if not load_set():
            print("No dumbbells registered yet. Example: python weight_estimator.py --learn 5")


if __name__ == "__main__":
    main()
