"""FITSYNC hub: the socket server that connects every part of the project.

    vision_service.py  --pose / rep / frame-->  HUB  --state / frame-->  gui_client.py
    bluetooth_service.py --bt_scan----------->       <--key (fallback)--
                         <--set_mode (workout/nav)--

Lab 4 ideas used here: a listening socket, one thread per client, a Lock that
protects the shared session, and a background ticker thread.
"""
import argparse
import json
import socket
import threading
import time

from config import HUB_HOST, HUB_PORT
from protocol import Connection
from content_store import ContentStore
from context_engine import ContextEngine
from experiment import TrialLogger
from session import Session


class Hub:
    def __init__(self, host=HUB_HOST, port=HUB_PORT, engine=None, verbose=True):
        self.host, self.port = host, port
        self.engine = engine or ContextEngine()
        self.session = Session(self.engine)
        self.store = ContentStore(self.engine)
        self.trial = None                  # TrialLogger during an experiment
        self.lock = threading.Lock()
        self.clients = []
        self.running = False
        self.verbose = verbose
        self.last_frame = None
        self.server = None

    def log(self, *a):
        if self.verbose:
            print("[hub]", *a, flush=True)

    # ------------------------------------------------------------- networking
    def start(self):
        self.server = socket.socket()
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((self.host, self.port))
        self.server.listen(5)
        self.running = True
        threading.Thread(target=self._accept_loop, daemon=True).start()
        threading.Thread(target=self._ticker, daemon=True).start()
        self.log(f"listening on {self.host}:{self.port}")

    def stop(self):
        self.running = False
        for c in list(self.clients):
            c.close()
        try:
            self.server.close()
        except OSError:
            pass

    def _accept_loop(self):
        while self.running:
            try:
                sock, addr = self.server.accept()
            except OSError:
                break
            conn = Connection(sock, addr)
            threading.Thread(target=self._client_loop, args=(conn,), daemon=True).start()

    def _client_loop(self, conn):
        with self.lock:
            self.clients.append(conn)
        try:
            for msg in conn.messages():
                self.handle(conn, msg)
        finally:
            with self.lock:
                if conn in self.clients:
                    self.clients.remove(conn)
                if conn.role == "vision":
                    self.session.vision_online = False
                if conn.role == "ar" and not any(c.role == "ar" for c in self.clients):
                    self.ar_view(False)
                if conn.role == "bluetooth":
                    self.session.bt_online = False
            self.log(f"{conn.role or conn.addr} disconnected")

    def ar_view(self, on):
        self.send_role("vision", {"type": "ar_view", "on": on})

    def crud_context(self):
        s = self.session
        p = self.engine.profile(s.user_id)
        eq = s.equipment if s.equipment is not None else (s.seen_equipment() or p["equipment"])
        return {"user": p["name"], "user_id": p["id"], "level": p["level"], "goal": p["goal"],
                "equipment": eq, "limitations": p["limitations"], "period": self.engine.period(),
                "emotion": s.emotion.mode, "screen": s.screen}

    def save_heatmap(self):
        grids = self.session.gaze.heat.to_json()
        if grids:
            folder = self.engine.data_dir / "gaze"
            folder.mkdir(exist_ok=True)
            name = self.trial.name if self.trial else time.strftime("%Y%m%d_%H%M%S")
            (folder / f"{name}.json").write_text(json.dumps(grids), encoding="utf-8")

    def ar_state(self, snap):
        """Flat version of the state for Unity (JsonUtility cannot read nested lists)."""
        c = snap["content"]
        ex = c.get("exercise") or {}
        if snap["fatigue"]["alert"] and not snap["cue"]:
            snap = {**snap, "cue": "tired"}
            c = {**c, "cue_text_en": "You look tired. Finish safely and rest."}
        return {"type": "ar_state", "screen": snap["screen"], "exercise": ex.get("name_en", ""),
                "rule": ex.get("rule", ""), "reps": snap["reps"], "target": c["target_reps"],
                "cue": snap["cue"] or "", "cue_text": c.get("cue_text_en", ""), "mode": c["ui_mode"],
                "countdown": snap["countdown"] or 0, "yaw": snap["yaw"],
                "objects": [{"id": o["id"] + (" " + o["weight"]["label"] if o.get("weight") else ""), "label": o["label"], "hidden": o["hidden"],
                             "x": (o["box"][0] + o["box"][2]) / 2, "y": (o["box"][1] + o["box"][3]) / 2,
                             "w": o["box"][2] - o["box"][0], "h": o["box"][3] - o["box"][1]}
                            for o in snap["objects"]]}

    def send_role(self, role, msg):
        for c in list(self.clients):
            if c.role == role:
                c.post(msg)

    # --------------------------------------------------------------- messages
    def handle(self, conn, msg):
        t = msg.get("type")
        if t == "hello":
            conn.role = msg.get("role")
            self.log(f"{conn.role} connected from {conn.addr}")
            if conn.role == "ar":
                self.ar_view(True)
            if conn.role == "vision":
                with self.lock:
                    s = self.session
                    if any(c.role == "ar" for c in self.clients):
                        conn.send({"type": "ar_view", "on": True})
                    conn.send({"type": "set_mode",
                               "mode": "workout" if s.screen in ("S07", "S08") else "nav",
                               "exercise": s.exercise, "reset": True})
            return
        if t == "frame":                       # forward camera preview to the GUI
            self.send_role("gui", msg)
            self.send_role("ar", msg)
            return
        with self.lock:
            s = self.session
            if t == "pose":
                s.on_pose(msg)
            elif t == "rep":
                s.on_rep(msg)
                self.log(f"rep {s.reps}: {msg.get('label')} score={msg.get('score')} cue={msg.get('cue')}")
            elif t == "bt_scan":
                before = s.user_id
                s.on_bluetooth(msg.get("user_id"), msg.get("candidates"))
                if s.user_id != before:
                    self.log(f"user context -> {s.user_id}")
            elif t == "face_id":
                s.on_face(msg.get("user_id"), msg.get("confidence", 0.0))
            elif t == "emotion":
                s.on_emotion(msg.get("label"), msg.get("confidence", 0.0))
            elif t == "gaze":
                s.on_gaze(msg["x"], msg["y"])
            elif t == "objects":
                s.on_objects(msg.get("items") or [])
            elif t == "object_gesture":        # circle drawn with the weight = confirm
                if s.input_mode != "keyboard" and s.screen in ("S03", "S04", "S05", "S11"):
                    s.on_command("thumbs_up")
            elif t == "crud":
                active = () if s.screen in ("S01", "S12") else (s.user_id, s.exercise)
                answer = self.store.handle(msg, self.crud_context(), active)
                if s.user_id not in self.engine.users:
                    s.user_id, s.id_source, s.user_confirmed = None, None, False
                if s.exercise not in self.engine.content["exercises"]:
                    s.exercise = None
                conn.send(answer)
            elif t == "key" and msg.get("action") == "trial_start":
                if self.trial:
                    self.trial.start(s)
            elif t == "key" and msg.get("action") in ("weight_up", "weight_down"):
                if s.screen in ("S03", "S04", "S05", "S06", "S11"):
                    s.set_weight(0.5 if msg["action"] == "weight_up" else -0.5)
            elif t == "key":                   # keyboard: testing, and the experiment baseline
                if self.trial and s.input_mode != "keyboard" and not s.locked:
                    s.events.append(("assist", msg.get("action")))
                s.on_command(msg.get("action"))
            elif t == "gesture_test":          # simulator: hold a gesture
                s.gesture = msg.get("gesture")

    def _ticker(self):
        last_screen = None
        while self.running:
            with self.lock:
                s = self.session
                s.tick()
                snap = s.snapshot()
                out, s.outbox = s.outbox, []
                events, s.events = s.events, []
                if self.trial:
                    self.trial.log(events, s)
                    if self.trial.finished():
                        s.closed, snap["closed"] = True, True
                if ("screen", "S12") in events:
                    self.save_heatmap()
            for m in out:
                self.send_role("vision", m)
            self.send_role("gui", snap)
            if any(c.role == "ar" for c in list(self.clients)):
                self.send_role("ar", self.ar_state(snap))
            if snap["screen"] != last_screen:
                self.log(f"screen -> {snap['screen']} {snap['screen_name']}")
                last_screen = snap["screen"]
            time.sleep(0.1)


def main():
    ap = argparse.ArgumentParser(description="FITSYNC socket hub")
    ap.add_argument("--host", default=HUB_HOST)
    ap.add_argument("--port", type=int, default=HUB_PORT)
    ap.add_argument("--participant", help="experiment: participant code, e.g. P01")
    ap.add_argument("--condition", choices=["keyboard", "gesture", "adaptive"], default="adaptive")
    a = ap.parse_args()
    hub = Hub(a.host, a.port)
    if a.participant:
        hub.trial = TrialLogger(a.participant, a.condition, hub.session)
    hub.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        hub.stop()


if __name__ == "__main__":
    main()
