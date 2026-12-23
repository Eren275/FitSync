"""Session state machine for screens S01-S12 (Phase I gesture vocabulary).

Pure logic, no sockets: the hub feeds it vision / Bluetooth events and calls
``tick`` ten times per second.  ``snapshot`` is what the GUI receives.
"""
import time
import datetime as dt

from adaptation import EmotionAdapter, GazeAdapter, MIN_PROB, MODE_OF
import context_engine
from fatigue import BASELINE_REPS, FatigueEstimator
from pointer import SCREENS as POINT_SCREENS, TURN_SCREENS, Pointer, targets
from config import (HOLD_SECONDS, NEXT_SECONDS, COUNTDOWN_SECONDS, TRACKING_LOST_AFTER,
                    REACQUIRE_STABLE, BT_MISSES_BEFORE_LEAVE)

SCREENS = {
    "S01": "Welcome", "S02": "Camera and gesture setup", "S03": "Equipment scan",
    "S04": "Suggested exercises", "S05": "Preview and confirm", "S06": "Position check",
    "S07": "Active workout", "S08": "Knee alignment cue", "S09": "Tracking interrupted",
    "S10": "Paused session", "S11": "Set complete - rest", "S12": "Session summary",
}

# gestures that are recognised on each screen (everything else is ignored)
ACTIVE_GESTURES = {
    "S01": {"palm"}, "S02": {"palm"}, "S03": {"thumbs_up", "palm"},
    "S04": {"thumbs_up", "palm", "next"}, "S05": {"thumbs_up", "palm", "next"},
    "S06": {"palm"}, "S07": {"palm"}, "S08": {"palm"}, "S09": {"palm"},
    "S10": {"thumbs_up", "palm", "crossed"}, "S11": {"thumbs_up", "crossed"},
    "S12": {"thumbs_up", "crossed"},
}




class HoldTracker:
    """A command fires once after being held; the user must release before the next.

    Two fingers ("next") need only a moment and repeat while they stay up.  The camera
    sometimes loses a hand for one or two pictures, so gaps shorter than GAP do not count.
    """
    GAP = 0.3

    def __init__(self, seconds=HOLD_SECONDS):
        self.seconds = seconds
        self.gesture = None
        self.start = 0.0
        self.need_release = False
        self.lost, self.repeat = None, False

    def needed(self):
        if self.gesture == "next":
            return NEXT_SECONDS + (0.6 if self.repeat else 0.0)
        return self.seconds

    def update(self, gesture, now):
        if gesture is None:
            self.lost = now if self.lost is None else self.lost
            if now - self.lost >= self.GAP:
                self.gesture, self.repeat = None, False
            if now - self.lost >= self.GAP / 3:                 # after a command a short release is enough
                self.need_release = False
            return None
        self.lost = None
        if self.need_release:
            return None
        if gesture != self.gesture:
            self.gesture, self.start, self.repeat = gesture, now, False
            return None
        if now - self.start >= self.needed():
            if gesture == "next":
                self.start, self.repeat = now, True
            else:
                self.need_release, self.gesture = True, None
            return gesture
        return None

    def progress(self, now):
        if self.gesture is None or self.need_release:
            return None, 0.0
        return self.gesture, min(1.0, (now - self.start) / self.needed())


