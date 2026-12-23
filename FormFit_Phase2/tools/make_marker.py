"""Writes docs/AR_MARKER.pdf: print it on A4 at 100 % ("actual size").

The black square must be 10 cm wide; measure it, because the 3D size depends on it.
"""
import sys
from pathlib import Path

import cv2
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import MARKER_SIZE_M, ROOT  # noqa: E402

DPI = 300
mm = DPI / 25.4
page = Image.new("RGB", (round(210 * mm), round(297 * mm)), "white")
size = round(MARKER_SIZE_M * 1000 * mm)
marker = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), 0, size)
page.paste(Image.fromarray(marker).convert("RGB"), ((page.width - size) // 2, round(60 * mm)))
d, font = ImageDraw.Draw(page), ImageFont.load_default(60)
for i, line in enumerate(("FITSYNC AR marker", "Print at 100 %. The black square must be 10 cm wide.",
                          "Keep the white border. Glue it on cardboard so it stays flat.",
                          "Hold it upright towards the camera, 0.5 to 2 m away.")):
    d.text((page.width / 2, (185 + 10 * i) * mm), line, "black", font=font, anchor="mm")
out = ROOT / "docs" / "AR_MARKER.pdf"
page.save(out, resolution=DPI)
print("written:", out)
