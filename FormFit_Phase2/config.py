"""Shared settings for every FITSYNC process (hub, vision, Bluetooth, GUI)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
TEMPLATE_DIR = ROOT / "templates"
SHOT_DIR = ROOT / "screenshots"

# Socket hub (Lab 3/4: one TCP server, several clients, one thread per client)
HUB_HOST = "127.0.0.1"
HUB_PORT = 65434          # same port number used in the Lab 3/4 notebooks

# Interaction timing (taken from the Phase I gesture vocabulary)
REPS_PER_SET = 2          # short sets for demonstrations; None = 8, 10 or 12 by level
NEXT_SECONDS = 0.6        # two fingers: next exercise / number of sets
HOLD_SECONDS = 2.0        # palm / thumbs-up / crossed arms must be held 2 s
COUNTDOWN_SECONDS = 3     # position check and recovery countdown
TRACKING_LOST_AFTER = 0.8 # seconds without a valid body view before S09
REACQUIRE_STABLE = 1.0    # seconds of stable view before recovery countdown

# Vision
CAMERA_INDEX = 0          # Windows laptop camera = 0 (Lab 5 note)
POSE_SEND_HZ = 15
FRAME_SEND_HZ = 8
FRAME_WIDTH = 480         # preview frames streamed to the GUI

# Bluetooth
BT_SCAN_SECONDS = 6
BT_MISSES_BEFORE_LEAVE = 2

# GUI (Figma frames are 1440 x 900)
DESIGN_W, DESIGN_H = 1440, 900
WINDOW_W, WINDOW_H = 1280, 800

# ------------------------------------------------------------------ Phase IV
MODEL_DIR = ROOT / "models"
ONE_DOLLAR_DIR = TEMPLATE_DIR / "one_dollar"
CAPTURE_W, CAPTURE_H = 1280, 720   # faces are small at 2-3 m, so capture in HD
OBJECT_HZ = 5                      # YOLO runs on a background thread
FACE_HZ = 4                        # face ID + expression
OBJECT_CONFIDENCE = 0.30
WEIGHT_HZ = 2                      # reading the weight of a dumbbell (not during a set)
WEIGHT_UNIT = "kg"                 # meaning of a number without unit: "kg" or "lb"
FACE_MATCH = 0.40                  # SFace cosine similarity (OpenCV suggests 0.363)
EMOTION_HOLD = 2.5                 # seconds an expression must last before the UI adapts
POINT_DWELL = 1.3                  # seconds the finger pointer must stay on a button
GAZE_DWELL = 1.2                   # seconds of looking at a card before it gets focus
MARKER_SIZE_M = 0.10               # printed ArUco marker: black square is 10 cm wide
CAMERA_HFOV = 70.0                 # approximate horizontal field of view of the webcam
