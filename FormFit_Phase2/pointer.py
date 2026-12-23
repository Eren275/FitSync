"""Pointing with the index finger and turning the 3D coach with a pinch.  Pure logic, no drawing.

Point   one finger moves a pointer on the screen.  Staying on a card or button for
        POINT_DWELL seconds chooses it.  The reach is measured in shoulder widths, so a small
        movement of the arm is enough at every distance from the camera.
Pinch   thumb and index finger together, the other fingers open (like "OK").  Moving the hand
        sideways turns the coach, on the preview screen and in the Unity AR window.

Both work only while choosing, never during a set, because the hands then hold a weight.
"""
from config import DESIGN_H, DESIGN_W, POINT_DWELL

L_SH, R_SH = 11, 12
TURN = 300.0                       # degrees for a movement across the whole picture
SCREENS = ("S01", "S03", "S04", "S05", "S10")
TURN_SCREENS = ("S04", "S05", "S06", "S11")
START_BUTTON = (1160, 660, 220, 66)


def targets(screen, cards=0, picking=0):
    """Rectangles on the 1440 x 900 design -> what choosing them means."""
    if screen == "S01":
        return [((80, 350 + i * 118, 560, 100), ("pick", i)) for i in range(min(picking, 3))]
    if screen == "S03":
        return [((800, 430, 580, 100), ("command", "thumbs_up")), ((800, 550, 580, 100), ("command", "palm"))]
    if screen == "S04":
        return [((60 + i * 450, 240, 420, 500), ("card", i)) for i in range(min(cards, 3))]
    if screen == "S05":
        return [((760 + i * 96, 592, 84, 60), ("sets", i + 1)) for i in range(3)] + [(START_BUTTON, ("command", "thumbs_up"))]
    if screen == "S10":
        return [((420, 390, 600, 80), ("command", "thumbs_up")), ((420, 490, 600, 80), ("command", "crossed"))]
    return []


def to_screen(tip, lm):
    """Finger tip in the picture -> position on the screen (0..1)."""
    if lm and min(lm[L_SH][2], lm[R_SH][2]) >= 0.5:
        width = abs(lm[L_SH][0] - lm[R_SH][0])
        if width > 0.04:
            cx, cy = (lm[L_SH][0] + lm[R_SH][0]) / 2, (lm[L_SH][1] + lm[R_SH][1]) / 2
            x = 0.5 + (tip[0] - cx) / (3.2 * width)
            y = 0.5 + (tip[1] - cy) / (2.6 * width)        # the picture is wide: heights count more
            return min(1.0, max(0.0, x)), min(1.0, max(0.0, y))
    return min(1.0, max(0.0, (tip[0] - 0.2) / 0.6)), min(1.0, max(0.0, (tip[1] - 0.15) / 0.6))


class Pointer:
    def __init__(self):
        self.pos, self.seen = None, 0.0
        self.target, self.since, self.used = None, 0.0, False
        self.grab, self.yaw = None, 0.0
        self.blocked = False

    def active(self, now):
        return self.pos is not None and now - self.seen < 0.5

    def update(self, tip, lm, areas, now):
        """-> the chosen action once, or None"""
        if tip is None:
            if not self.active(now):
                self.pos, self.target, self.used, self.blocked = None, None, False, False
            return None
        p = to_screen(tip, lm)
        k = 0.45 if self.active(now) else 1.0               # smooth, but start where the finger is
        self.pos = p if self.pos is None else (self.pos[0] + k * (p[0] - self.pos[0]), self.pos[1] + k * (p[1] - self.pos[1]))
        self.seen = now
        x, y = self.pos[0] * DESIGN_W, self.pos[1] * DESIGN_H
        hit = next((a for r, a in areas if r[0] <= x <= r[0] + r[2] and r[1] <= y <= r[1] + r[3]), None)
        if hit != self.target:
            # after a new screen the first area under the finger does not count, the next one does
            self.used, self.blocked = self.blocked and hit is not None, self.blocked and hit is None
            self.target, self.since = hit, now
            return None
        if hit and not self.used and now - self.since >= POINT_DWELL:
            self.used = True                                # the finger must leave before it can choose again
            return hit
        return None

    def screen_changed(self):
        """A finger that stays where it is must not press the button of the next screen."""
        self.blocked = True

    def progress(self, now):
        if not self.target or self.used or not self.active(now):
            return 0.0
        return min(1.0, (now - self.since) / POINT_DWELL)

    def turn(self, pinch):
        """Pinch position or None -> angle of the coach in degrees."""
        if pinch is None:
            self.grab = None
        elif self.grab is None:
            self.grab = (pinch[0], self.yaw)
        else:
            self.yaw = (self.grab[1] + (pinch[0] - self.grab[0]) * TURN + 180) % 360 - 180
        return self.yaw