class Session:
    def __init__(self, engine, clock=time.monotonic):
        self.engine = engine
        self.clock = clock
        self.hold = HoldTracker()
        self.pointer = Pointer()
        self.reset_all()
        # Bluetooth context
        self.user_id = None
        self.id_source = None       # "bluetooth" | "face"
        self.input_mode = "adaptive"  # experiment: keyboard | gesture | adaptive
        self.fixed_reps = None
        self.locked = False        # experiment: waits for the experimenter's "go"
        self.events = []            # (name, detail) for the experiment logger
        self.user_confirmed = False
        self.candidates = []
        self.pick = 0
        self.other_user = None
        self.bt_misses = 0
        self.vision_online = False
        self.bt_online = False
        self.outbox = []            # messages for the vision service (set_mode)

    # ------------------------------------------------------------------ state
    def reset_all(self):
        self.screen = "S01"
        self.equipment = None
        self.focus = 0
        self.exercise = None
        self.sets = None
        self.set_no = 1
        self.reps = 0
        self.set_log = []
        self.cue = None
        self.cue_counts = {}
        self.last_rep = None
        self.countdown_end = None
        self.rest_end = None
        self.finish_confirm = False
        self.started_at = None
        self.saved = False
        self.body_visible = False
        self.hand_visible = False
        self.gesture = None
        self.visible_since = None
        self.lost_since = None
        self.landmarks = None
        self.fps = 0.0
        self.closed = False
        self.objects = []           # tracked equipment from YOLO
        self.emotion = EmotionAdapter()
        self.gaze = GazeAdapter()
        # with short sets the first set is the baseline and the next one is judged
        short = context_engine.REPS_PER_SET
        self.fatigue = FatigueEstimator(min(BASELINE_REPS, max(2, short)) if short else BASELINE_REPS)
        self.tired = None           # result of the last set: None | "tiring" | "exhausted"
        self.tired_alert = False    # shown during a set; the person decides
        self.weight = None          # {"kg", "label", "source"} of the dumbbell in use
        self.fatigue_log = []       # highest score of every set
        self.plan_mode = "normal"   # expression mode the current set was planned with

    def go(self, screen):
        if screen != self.screen:
            if screen in ("S05", "S11") or (screen == "S06" and not self.reps):
                self.plan_mode = self.emotion.mode if self.input_mode == "adaptive" else "normal"
            if screen == "S08":
                self.gaze.cue_started(self.clock())
            if screen == "S07" and not self.reps:
                self.tired_alert = False
                self.fatigue.start_set((self.user_id, self.exercise, (self.weight or {}).get("kg")))
            self.events.append(("screen", screen))
            self.screen = screen
            self.pointer.screen_changed()
            self.hold = HoldTracker()
            want = "workout" if screen in ("S07", "S08") else "nav"
            self.outbox.append({"type": "set_mode", "mode": want,
                                "exercise": self.exercise, "reset": True})

    def content(self):
        main = max(self.cue_counts, key=self.cue_counts.get) if self.cue_counts else None
        return self.engine.build({"user_id": self.user_id, "equipment": self.equipment,
                                  "exercise": self.exercise, "cue": self.cue, "main_cue": main,
                                  "fatigue": self.tired if self.input_mode == "adaptive" else None,
                                  "weight": self.weight if self.loaded() else None,
                                  "other_user": self.other_user, "id_source": self.id_source,
                                  "plan_mode": self.plan_mode, "fixed_reps": self.fixed_reps,
                                  "emotion_mode": self.emotion.mode if self.input_mode == "adaptive" else "normal"})

    # ------------------------------------------------------- Phase IV inputs
    def on_face(self, user_id, score=0.0):
        """Face identification. Stronger than Bluetooth, but never switches mid-session."""
        if user_id not in self.engine.users or self.fixed_reps:   # participants stay anonymous
            return
        if self.screen in ("S01", "S02", "S03", "S12"):
            if self.user_id != user_id:
                self.events.append(("face_login", user_id))
            self.user_id, self.id_source, self.user_confirmed = user_id, "face", True
            self.candidates, self.other_user, self.bt_misses = [], None, 0
        elif self.user_id and user_id != self.user_id:
            self.other_user = user_id

    def on_emotion(self, label, prob, now=None):
        now = self.clock() if now is None else now
        if self.emotion.update(label, prob, now):
            self.events.append(("emotion_mode", self.emotion.mode))
        if self.screen in ("S07", "S08"):
            self.fatigue.on_face(prob >= MIN_PROB and MODE_OF.get(label) == "calm")

    def on_gaze(self, x, y, now=None):
        now = self.clock() if now is None else now
        cards = self.content()["cards"] if self.screen == "S04" else []
        card = self.gaze.update(self.screen, x, y, now, len(cards))
        if card is not None and card != self.focus and self.input_mode == "adaptive" and not self.pointer.active(now):
            self.focus = card
            self.events.append(("gaze_focus", card))

    def on_objects(self, items):
        self.objects = items
        # the weight can still be recognised while the person chooses an exercise
        if self.screen in ("S03", "S04", "S05", "S06") and (self.weight or {}).get("source") != "hand":
            seen = [o["weight"] for o in items if o.get("weight")]
            if seen:
                self.weight = seen[0]

    def loaded(self):
        """Is the current exercise done with a weight?"""
        ex = self.engine.content["exercises"].get(self.exercise or "")
        return ex["equipment"] != "none" if ex else self.equipment != []

    def set_weight(self, step):
        """Arrow up / down: correct the weight by hand."""
        kg = max(0.5, (self.weight or {}).get("kg", 4.5) + step)
        self.weight = {"kg": kg, "label": f"{kg:g} kg", "source": "hand"}

    def seen_equipment(self):
        return sorted({o["label"] for o in self.objects if o["label"] in ("dumbbell", "kettlebell")})

    # --------------------------------------------------------- Bluetooth input
    def on_bluetooth(self, user_id, candidates=None):
        """Bluetooth context.

        * one registered phone in range on a login screen -> that user
        * two or more on the Welcome screen and nobody confirmed yet -> picker
          ("Who's training?": two fingers for the next name, thumbs-up to confirm)
        * during a session another phone never takes over (other_user note)
        * a user only leaves after several missed scans, on S01/S12 only
        """
        self.bt_online = True
        cands = list(candidates) if candidates is not None else ([user_id] if user_id else [])
        login_screen = self.screen in ("S01", "S02", "S03", "S12")
        if self.user_id and self.user_id in cands:
            self.bt_misses = 0
        elif self.user_id:
            self.bt_misses += 1
            if (self.bt_misses >= BT_MISSES_BEFORE_LEAVE and self.screen in ("S01", "S12")
                    and self.id_source != "face"):
                self.user_id, self.user_confirmed = None, False
        if self.screen == "S01" and not self.user_confirmed and len(cands) >= 2:
            if self.user_id is not None or set(cands) != set(self.candidates):
                self.pick = 0
            self.user_id = None                 # ask instead of guessing by signal strength
            self.candidates = cands
        else:
            self.candidates = cands if self.user_id is None else []
            if self.user_id is None and login_screen and len(cands) == 1:
                self.user_id, self.id_source = cands[0], "bluetooth"
        others = [c for c in cands if c != self.user_id]
        self.other_user = others[0] if self.user_id and others else None

    @property
    def picking(self):
        return self.screen == "S01" and self.user_id is None and len(self.candidates) >= 2

    def allowed(self):
        if self.picking:
            return {"next", "thumbs_up"}
        if self.tired_alert and self.screen in ("S07", "S08"):
            return {"palm", "thumbs_up"}            # thumbs-up = rest now
        return ACTIVE_GESTURES.get(self.screen, set())

    # ------------------------------------------------------------ vision input
    def on_pose(self, msg, now=None):
        now = self.clock() if now is None else now
        self.vision_online = True
        self.body_visible = bool(msg.get("body_visible"))
        self.hand_visible = bool(msg.get("hand_visible"))
        self.landmarks = msg.get("landmarks")
        self.fps = msg.get("fps", 0.0)
        g = msg.get("gesture")
        if g == "two":                          # two fingers = next
            g = "next"
        if g == "fist":                         # closed fist = Enter (same as thumbs-up)
            g = "thumbs_up"
        if msg.get("crossed"):
            g = "crossed"
        self.gesture = None if self.input_mode == "keyboard" else g
        if self.body_visible:
            self.lost_since = None
            self.visible_since = self.visible_since or now
        else:
            self.visible_since = None
            self.lost_since = self.lost_since or now
        if self.input_mode != "keyboard" and not self.locked:
            self.on_pointer(msg.get("point"), msg.get("pinch"), now)

    def on_pointer(self, tip, pinch, now):
        """Index finger = pointer, pinch = turn the 3D coach."""
        self.pointer.turn(pinch if self.screen in TURN_SCREENS else None)
        on = self.screen in POINT_SCREENS
        areas = targets(self.screen, len(self.content()["cards"]) if on and self.screen == "S04" else 0,
                        len(self.candidates) if self.picking else 0) if on else []
        if self.finish_confirm:
            areas = []                      # finishing needs the deliberate second gesture
        hit = self.pointer.update(tip if areas else None, self.landmarks, areas, now)
        if self.pointer.active(now) and self.pointer.target and self.pointer.target[0] == "card":
            self.focus = self.pointer.target[1]
        if not hit:
            return
        kind, value = hit
        self.events.append(("pointer", value))
        if kind == "command":
            self.on_command(value, now)
        elif kind == "sets":
            self.sets = value
        elif kind == "pick":
            self.pick = value
            self.on_command("thumbs_up", now)
        elif kind == "card":
            self.focus = value
            self.on_command("thumbs_up", now)

    def on_rep(self, msg, now=None):
        if self.screen not in ("S07", "S08"):
            return                      # reps outside an active set are ignored
        self.reps += 1
        state = self.fatigue.on_rep(msg.get("metrics"))
        if state["level"] == "exhausted" and self.input_mode == "adaptive" and not self.tired_alert:
            self.tired_alert = True
            self.events.append(("fatigue", state["score"]))
        cue = msg.get("cue")
        if msg.get("label") and self.exercise and not msg.get("matches", True):
            cue = cue or "wrong_move"
        self.last_rep = {"label": msg.get("label"), "score": msg.get("score"),
                         "cue": cue, "min_angle": msg.get("min_angle"),
                         "one_dollar": msg.get("one_dollar"), "one_dollar_score": msg.get("one_dollar_score"),
                         "object": msg.get("object"), "object_score": msg.get("object_score"),
                         "object_ok": msg.get("object_ok")}
        self.cue = cue
        if cue:
            self.cue_counts[cue] = self.cue_counts.get(cue, 0) + 1
        self.go("S08" if cue else "S07")

    # --------------------------------------------------------------- commands
    def on_command(self, cmd, now=None):
        """cmd: palm | thumbs_up | crossed | next | prev"""
        now = self.clock() if now is None else now
        if self.locked:
            return False
        allowed = self.allowed()
        base = "next" if cmd == "prev" else cmd
        if base not in allowed:
            self.events.append(("rejected", cmd))
            return False
        self.events.append(("command", cmd))
        s = self.screen
        ctx = self.content()
        if s == "S01" and self.picking:
            n = len(self.candidates)
            if cmd == "next":
                self.pick = (self.pick + 1) % n
            elif cmd == "prev":
                self.pick = (self.pick - 1) % n
            elif cmd == "thumbs_up":
                self.user_id, self.id_source = self.candidates[self.pick], "bluetooth"
                self.user_confirmed = True
                others = [c for c in self.candidates if c != self.user_id]
                self.other_user = others[0] if others else None
                self.candidates = []
                self.hold = HoldTracker()
                self.hold.need_release = True
        elif s == "S01" and cmd == "palm":
            self.started_at = None
            self.go("S02")
        elif s == "S02" and cmd == "palm":
            if self.body_visible or not self.vision_online:
                self.go("S03")
        elif s == "S03":
            self.equipment = (self.seen_equipment() or list(ctx["profile_equipment"])) if cmd == "thumbs_up" else []
            self.focus = 0
            self.go("S04")
        elif s == "S04":
            n = max(1, len(self.content()["cards"]))
            if cmd == "next":
                self.focus = (self.focus + 1) % n
            elif cmd == "prev":
                self.focus = (self.focus - 1) % n
            elif cmd == "thumbs_up":
                cards = self.content()["cards"]
                if cards:
                    self.focus = min(self.focus, len(cards) - 1)
                    self.exercise = cards[self.focus]["id"]
                    self.events.append(("exercise", self.exercise))
                    self.sets = ctx["default_sets"]
                    self.go("S05")
            elif cmd == "palm":
                self.go("S03")
        elif s == "S05":
            if cmd == "next":
                self.sets = self.sets % 3 + 1             # 1, 2, 3, 1, ...
            elif cmd == "prev":
                self.sets = (self.sets - 2) % 3 + 1
            elif cmd == "thumbs_up":
                self.set_no, self.set_log = 1, []
                self.started_at = self.started_at or now
                self.go("S06")
            elif cmd == "palm":
                self.exercise = None
                self.go("S04")
        elif s in ("S07", "S08") and cmd == "thumbs_up":
            self.end_set(now)                       # only possible after the tired message
        elif s in ("S06", "S07", "S08", "S09") and cmd == "palm":
            self.go("S10")
        elif s == "S10":
            if cmd == "thumbs_up" and not self.finish_confirm:
                self.go("S06")
            elif cmd == "crossed":
                if self.finish_confirm:
                    self.finish()
                else:
                    self.finish_confirm = True      # stage 1: request finish
                    self.hold = HoldTracker()
                    self.hold.need_release = True   # must release before confirming
            elif cmd == "palm" and self.finish_confirm:
                self.finish_confirm = False
        elif s == "S11":
            if cmd == "thumbs_up":
                self.go("S06")
            elif cmd == "crossed":
                self.finish_confirm = True
                self.go("S10")
                self.hold.need_release = True
        elif s == "S12":
            if cmd == "thumbs_up":
                self.reset_all()
                self.go("S03")
            elif cmd == "crossed":
                self.reset_all()
                self.user_confirmed = False     # next person may pick again
                self.closed = True
        return True

    def finish(self):
        self.finish_confirm = False
        if self.reps:
            self.note_fatigue()
            self.set_log.append(self.reps)
            self.reps = 0
        self.go("S12")

    # ------------------------------------------------------------------- tick
    def tick(self, now=None):
        now = self.clock() if now is None else now
        allowed = self.allowed()
        g = self.gesture if self.gesture in allowed and not self.locked else None
        fired = self.hold.update(g, now)
        if fired:
            self.on_command(fired, now)

        s = self.screen
        if s == "S06":
            ready = self.body_visible
            if ready and self.countdown_end is None:
                self.countdown_end = now + COUNTDOWN_SECONDS
            elif not ready:
                self.countdown_end = None
            if self.countdown_end and now >= self.countdown_end:
                self.countdown_end = None
                self.cue = None
                self.go("S07")
        elif s in ("S07", "S08"):
            if self.lost_since and now - self.lost_since >= TRACKING_LOST_AFTER:
                self.go("S09")
            elif self.reps >= self.content()["target_reps"]:
                self.end_set(now)
        elif s == "S09":
            if self.visible_since and now - self.visible_since >= REACQUIRE_STABLE:
                if self.countdown_end is None:
                    self.countdown_end = now + COUNTDOWN_SECONDS
                if now >= self.countdown_end:
                    self.countdown_end = None
                    self.go("S07")
            else:
                self.countdown_end = None
        if self.screen == "S12" and not self.saved:
            self.saved = True
            self.save_history()

    def end_set(self, now):
        self.note_fatigue()
        self.set_log.append(self.reps)
        self.reps, self.cue, self.tired_alert = 0, None, False
        if self.set_no >= (self.sets or 1):
            self.go("S12")
        else:
            self.set_no += 1
            self.go("S11")
            self.rest_end = now + self.content()["rest_seconds"]

    def note_fatigue(self):
        """The next set is planned with the state at the end of this one."""
        level = self.fatigue.level
        self.tired = level if level in ("tiring", "exhausted") else None
        self.fatigue_log.append(self.fatigue.score)

    def save_history(self):
        if not self.exercise:
            return
        main = max(self.cue_counts, key=self.cue_counts.get) if self.cue_counts else None
        self.engine.save_session(self.user_id, {
            "date": dt.datetime.now().isoformat(timespec="seconds"),
            "exercise": self.exercise, "sets": self.set_log,
            "reps": sum(self.set_log), "main_cue": main,
            "weight_kg": self.weight["kg"] if self.weight and self.loaded() else None,
            "fatigue": self.fatigue_log})

    # --------------------------------------------------------------- snapshot
    def snapshot(self, now=None):
        now = self.clock() if now is None else now
        hold_g, hold_p = self.hold.progress(now)
        countdown = None
        if self.countdown_end:
            countdown = max(0, int(self.countdown_end - now + 0.999))
        rest_left = None
        if self.screen == "S11" and self.rest_end:
            rest_left = max(0, int(self.rest_end - now + 0.999))
        main = max(self.cue_counts, key=self.cue_counts.get) if self.cue_counts else None
        duration = None
        if self.started_at:
            duration = int(now - self.started_at)
        return {
            "type": "state", "screen": self.screen, "screen_name": SCREENS[self.screen],
            "user_id": self.user_id, "equipment": self.equipment, "focus": self.focus,
            "picking": self.picking, "pick": self.pick,
            "candidates": [{"id": c, **{k: self.engine.profile(c)[k] for k in ("name", "level", "lang", "goal")}}
                           for c in self.candidates] if self.picking else [],
            "exercise": self.exercise, "sets": self.sets, "set_no": self.set_no,
            "reps": self.reps, "set_log": self.set_log, "cue": self.cue,
            "last_rep": self.last_rep, "countdown": countdown, "rest_left": rest_left,
            "finish_confirm": self.finish_confirm, "hold": {"gesture": hold_g, "progress": hold_p},
            "gesture": self.gesture, "body_visible": self.body_visible,
            "hand_visible": self.hand_visible, "vision_online": self.vision_online,
            "bt_online": self.bt_online, "landmarks": self.landmarks, "fps": self.fps,
            "main_cue": main, "cue_counts": self.cue_counts, "duration": duration,
            "closed": self.closed, "content": self.content(),
            "fatigue": {**self.fatigue.state(), "alert": self.tired_alert, "log": self.fatigue_log},
            "weight": self.weight if self.loaded() else None,
            "pointer": {"pos": self.pointer.pos, "progress": self.pointer.progress(now)} if self.pointer.active(now) else None,
            "yaw": round(self.pointer.yaw, 1), "turning": self.pointer.grab is not None,
            "objects": self.objects, "seen_equipment": self.seen_equipment(),
            "emotion": {"label": self.emotion.label, "prob": self.emotion.prob, "mode": self.emotion.mode},
            "gaze": self.gaze.current(now), "cue_place": self.gaze.banner() if self.input_mode == "adaptive" else "bottom",
            "cue_missed": self.input_mode == "adaptive" and self.screen == "S08" and self.gaze.cue_missed(now),
            "heat": self.gaze.heat.to_json().get(self.screen), "input_mode": self.input_mode, "locked": self.locked,
        }
