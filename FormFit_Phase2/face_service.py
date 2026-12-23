"""Face identification (YuNet + SFace) and facial expression (OpenCV Zoo models).

Only number vectors are stored (data/faces.json, ignored by git), never photos.
The face that belongs to the tracked skeleton is used, so people in the
background are ignored.

    python face_service.py --enroll U001       # look at the camera for ~10 s
    python face_service.py --list
    python face_service.py --delete U001
    python face_service.py --test              # live window: who + which expression
"""
import argparse
import json
import math
import time
from collections import Counter, deque

import cv2
import numpy as np

from config import CAMERA_INDEX, CAPTURE_W, CAPTURE_H, DATA_DIR, FACE_MATCH, MODEL_DIR

FACES_FILE = DATA_DIR / "faces.json"
EMOTIONS = ["angry", "disgust", "fearful", "happy", "neutral", "sad", "surprised"]


def load_faces(path=FACES_FILE):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def delete_face(uid, path=FACES_FILE):
    faces = load_faces(path)
    if faces.pop(uid, None) is None:
        return False
    path.write_text(json.dumps(faces), encoding="utf-8")
    return True


def head_region(frame, lm):
    """Crop around the head of the tracked person; whole frame without a skeleton."""
    h, w = frame.shape[:2]
    if not lm:
        return frame
    nose, ls, rs = lm[0], lm[11], lm[12]
    half = max(0.9 * math.hypot((ls[0] - rs[0]) * w, (ls[1] - rs[1]) * h), 60)
    cx, cy = nose[0] * w, nose[1] * h
    x0, x1 = int(max(0, cx - half)), int(min(w, cx + half))
    y0, y1 = int(max(0, cy - half)), int(min(h, cy + half))
    return frame[y0:y1, x0:x1] if x1 - x0 > 40 and y1 - y0 > 40 else frame


class FaceService:
    def __init__(self, faces_path=FACES_FILE):
        self.detector = cv2.FaceDetectorYN.create(
            str(MODEL_DIR / "face_detection_yunet_2023mar.onnx"), "", (320, 320), 0.7)
        self.recognizer = cv2.FaceRecognizerSF.create(
            str(MODEL_DIR / "face_recognition_sface_2021dec.onnx"), "")
        self.expression = cv2.dnn.readNet(
            str(MODEL_DIR / "facial_expression_recognition_mobilefacenet_2022july.onnx"))
        self.faces_path = faces_path
        self.stamp = None
        self.votes = deque(maxlen=6)
        self.probs = None
        self.rest, self.rest_samples, self.last_face = None, [], 0.0
        self.reload()

    def reload(self):
        """Pick up enrolments and deletions while the app is running."""
        stamp = self.faces_path.stat().st_mtime if self.faces_path.exists() else 0
        if stamp != self.stamp:
            self.stamp = stamp
            self.known = {u: np.array(v, np.float32) for u, v in load_faces(self.faces_path).items()}

    def aligned(self, frame, lm=None):
        """112 x 112 aligned face of the tracked person, or None."""
        img = head_region(frame, lm)
        k = 400 / max(img.shape[:2])
        img = cv2.resize(img, None, fx=k, fy=k)
        self.detector.setInputSize((img.shape[1], img.shape[0]))
        _, faces = self.detector.detect(img)
        if faces is None:
            return None
        cx, cy = img.shape[1] / 2, img.shape[0] / 2
        if lm:
            face = min(faces, key=lambda f: math.hypot(f[0] + f[2] / 2 - cx, f[1] + f[3] / 2 - cy))
        else:
            face = max(faces, key=lambda f: f[2] * f[3])
        return self.recognizer.alignCrop(img, face)

    def embed(self, face):
        v = self.recognizer.feature(face).flatten()
        return v / (np.linalg.norm(v) + 1e-9)

    def match(self, v):
        """-> (user_id or None, similarity)"""
        best, score = None, 0.0
        for uid, vectors in self.known.items():
            s = float(np.sort(vectors @ v)[-3:].mean())
            if s > score:
                best, score = uid, s
        return (best if score >= FACE_MATCH else None), round(score, 3)

    def identify(self, face):
        """Vote over several frames so that one bad frame cannot log someone in."""
        self.reload()
        uid, score = self.match(self.embed(face))
        self.votes.append(uid)
        top, n = Counter(self.votes).most_common(1)[0]
        return (top if top and n >= 4 else None), score

    def emotion(self, face):
        """-> (label, probability), smoothed over about one second.

        Many people look "sad" or "angry" to the model while relaxed.  The first five
        seconds (welcome screen) are taken as this person's resting face, and only
        changes from it count as an expression.  A new person is measured again.
        """
        now = time.time()
        if now - self.last_face > 5:
            self.rest, self.rest_samples, self.probs = None, [], None
        self.last_face = now
        x = (cv2.cvtColor(face, cv2.COLOR_BGR2RGB).astype(np.float32) / 255 - 0.5) / 0.5
        self.expression.setInput(cv2.dnn.blobFromImage(x), "data")
        z = self.expression.forward("label").flatten()
        p = np.exp(z - z.max())
        p /= p.sum()
        if self.rest is None:
            self.rest_samples.append(p)
            if len(self.rest_samples) >= 20:
                self.rest = np.mean(self.rest_samples, axis=0)
            return "neutral", 0.5
        relaxed = np.eye(len(EMOTIONS))[EMOTIONS.index("neutral")]
        p = np.clip(p - 0.85 * self.rest + 0.85 * relaxed, 0, None)
        p /= p.sum()
        self.probs = p if self.probs is None else 0.7 * self.probs + 0.3 * p
        i = int(self.probs.argmax())
        return EMOTIONS[i], round(float(self.probs[i]), 3)

    def enroll(self, uid, vectors):
        faces = load_faces(self.faces_path)
        faces[uid] = [[round(float(x), 5) for x in v] for v in vectors]
        self.faces_path.write_text(json.dumps(faces), encoding="utf-8")


