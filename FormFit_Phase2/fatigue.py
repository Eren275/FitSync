"""Contribution 1: does the person look tired?  Uses only the webcam.

A tired muscle moves the same weight more slowly.  In strength training the loss of
velocity from the fastest repetition is an accepted measure of fatigue (Sanchez-Medina
and Gonzalez-Badillo, 2011), so it carries most of the score.  Four other signs that a
webcam can see add to it:

  speed   mean lifting speed compared with the person's own fastest early repetition
  range   the movement gets smaller
  pause   longer breaks between repetitions
  shake   the movement is less smooth
  face    share of recent pictures with a strained expression

The signs are combined like independent evidence (noisy-or).  A strained face alone can
never report fatigue, because effort is not the same as fatigue.  Sweat and clothes are
not used: light, colour of the shirt and a warm room change them more than fatigue does.
This is training guidance, not a medical measurement.
"""
from collections import deque

from exercise_rules import RULES, joint_angle

# sign -> (loss at which it starts to count, loss at which it counts fully, weight)
SIGNS = {"speed": (0.10, 0.40, 0.80), "range": (0.06, 0.25, 0.50), "pause": (0.5, 2.0, 0.30),
         "shake": (0.4, 1.5, 0.30), "face": (0.3, 0.8, 0.30)}
TIRING, EXHAUSTED = 35, 65          # score 0..100
BASELINE_REPS = 3                   # the first repetitions show how this person moves when fresh
LIFT_SECOND = ("squat", "box_squat", "hinge")     # the lifting phase is the way back up


def smooth(a):
    return [sum(a[max(0, i - 1):i + 2]) / len(a[max(0, i - 1):i + 2]) for i in range(len(a))]


def rep_metrics(frames, times, rule):
    """One repetition -> lifting speed (deg/s), range (deg), duration (s), shake."""
    pairs = [(t, a) for t, a in ((t, joint_angle(f, RULES[rule]["joint"])) for t, f in zip(times, frames))
             if a is not None]
    if len(pairs) < 5:
        return None
    t, a = [p[0] for p in pairs], smooth([p[1] for p in pairs])
    turn = a.index(min(a) if RULES[rule]["start"] == "high" else max(a))
    i, j = (turn, len(a) - 1) if rule in LIFT_SECOND else (0, turn)
    if j - i < 2 or t[j] <= t[i]:
        return None
    # middle 80 % of the lift: waiting at the top or bottom is not slow lifting
    lo, hi = min(a[i], a[j]), max(a[i], a[j])
    inside = [k for k in range(i, j + 1) if lo + 0.1 * (hi - lo) <= a[k] <= hi - 0.1 * (hi - lo)]
    if len(inside) >= 2 and t[inside[-1]] > t[inside[0]]:
        speed = abs(a[inside[-1]] - a[inside[0]]) / (t[inside[-1]] - t[inside[0]])
    else:
        speed = (hi - lo) / (t[j] - t[i])
    # shake: changes of direction and speed that a smooth lift does not need
    acc = [abs(a[k + 1] - 2 * a[k] + a[k - 1]) for k in range(1, len(a) - 1)]
    return {"speed": speed, "range": max(a) - min(a), "duration": t[-1] - t[0],
            "shake": sum(acc) / len(acc) / max(1.0, max(a) - min(a)) * 100, "start": t[0], "end": t[-1]}


def median(v):
    s = sorted(v)
    return s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2


class FatigueEstimator:
    """Feed one repetition at a time.  The baseline belongs to one person, exercise and weight."""

    def __init__(self, baseline=BASELINE_REPS):
        self.baseline = baseline
        self.reset()

    def reset(self, key=None):
        self.key = key
        self.fresh, self.recent = [], deque(maxlen=2)
        self.faces, self.last_end = deque(maxlen=40), None
        self.score, self.level, self.signs = 0, "learning", {}
        self.history = []

    def start_set(self, key):
        """Another set of the same exercise keeps the baseline, anything else starts again."""
        if key != self.key:
            self.reset(key)
        self.last_end = None                       # the rest between sets is not a pause
        self.recent.clear()

    def on_face(self, strained):
        self.faces.append(bool(strained))

    def on_rep(self, m):
        """m: result of rep_metrics -> state dictionary."""
        if not m:
            return self.state()
        m = dict(m)
        m["pause"] = max(0.0, m["start"] - self.last_end) if self.last_end is not None and "start" in m else None
        self.last_end = m.get("end")
        if len(self.fresh) < self.baseline:
            self.fresh.append(m)
            self.recent.append(m)
            self.level = "learning" if len(self.fresh) < self.baseline else "fresh"
            self.history.append(self.score)
            return self.state()
        self.recent.append(m)
        now = {k: [r[k] for r in self.recent if r.get(k) is not None] for k in ("speed", "range", "pause", "shake")}
        base = {k: [r[k] for r in self.fresh if r.get(k) is not None] for k in now}
        loss = {}
        if now["speed"] and base["speed"]:
            loss["speed"] = 1 - median(now["speed"]) / max(base["speed"])
        if now["range"] and base["range"]:
            loss["range"] = 1 - median(now["range"]) / median(base["range"])
        if now["pause"] and base["pause"]:
            loss["pause"] = median(now["pause"]) - median(base["pause"])           # seconds longer
        if now["shake"] and base["shake"]:
            loss["shake"] = median(now["shake"]) / max(0.2, median(base["shake"])) - 1
        if len(self.faces) >= 12:
            loss["face"] = sum(self.faces) / len(self.faces)
        fresh = 1.0
        self.signs = {}
        for k, v in loss.items():
            a, b, w = SIGNS[k]
            s = min(1.0, max(0.0, (v - a) / (b - a)))
            self.signs[k] = {"loss": round(v, 3), "strength": round(s, 2)}
            fresh *= 1 - w * s
        self.score = round(100 * (1 - fresh))
        self.level = "exhausted" if self.score >= EXHAUSTED else "tiring" if self.score >= TIRING else "fresh"
        self.history.append(self.score)
        return self.state()

    def reason(self):
        """The strongest sign, so that the screen can explain itself."""
        s = {k: v["strength"] * SIGNS[k][2] for k, v in self.signs.items() if v["strength"] > 0}
        return max(s, key=s.get) if s else None

    def state(self):
        return {"score": self.score, "level": self.level, "reason": self.reason(), "baseline": self.baseline,
                "speed_loss": max(0, round(100 * self.signs["speed"]["loss"])) if "speed" in self.signs else None}
