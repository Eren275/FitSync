"""Webcam gaze estimation, heatmap and calibration.

Features come from the MediaPipe face mesh with iris points: where each iris
sits inside its eye plus a head-direction estimate.  A small ridge
regression, fitted on nine dots, maps them to a screen position (0..1).
Without calibration a generic mapping is used, which is only good enough for
"left / centre / right".

    python gaze.py            # nine-dot calibration (full screen, ~25 s)
"""
import json
import math

import numpy as np

from config import CAMERA_INDEX, DATA_DIR

CALIBRATION = DATA_DIR / "gaze_calibration.json"
GRID_W, GRID_H = 32, 20


def features(face):
    """face: 478 x [x, y] in pixels -> feature vector, or None when eyes are closed."""
    if face is None or len(face) < 478:
        return None
    f = np.asarray(face, float)

    def eye(outer, inner, top, bottom, iris):
        axis = f[inner] - f[outer]
        width = np.hypot(*axis)
        opening = np.hypot(*(f[bottom] - f[top]))
        if width < 4 or opening / width < 0.10:
            return None
        u = axis / width
        v = np.array([-u[1], u[0]])
        d = f[iris] - (f[outer] + f[inner]) / 2
        return d @ u / width, d @ v / width, opening / width

    a, b = eye(33, 133, 159, 145, 468), eye(362, 263, 386, 374, 473)
    if a is None or b is None:
        return None
    left, right = f[234], f[454]
    width = np.hypot(*(right - left)) or 1.0
    mid = (f[33] + f[263]) / 2
    yaw = ((f[1] - left)[0] - (right - f[1])[0]) / width
    pitch = (f[1][1] - mid[1]) / width
    return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2, yaw, pitch]


class GazeEstimator:
    def __init__(self, path=CALIBRATION):
        self.model = None
        self.smooth = None
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            self.model = np.array(d["mean"]), np.array(d["std"]), np.array(d["weights"])
        except (OSError, ValueError, KeyError):
            pass

    @property
    def calibrated(self):
        return self.model is not None

    @staticmethod
    def fit(x, y, lam=1.0):
        x, y = np.asarray(x, float), np.asarray(y, float)
        mean, std = x.mean(0), x.std(0) + 1e-6
        z = np.column_stack([(x - mean) / std, np.ones(len(x))])
        reg = lam * np.eye(z.shape[1])
        reg[-1, -1] = 0
        return mean, std, np.linalg.solve(z.T @ z + reg, z.T @ y)

    def predict(self, feat):
        if self.model:
            mean, std, w = self.model
            x, y = np.append((np.asarray(feat) - mean) / std, 1) @ w
        else:
            # mirrored image: looking right moves the iris and the nose to the right
            x = 0.5 + 2.2 * feat[0] + 1.0 * feat[3]
            y = 0.5 + 3.0 * feat[1] + 1.2 * (feat[4] - 0.28)
        return float(x), float(y)

    def update(self, face):
        feat = features(face)
        if feat is None:
            return None
        p = np.array(self.predict(feat))
        self.smooth = p if self.smooth is None else 0.65 * self.smooth + 0.35 * p
        return round(float(self.smooth[0]), 3), round(float(self.smooth[1]), 3)


class Heatmap:
    """Looking time per screen on a 32 x 20 grid, in seconds."""

    def __init__(self):
        self.grids = {}

    def add(self, screen, x, y, dt):
        if 0 <= x <= 1 and 0 <= y <= 1:
            g = self.grids.setdefault(screen, np.zeros((GRID_H, GRID_W)))
            g[min(GRID_H - 1, int(y * GRID_H)), min(GRID_W - 1, int(x * GRID_W))] += dt

    def seconds(self, screen, rect):
        """Looking time inside rect = (x0, y0, x1, y1), normalised."""
        g = self.grids.get(screen)
        if g is None:
            return 0.0
        x0, y0, x1, y1 = rect
        return float(g[int(y0 * GRID_H):math.ceil(y1 * GRID_H), int(x0 * GRID_W):math.ceil(x1 * GRID_W)].sum())

    def to_json(self):
        return {k: np.round(g, 2).tolist() for k, g in self.grids.items()}