def open_camera(index=CAMERA_INDEX):
    cap = cv2.VideoCapture(index)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAPTURE_W)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAPTURE_H)
    return cap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--enroll", metavar="USER_ID")
    ap.add_argument("--delete", metavar="USER_ID")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--camera", type=int, default=CAMERA_INDEX)
    a = ap.parse_args()
    users = json.loads((DATA_DIR / "users.json").read_text(encoding="utf-8"))["users"]
    if a.list:
        faces = load_faces()
        for uid, u in users.items():
            print(f"{uid}  {u['name']:24s} {'face registered' if uid in faces else 'no face'}")
        return
    if a.delete:
        print("deleted" if delete_face(a.delete) else "no face stored for that user")
        return
    if not (a.enroll or a.test):
        ap.error("use --enroll, --delete, --list or --test")
    if a.enroll and a.enroll not in users:
        ap.error(f"{a.enroll} is not in data/users.json. Known users: {', '.join(users)}")
    fs, cap, vectors, last = FaceService(), open_camera(a.camera), [], 0.0
    while cap.isOpened():
        ok, frame = cap.read()
        if not ok:
            break
        frame = cv2.flip(frame, 1)
        face = fs.aligned(frame)
        if a.enroll:
            if face is not None and time.time() - last > 0.4:
                vectors.append(fs.embed(face))
                last = time.time()
            msg = f"{len(vectors)}/20  turn your head slowly, then step back to 2 m"
        elif face is None:
            msg = "no face"
        else:
            uid, score = fs.identify(face)
            msg = f"{users.get(uid, {}).get('name', 'unknown')} {score:.2f} | " + "%s %.2f" % fs.emotion(face)
        cv2.putText(frame, msg, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 200), 2)
        cv2.imshow("FITSYNC face (q to quit)", frame)
        if cv2.waitKey(1) == ord("q") or len(vectors) >= 20:
            break
    cap.release()
    cv2.destroyAllWindows()
    if a.enroll:
        if len(vectors) < 8:
            raise SystemExit("Not enough clear face images. Add light, face the camera and try again.")
        fs.enroll(a.enroll, vectors)
        print(f"Saved the face of {users[a.enroll]['name']} ({len(vectors)} samples, no photos stored).")


if __name__ == "__main__":
    main()
