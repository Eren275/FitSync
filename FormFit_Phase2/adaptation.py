"""Adaptive interface rules driven by facial expression and gaze.

Pure logic without sockets or drawing, so the tests can run it directly.

Expression  -> mode
  happy                          energetic   +2 reps in the next set, upbeat wording
  angry / disgust / fearful / sad  calm       -2 reps in the next set, +20 s rest,
                                              fewer details, larger text, calm colour
  neutral / surprised            normal
A mode needs EMOTION_HOLD seconds of the same expression.  Effort can look like
anger, so the plan (reps, rest) never changes in the middle of a set.

Gaze -> focus and placement
  * looking at an exercise card for GAZE_DWELL seconds focuses it
  * the correction banner moves to the half of the picture the user looks at most
  * a cue that was not looked at within 2 s is enlarged and spoken again
"""
from config import EMOTION_HOLD, GAZE_DWELL
from gaze import Heatmap

MODE_OF = {"happy": "energetic", "angry": "calm", "disgust": "calm", "fearful": "calm", "sad": "calm"}
MIN_PROB = 0.45

# areas of interest on the 1440 x 900 design, as fractions (x0, y0, x1, y1)
CARDS = [((60 + i * 450) / 1440, 240 / 900, (480 + i * 450) / 1440, 740 / 900) for i in range(3)]
CAMERA_TOP = (60 / 1440, 110 / 900, 920 / 1440, 430 / 900)
CAMERA_BOTTOM = (60 / 1440, 430 / 900, 920 / 1440, 750 / 900)
CUE_PANEL = (940 / 1440, 430 / 900, 1400 / 1440, 590 / 900)


def inside(rect, x, y, pad=0.02):
    return rect[0] - pad <= x <= rect[2] + pad and rect[1] - pad <= y <= rect[3] + pad


class EmotionAdapter:
    def __init__(self):
        self.mode, self.label, self.prob = "normal", None, 0.0
        self.candidate, self.since = "normal", 0.0

    def update(self, label, prob, now):
        """-> True when the mode changed."""
        self.label, self.prob = label, prob
        mode = MODE_OF.get(label, "normal") if prob >= MIN_PROB else "normal"
        if mode != self.candidate:
            self.candidate, self.since = mode, now
        if mode != self.mode and now - self.since >= EMOTION_HOLD:
            self.mode = mode
            return True
        return False


class GazeAdapter:
    def __init__(self):
        self.heat = Heatmap()
        self.point, self.seen = None, 0.0
        self.card, self.card_since = None, 0.0
        self.cue_since, self.cue_looked = None, False

    def update(self, screen, x, y, now, cards=0):
        """-> index of the card that should get the focus, or None."""
        self.heat.add(screen, x, y, min(now - self.seen, 0.5) if self.seen else 0.0)
        self.point, self.seen = (x, y), now
        if screen == "S08" and (inside(CUE_PANEL, x, y) or inside(self.banner_rect(), x, y)):
            self.cue_looked = True
        card = None
        if screen == "S04":
            card = next((i for i in range(min(cards, 3)) if inside(CARDS[i], x, y, 0.0)), None)
        if card != self.card:
            self.card, self.card_since = card, now
            return None
        if card is not None and now - self.card_since >= GAZE_DWELL:
            return card
        return None

    def current(self, now):
        return self.point if self.point and now - self.seen < 1.0 else None

    def banner(self):
        """Where the correction banner goes: the half the user looks at more."""
        top = sum(self.heat.seconds(s, CAMERA_TOP) for s in ("S07", "S08"))
        bottom = sum(self.heat.seconds(s, CAMERA_BOTTOM) for s in ("S07", "S08"))
        return "top" if top > bottom + 1.0 else "bottom"

    def banner_rect(self):
        y = (0.18, 0.28) if self.banner() == "top" else (0.72, 0.82)
        return 90 / 1440, y[0], 890 / 1440, y[1]

    def cue_started(self, now):
        self.cue_since, self.cue_looked = now, False

    def cue_missed(self, now):
        """Only claims a miss when gaze data is really arriving."""
        return bool(self.cue_since and not self.cue_looked and now - self.cue_since > 2.0
                    and self.seen > self.cue_since)