def blur(grid, sigma=1.1):
    r = range(-3, 4)
    k = np.array([math.exp(-i * i / (2 * sigma * sigma)) for i in r])
    k /= k.sum()
    g = np.pad(np.asarray(grid, float), 3)
    g = np.apply_along_axis(lambda m: np.convolve(m, k, "same"), 0, g)
    g = np.apply_along_axis(lambda m: np.convolve(m, k, "same"), 1, g)
    return g[3:-3, 3:-3]


def colour(grid):
    """Grid -> RGBA uint8 image (blue -> green -> yellow -> red, transparent when cold)."""
    g = blur(grid)
    g = g / g.max() if g.max() > 0 else g
    stops = np.array([0, .33, .66, 1])
    rgb = np.array([[40, 90, 255], [40, 220, 120], [255, 220, 40], [255, 50, 30]])
    out = np.zeros((*g.shape, 4), np.uint8)
    for c in range(3):
        out[..., c] = np.interp(g, stops, rgb[:, c])
    out[..., 3] = np.clip(g * 1.6, 0, 1) * 190
    return out


def calibrate():
    import cv2
    import mediapipe as mp
    import pygame
    from face_service import open_camera

    pygame.init()
    win = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    w, h = win.get_size()
    font = pygame.font.SysFont("segoeui", 30)
    cap = open_camera(CAMERA_INDEX)
    dots = [(x, y) for y in (0.1, 0.5, 0.9) for x in (0.08, 0.5, 0.92)]
    X, Y, groups = [], [], []
    stop = False
    with mp.solutions.face_mesh.FaceMesh(refine_landmarks=True, max_num_faces=1) as mesh:
        t0 = pygame.time.get_ticks()
        while not stop:
            t = (pygame.time.get_ticks() - t0) / 1000 - 3       # 3 s introduction
            i = int(t // 2.4)
            if t >= 0 and i >= len(dots):
                break
            stop = any(e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE for e in pygame.event.get())
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            win.fill((11, 18, 32))
            if t < 0:
                win.blit(font.render("Look at each dot until it moves. Esc cancels.", True, (240, 243, 247)), (80, h // 2))
            else:
                x, y = dots[i]
                part = t % 2.4
                pygame.draw.circle(win, (45, 212, 191), (int(x * w), int(y * h)), int(26 - 8 * part))
                pygame.draw.circle(win, (255, 255, 255), (int(x * w), int(y * h)), 5)
                if part > 0.9:                                  # eyes need time to arrive
                    res = mesh.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).multi_face_landmarks
                    if res:
                        fh, fw = frame.shape[:2]
                        feat = features([(p.x * fw, p.y * fh) for p in res[0].landmark])
                        if feat:
                            X.append(feat)
                            Y.append((x, y))
                            groups.append(i)
            pygame.display.flip()
    cap.release()
    pygame.quit()
    if stop or len(set(groups)) < 9:
        raise SystemExit("Calibration not saved: cancelled, or your eyes were not visible for every dot. Move closer.")
    # honest error: predict each dot with a model that never saw it
    X, Y, groups, err = np.array(X), np.array(Y), np.array(groups), []
    for g in range(9):
        test = groups == g
        m, s, wt = GazeEstimator.fit(X[~test], Y[~test])
        p = np.column_stack([(X[test] - m) / s, np.ones(test.sum())]) @ wt
        err.append(np.abs(np.median(p, 0) - Y[test][0]))
    mean, std, wt = GazeEstimator.fit(X, Y)
    ex, ey = np.mean(err, 0)
    CALIBRATION.write_text(json.dumps({"mean": mean.tolist(), "std": std.tolist(), "weights": wt.tolist(),
                                       "error": [round(float(ex), 3), round(float(ey), 3)]}), encoding="utf-8")
    print(f"Saved. Average error: {ex:.0%} of the screen width, {ey:.0%} of the height.")
    if ex > 0.2:
        print("That is high. Sit closer, add light on your face and calibrate again.")


if __name__ == "__main__":
    calibrate()
