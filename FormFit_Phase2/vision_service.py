"""Vision service: MediaPipe Holistic skeleton tracking + DollarPy classification.

Runs the Lab 5 pipeline (cv2.VideoCapture -> flip -> RGB -> holistic.process)
and talks to the hub over a socket:
  sends   pose  (15 Hz)  landmarks, body/hand visibility, gesture, crossed arms
          rep             one completed repetition + DollarPy label/score + rule cue
          frame (8 Hz)    small JPEG preview for the GUI (20 Hz when the Unity AR view is open)
          objects         tracked equipment from YOLO, e.g. DB-01
                          (with its weight when it could be read or recognised)
          face_id         identified user        emotion   facial expression
          gaze            screen position the user looks at
  receives set_mode       'nav' (gestures on) or 'workout' (reps on, gestures limited)

Usage:  python vision_service.py                 # laptop webcam
        python vision_service.py --video clip.mp4
        python vision_service.py --show          # also open the Lab 5 OpenCV window
"""
import argparse
import base64
import math
import threading
import time

import cv2
import mediapipe as mp
import numpy as np

from config import CAMERA_INDEX, POSE_SEND_HZ, FRAME_SEND_HZ, FRAME_WIDTH, HUB_HOST, HUB_PORT, \
    CAPTURE_W, CAPTURE_H, OBJECT_HZ, FACE_HZ, MARKER_SIZE_M, CAMERA_HFOV, \
    WEIGHT_HZ, WEIGHT_UNIT
from protocol import connect
from exercise_rules import RepCounter, body_visible
from gestures import classify_hand, pinch_point, point_tip, crossed_arms, hand_raised
from dollar_classifier import MovementClassifier, LABEL_TO_RULE, LABEL_CUE
from fatigue import rep_metrics
from gaze import GazeEstimator
import one_dollar

mp_holistic = mp.solutions.holistic
mp_drawing = mp.solutions.drawing_utils
mp_drawing_styles = mp.solutions.drawing_styles

RULE_OF = {"goblet_squat": "squat", "bodyweight_squat": "squat", "box_squat": "box_squat",
           "db_shoulder_press": "press", "db_romanian_deadlift": "hinge", "db_bicep_curl": "curl"}


def to_list(results):
    """MediaPipe result -> 33 x [x, y, visibility, wx, wy, wz]."""
    if not results.pose_landmarks:
        return None
    world = getattr(results, "pose_world_landmarks", None)
    out = []
    for i, p in enumerate(results.pose_landmarks.landmark):
        row = [p.x, p.y, p.visibility]
        if world is not None:
            w = world.landmark[i]
            row += [w.x, w.y, w.z]
        out.append(row)
    return out


def hand_list(h):
    return [[p.x, p.y] for p in h.landmark] if h else None


class Worker(threading.Thread):
    """Runs a slow model on the newest frame so the skeleton stays smooth."""

    def __init__(self, name, hz, build, step):
        super().__init__(daemon=True, name=name)
        self.period, self.build, self.step = 1.0 / hz, build, step
        self.job, self.ready = None, threading.Event()

    def submit(self, *job):
        self.job = job
        self.ready.set()

    def run(self):
        try:
            model = self.build()
        except Exception as exc:                  # a missing model must not stop the workout
            print(f"[vision] {self.name} is off: {exc}", flush=True)
            return
        print(f"[vision] {self.name} ready", flush=True)
        while True:
            self.ready.wait()
            self.ready.clear()
            t = time.time()
            try:
                self.step(model, *self.job)
            except Exception as exc:
                print(f"[vision] {self.name} error: {exc}", flush=True)
            time.sleep(max(0.0, self.period - (time.time() - t)))


