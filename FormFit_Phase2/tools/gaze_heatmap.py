"""Gaze heatmap pictures: recorded looking time drawn over the screen it belongs to.

FITSYNC saves one file per session in data/gaze/ when the summary screen is reached.

    python tools/gaze_heatmap.py                     # experiment sessions (P01_..., P02_...)
    python tools/gaze_heatmap.py data/gaze/P01_adaptive.json
Output: docs/results/heatmap_<screen>.png
"""
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pygame  # noqa: E402

from config import DATA_DIR, DESIGN_H, DESIGN_W, ROOT, SHOT_DIR  # noqa: E402
from gaze import colour  # noqa: E402


def main():
    files = [Path(a) for a in sys.argv[1:]] or sorted((DATA_DIR / "gaze").glob("P[0-9]*.json"))
    if not files:
        raise SystemExit("No experiment sessions yet. For another session, give its file from data/gaze/ as argument.")
    total = {}
    for f in files:
        for screen, grid in json.loads(f.read_text(encoding="utf-8")).items():
            total[screen] = total.get(screen, 0) + np.array(grid)
    pygame.init()
    out = ROOT / "docs" / "results"
    out.mkdir(parents=True, exist_ok=True)
    for screen, grid in sorted(total.items()):
        shots = sorted(SHOT_DIR.glob(f"{screen}_*.png"))
        if not shots or grid.sum() < 1:
            continue
        base = pygame.transform.smoothscale(pygame.image.load(str(shots[0])), (DESIGN_W, DESIGN_H))
        rgba = np.ascontiguousarray(colour(grid))
        heat = pygame.image.frombuffer(rgba.tobytes(), rgba.shape[1::-1], "RGBA")
        base.blit(pygame.transform.smoothscale(heat, (DESIGN_W, DESIGN_H)), (0, 0))
        path = out / f"heatmap_{screen}.png"
        pygame.image.save(base, str(path))
        print(f"{path.name}: {grid.sum():.0f} s of looking time from {len(files)} session(s)")


if __name__ == "__main__":
    main()