class MarkerFinder:
    """ArUco marker (DICT_4X4_50) -> 3D pose for the Unity AR view.

    Works on the picture before it is mirrored.  The pose is sent in Unity axes
    (x right, y up, z forward): position in metres, marker up and normal vectors.
    """

    def __init__(self):
        a = cv2.aruco
        self.detector = a.ArucoDetector(a.getPredefinedDictionary(a.DICT_4X4_50), a.DetectorParameters())
        h = MARKER_SIZE_M / 2
        self.obj = np.array([[-h, h, 0], [h, h, 0], [h, -h, 0], [-h, -h, 0]], np.float32)

    def find(self, frame):
        corners, ids, _ = self.detector.detectMarkers(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
        if ids is None:
            return []
        fh, fw = frame.shape[:2]
        f = fw / 2 / math.tan(math.radians(CAMERA_HFOV / 2))
        cam = np.array([[f, 0, fw / 2], [0, f, fh / 2], [0, 0, 1]])
        out = []
        for c, i in zip(corners, ids.flatten()):
            ok, rvec, tvec = cv2.solvePnP(self.obj, c[0], cam, None, flags=cv2.SOLVEPNP_IPPE_SQUARE)
            if ok:
                r, t = cv2.Rodrigues(rvec)[0], tvec.flatten()
                out.append({"id": int(i), "pos": self.unity(t), "up": self.unity(r[:, 1]),
                            "normal": self.unity(r[:, 2])})
        return out

    @staticmethod
    def unity(v):
        return [round(float(v[0]), 4), round(float(-v[1]), 4), round(float(v[2]), 4)]


class VisionService:
    def __init__(self, source, show=False, host=HUB_HOST, port=HUB_PORT, prop=None, record=None):
        self.source = source
        self.show = show
        self.conn = connect("vision", host, port)
        self.mode = "nav"
        self.exercise = None
        self.counter = None
        self.mode_lock = threading.Lock()
        self.classifier = MovementClassifier()
        print("[vision] DollarPy templates:", self.classifier.labels or "none (run record_templates.py)")
        self.record = record                   # experiment video, only with written consent
        self.ar_view = False
        self.gaze = GazeEstimator()
        print("[vision] gaze:", "calibrated" if self.gaze.calibrated else "not calibrated (run gaze.py)")
        self.markers = MarkerFinder()
        self.tracker = None
        self.stroke_body = one_dollar.load("skeleton")
        self.stroke_object = one_dollar.load("object")
        self.landmarks = None
        self.rep_start = time.time()
        self.circle_block = 0.0
        self.yolo = Worker("YOLO equipment detection", OBJECT_HZ, lambda: self.build_yolo(prop), self.step_yolo)
        self.face = Worker("face ID and expression", FACE_HZ, self.build_face, self.step_face)
        self.weights = {}                      # track ID -> weight
        self.scale = Worker("dumbbell weight", WEIGHT_HZ, self.build_weight, self.step_weight)
        self.scale.start()
        self.yolo.start()
        self.face.start()
        threading.Thread(target=self.listen, daemon=True).start()

    # ------------------------------------------------------ background models
    def build_yolo(self, prop):
        from object_tracker import ObjectTracker, YoloDetector
        model = YoloDetector(prop=prop)
        self.tracker = ObjectTracker()
        return model

    def step_yolo(self, model, frame, stamp):
        items = self.tracker.update(model.detect(frame), stamp)
        for o in items:
            o["weight"] = self.weights.get(o["id"])
        if self.mode == "nav":
            self.scale.submit(frame, items, self.landmarks)
        self.conn.send({"type": "objects", "items": items})
        if self.mode == "nav" and stamp > self.circle_block:      # draw a circle with the weight = confirm
            path = self.tracker.stroke(stamp - 2.5, stamp)
            label, score = self.stroke_object.recognize(path) if len(path) >= 7 else (None, 0)
            if label == "circle" and score >= 0.8 and one_dollar.is_loop(path):
                self.circle_block = stamp + 3.0
                self.conn.send({"type": "object_gesture", "gesture": "circle", "score": score})

    def build_weight(self):
        from weight_estimator import WeightEstimator
        return WeightEstimator(WEIGHT_UNIT)

    def step_weight(self, model, frame, items, lm):
        for o in items:
            if o["label"] == "dumbbell" and not o["hidden"]:
                w = model.update(o["id"], frame, o["box"], lm, mirrored=True)     # the preview is mirrored
                if w:
                    self.weights[o["id"]] = w
        alive = {o["id"] for o in items}
        model.forget(alive)
        self.weights = {k: v for k, v in self.weights.items() if k in alive}

    def build_face(self):
        from face_service import FaceService
        return FaceService()

    def step_face(self, model, frame, lm):
        face = model.aligned(frame, lm)
        if face is None:
            return
        uid, score = model.identify(face)
        if uid:
            self.conn.send({"type": "face_id", "user_id": uid, "confidence": score})
        label, prob = model.emotion(face)
        self.conn.send({"type": "emotion", "label": label, "confidence": prob})

    def listen(self):
        for msg in self.conn.messages():
            if msg.get("type") == "ar_view":
                self.ar_view = bool(msg.get("on"))
            if msg.get("type") == "set_mode":
                self.rep_start = time.time()
                with self.mode_lock:
                    self.mode = msg.get("mode", "nav")
                    self.exercise = msg.get("exercise")
                    rule = RULE_OF.get(self.exercise)
                    if msg.get("reset") or self.counter is None or (rule and self.counter.rule_name != rule):
                        self.counter = RepCounter(rule) if rule else None
                print(f"[vision] mode={self.mode} exercise={self.exercise}")

    def handle_rep(self, rep):
        rule = self.counter.rule_name
        label, score = self.classifier.classify(rep["frames"], allowed_rule=rule)
        matches = label is None or LABEL_TO_RULE.get(label) in (rule, "squat" if rule == "box_squat" else None)
        # $1 on the skeleton stroke and on the path of the tracked weight
        body, body_score = self.stroke_body.recognize(one_dollar.rep_to_stroke(rep["frames"]))
        now = time.time()
        path = self.tracker.stroke(self.rep_start, now) if self.tracker else []
        self.rep_start = now
        moved, moved_score = self.stroke_object.recognize(path)
        object_ok = None if moved is None else moved == one_dollar.EXPECTED_OBJECT.get(rule)
        cue = rep["cue"] or ("swing" if moved == "swing" and moved_score >= 0.8 else None) or (LABEL_CUE.get(label) if matches and score >= 0.6 else None)
        self.conn.send({"type": "rep", "label": label, "score": score, "matches": matches,
                        "cue": cue, "min_angle": rep["extreme_angle"], "frames": len(rep["frames"]),
                        "one_dollar": body, "one_dollar_score": body_score,
                        "metrics": rep_metrics(rep["frames"], rep["times"], rule),
                        "object": moved, "object_score": moved_score, "object_ok": object_ok})

    def run(self):
        cap = cv2.VideoCapture(self.source)
        if not isinstance(self.source, str):
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAPTURE_W)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAPTURE_H)
        if not cap.isOpened():
            print("[vision] CAMERA NOT AVAILABLE: close Teams/Zoom/Camera and check Windows camera privacy.", flush=True)
        writer, last_video = None, 0.0
        last_pose = last_frame = 0.0
        frames, t_fps, fps = 0, time.time(), 0.0
        with mp_holistic.Holistic(min_detection_confidence=0.5, min_tracking_confidence=0.5,
                                  model_complexity=1, refine_face_landmarks=True) as holistic:
            while cap.isOpened() and self.conn.alive:
                ok, frame = cap.read()
                if not ok:
                    if isinstance(self.source, str):          # loop a video file
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    break
                due = time.time() - last_frame >= 1.0 / (20 if self.ar_view else FRAME_SEND_HZ)
                markers = self.markers.find(frame) if due and self.ar_view else []
                frame = cv2.flip(frame, 1)                    # mirror, as in Lab 5
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                rgb.flags.writeable = False
                results = holistic.process(rgb)
                now = time.time()
                frames += 1
                if now - t_fps >= 1.0:
                    fps, frames, t_fps = frames / (now - t_fps), 0, now

                lm = to_list(results)
                self.landmarks = lm
                self.yolo.submit(frame, now)
                self.face.submit(frame, lm)
                look = None
                if results.face_landmarks:
                    fh, fw = frame.shape[:2]
                    look = self.gaze.update([(p.x * fw, p.y * fh) for p in results.face_landmarks.landmark])
                hands = [h for h in (hand_list(results.right_hand_landmarks),
                                     hand_list(results.left_hand_landmarks)) if h]
                gesture, finger, pinch = None, None, None
                for h in hands:
                    if hand_raised(lm, h[0]):
                        pinch = pinch or pinch_point(h)
                        finger = finger or point_tip(h)
                for h in hands:
                    if pinch or finger:                       # one meaning at a time
                        break
                    g = classify_hand(h)
                    if g and hand_raised(lm, h[0]):
                        gesture = g
                        break
                with self.mode_lock:
                    mode, counter = self.mode, self.counter
                if mode != "nav":                             # hands hold the weight during a set
                    finger = pinch = None
                crossed = crossed_arms(lm) if mode == "nav" else False
                if mode == "workout" and counter and lm and body_visible(lm):
                    rep = counter.update(lm, now)
                    if rep:
                        self.handle_rep(rep)

                if now - last_pose >= 1.0 / POSE_SEND_HZ:
                    last_pose = now
                    self.conn.send({
                        "type": "pose", "body_visible": body_visible(lm), "hand_visible": bool(hands),
                        "gesture": gesture, "crossed": crossed,
                        "fps": round(fps, 1), "point": finger, "pinch": pinch,
                        "landmarks": [[round(v, 3) for v in p[:3]] for p in lm] if lm else None})
                    if look:
                        self.conn.send({"type": "gaze", "x": look[0], "y": look[1]})
                if self.record and now - last_video >= 1 / 15:
                    if writer is None:
                        writer = cv2.VideoWriter(self.record, cv2.VideoWriter_fourcc(*"mp4v"), 15, (640, 360))
                        last_video = now - 1 / 15
                    # repeat frames when the loop is slow, so the video keeps real time
                    for _ in range(min(30, int((now - last_video) * 15 + 1e-6))):
                        writer.write(cv2.resize(frame, (640, 360)))
                        last_video += 1 / 15
                if due:
                    last_frame = now
                    h, w = frame.shape[:2]
                    width = 800 if self.ar_view else FRAME_WIDTH
                    small = cv2.resize(frame, (width, int(h * width / w)))
                    ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 60])
                    if ok:
                        self.conn.send({"type": "frame", "jpg": base64.b64encode(jpg).decode("ascii"),
                                        "w": width, "h": small.shape[0], "hfov": CAMERA_HFOV, "markers": markers})

                if self.show:
                    annotated = frame.copy()
                    mp_drawing.draw_landmarks(annotated, results.right_hand_landmarks,
                                              mp_holistic.HAND_CONNECTIONS)
                    mp_drawing.draw_landmarks(annotated, results.left_hand_landmarks,
                                              mp_holistic.HAND_CONNECTIONS)
                    mp_drawing.draw_landmarks(
                        annotated, results.pose_landmarks, mp_holistic.POSE_CONNECTIONS,
                        landmark_drawing_spec=mp_drawing_styles.get_default_pose_landmarks_style())
                    cv2.putText(annotated, f"{mode} {gesture or ''} {fps:.0f} fps", (10, 30),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 200), 2)
                    cv2.imshow("FITSYNC vision (q to quit)", annotated)
                    if cv2.waitKey(1) == ord("q"):
                        break
        if writer:
            writer.release()
        cap.release()
        cv2.destroyAllWindows()
        self.conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=CAMERA_INDEX)
    ap.add_argument("--video", help="video file instead of the webcam")
    ap.add_argument("--show", action="store_true", help="show the OpenCV debug window")
    ap.add_argument("--prop", choices=["bottle"], help="count this object as a dumbbell (if you have no weight)")
    ap.add_argument("--record", help="save the camera picture to this mp4 (experiment, needs consent)")
    ap.add_argument("--host", default=HUB_HOST)
    ap.add_argument("--port", type=int, default=HUB_PORT)
    a = ap.parse_args()
    VisionService(a.video or a.camera, a.show, a.host, a.port, a.prop, a.record).run()


if __name__ == "__main__":
    main()
