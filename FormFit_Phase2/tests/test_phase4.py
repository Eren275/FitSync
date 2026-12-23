"""Self-test for the Phase IV parts.   python tests/test_phase4.py   (or pytest)

Generated data is used only to check the code. It is never written to
data/experiment and never appears in a result file of the project.
"""
import json
import math
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import numpy as np  # noqa: E402

import one_dollar  # noqa: E402
from adaptation import EmotionAdapter, GazeAdapter  # noqa: E402
from analyze_anova import analyse, holm, rm_anova  # noqa: E402
from content_store import ContentError, ContentStore  # noqa: E402
from context_engine import ContextEngine  # noqa: E402
from experiment import CONDITIONS, TrialLogger, order_for  # noqa: E402
from gaze import GazeEstimator, Heatmap, colour, features  # noqa: E402
from object_tracker import ObjectTracker  # noqa: E402
from session import Session  # noqa: E402
import context_engine  # noqa: E402
from test_all import tmp_data  # noqa: E402
from tools.synthetic import rep_frames  # noqa: E402

EXERCISE = {"name": {"en": "Front raise"}, "muscles": {"en": "Shoulders"}, "equipment": "dumbbell",
            "knee_load": "none", "rule": "press", "tips": {"en": ["Lift to shoulder height"]}}


def fails(fn, *a):
    try:
        fn(*a)
    except ContentError:
        return True
    return False


def test_crud():
    data = tmp_data()
    e = ContextEngine(data)
    st = ContentStore(e)
    # exercise: create -> appears in the suggestions -> update -> delete
    key = st.create("exercise", EXERCISE)["id"]
    assert key == "front_raise"
    assert "front_raise" in json.loads((data / "content.json").read_text(encoding="utf-8"))["exercises"]
    assert e.content["exercises"][key]["name"]["ar"] == "Front raise"         # falls back to English
    st.update("exercise", key, {"knee_load": "high"})
    rows = st.read("exercise", {"equipment": ["dumbbell"], "limitations": ["knee"]})["rows"]
    assert not rows[key]["fits"] and "knee" in rows[key]["reason"]
    rows = st.read("exercise", {"equipment": [], "limitations": []})["rows"]
    assert not rows[key]["fits"] and rows["bodyweight_squat"]["fits"]
    assert fails(st.delete, "exercise", key, (key,))                          # in use right now
    st.delete("exercise", key)
    assert key not in ContextEngine(data).content["exercises"]                # really gone from the file
    # users: validation, duplicate address, privacy on delete
    uid = st.create("user", {"name": "Test", "bt_addresses": ["11:22:33:44:55:66"], "level": "advanced"})["id"]
    assert uid == "U003" and ContextEngine(data).user_for_address("11:22:33:44:55:66") == uid
    assert fails(st.create, "user", {"name": ""})
    assert fails(st.create, "user", {"name": "X", "bt_addresses": ["hello"]})
    assert fails(st.create, "user", {"name": "X", "bt_addresses": ["11:22:33:44:55:66"]})
    assert fails(st.update, "user", "U999", {"name": "X"})
    e.save_session(uid, {"date": "2026-11-02T07:00:00", "exercise": "goblet_squat", "sets": [8], "reps": 8,
                         "main_cue": None})
    (data / "faces.json").write_text(json.dumps({uid: [[0.0]], "U001": [[1.0]]}), encoding="utf-8")
    st.delete("user", uid)
    assert uid not in json.loads((data / "history.json").read_text(encoding="utf-8"))
    assert list(json.loads((data / "faces.json").read_text(encoding="utf-8"))) == ["U001"]
    assert not st.handle({"op": "nonsense", "entity": "user"})["ok"]
    shutil.rmtree(data.parent)


def test_crud_over_sockets():
    import socket
    from hub_server import Hub
    from protocol import connect
    data = tmp_data()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    hub = Hub("127.0.0.1", port, engine=ContextEngine(data), verbose=False)
    hub.start()
    hub.session.on_face("U002")
    c = connect("admin", port=port, verbose=False)
    answers = c.messages()
    c.send({"type": "crud", "op": "create", "entity": "exercise", "data": EXERCISE})
    a = next(answers)
    assert a["ok"] and a["id"] == "front_raise"
    c.send({"type": "crud", "op": "read", "entity": "exercise"})
    a = next(answers)
    assert a["context"]["user"] == "Laila" and a["context"]["limitations"] == ["knee"]
    assert not a["rows"]["goblet_squat"]["fits"] and a["rows"]["front_raise"]["fits"]
    c.send({"type": "crud", "op": "delete", "entity": "user", "id": "U002"})
    assert next(answers)["ok"]
    assert hub.session.user_id is None                                        # back to guest, no crash
    c.close()
    hub.stop()
    shutil.rmtree(data.parent, ignore_errors=True)


def test_frozen_window_does_not_stop_the_hub():
    from hub_server import Hub
    from protocol import connect
    data = tmp_data()
    hub = Hub("127.0.0.1", 65477, engine=ContextEngine(data), verbose=False)
    hub.start()
    frozen = connect("ar", port=65477, verbose=False)                         # connected but never reads
    vis = connect("vision", port=65477, verbose=False)
    t0 = time.time()
    for _ in range(150):
        vis.send({"type": "frame", "jpg": "x" * 60000, "w": 800, "h": 450, "markers": []})
    vis.send({"type": "objects", "items": [{"id": "DB-01", "label": "dumbbell", "conf": .8, "box": [0, 0, 1, 1],
                                            "hidden": False}]})
    while not hub.session.objects and time.time() - t0 < 5:
        time.sleep(.01)
    assert hub.session.objects, "hub is blocked by a window that does not read"
    vis.close()
    frozen.close()
    hub.stop()
    shutil.rmtree(data.parent, ignore_errors=True)


def test_one_dollar():
    rec, ok = one_dollar.load("skeleton"), 0
    for kind in ("squat", "press", "hinge", "curl"):
        for s in range(10):
            ok += rec.recognize(one_dollar.rep_to_stroke(rep_frames(kind, seed=7000 + s)))[0] == kind
    rng, obj, good = random.Random(3), one_dollar.load("object"), 0
    shapes = {"raise": lambda t: (0.05 * math.sin(math.pi * t), -math.sin(math.pi * t)),
              "lower": lambda t: (0, math.sin(math.pi * t)),
              "swing": lambda t: (math.sin(2 * math.pi * t), 0.05 * t),
              "circle": lambda t: (math.cos(6.2 * t + 2), math.sin(6.2 * t + 2))}
    for label, f in shapes.items():
        for _ in range(10):
            pts = [(x + rng.gauss(0, .04), y + rng.gauss(0, .04)) for x, y in (f(i / 12) for i in range(13))]
            good += obj.recognize(pts)[0] == label
    print(f"  $1 skeleton {ok}/40, $1 object path {good}/40 (generated paths)")
    assert ok >= 38 and good >= 38
    circle = [(0.5 + 0.1 * 9 / 16 * math.cos(i / 2), 0.5 + 0.1 * math.sin(i / 2)) for i in range(13)]
    assert one_dollar.is_loop(circle) and not one_dollar.is_loop([(0.5, 0.2 + 0.02 * i) for i in range(13)])


def test_object_tracking():
    tr, t = ObjectTracker(), 0.0

    def box(x, y):
        return x - .05, y - .05, x + .05, y + .05
    for i in range(10):                                                       # two weights cross the picture
        t += 0.2
        items = tr.update([("dumbbell", .8, box(.2 + .02 * i, .5)), ("dumbbell", .7, box(.8 - .02 * i, .5))], t)
    ids = {o["id"]: o["box"][0] for o in items}
    assert set(ids) == {"DB-01", "DB-02"} and ids["DB-01"] < ids["DB-02"]
    for _ in range(10):                                                       # DB-02 hidden for two seconds
        t += 0.2
        items = tr.update([("dumbbell", .8, box(.38, .5))], t)
    hidden = {o["id"]: o["hidden"] for o in items}
    assert hidden == {"DB-01": False, "DB-02": True}
    t += 0.2
    items = tr.update([("dumbbell", .8, box(.38, .5)), ("dumbbell", .7, box(.62, .5))], t)
    assert {o["id"]: o["hidden"] for o in items} == {"DB-01": False, "DB-02": False}     # same ID again
    assert len(ObjectTracker().update([("dumbbell", .8, box(.5, .5))], 1.0)) == 0        # one frame is not enough


def test_emotion_adaptation():
    em = EmotionAdapter()
    assert not em.update("sad", .8, 0.0) and not em.update("sad", .8, 1.0) and em.mode == "normal"
    assert em.update("angry", .8, 2.6) and em.mode == "calm"                  # 2.5 s of strain
    assert not em.update("happy", .9, 3.0) and not em.update("neutral", .9, 3.2) and em.mode == "calm"
    assert em.update("neutral", .9, 6.0) and em.mode == "normal"

    data, t = tmp_data(), [0.0]
    s = Session(ContextEngine(data), clock=lambda: t[0])
    s.on_face("U001", .6)
    base = s.content()["target_reps"]
    s.screen, s.exercise, s.sets, s.reps = "S07", "goblet_squat", 2, 3
    for t[0] in (1.0, 2.0, 3.0, 4.0):
        s.on_emotion("angry", .9)
    c = s.content()
    assert c["ui_mode"] == "calm" and c["target_reps"] == base                # plan is fixed during a set
    s.reps = base
    s.tick()
    c = s.content()
    assert s.screen == "S11" and c["plan_mode"] == "calm" and c["target_reps"] == base - 2
    s.input_mode = "gesture"                                                  # experiment without adaptation
    assert s.content()["ui_mode"] == "normal"
    shutil.rmtree(data.parent)


def test_gaze():
    rng = np.random.default_rng(1)                                            # calibration recovers a known mapping
    feat = rng.normal(size=(200, 5)) * [.05, .03, .02, .1, .05]
    target = np.column_stack([.5 + 4 * feat[:, 0] + feat[:, 3], .5 + 5 * feat[:, 1] + feat[:, 4]])
    g = GazeEstimator(Path("missing.json"))
    assert not g.calibrated
    g.model = GazeEstimator.fit(feat, target)
    assert max(abs(a - b) for a, b in zip(g.predict(feat[0]), target[0])) < .03
    assert features([(0, 0)] * 10) is None
    h = Heatmap()
    for _ in range(30):
        h.add("S04", .15, .5, .1)
    h.add("S04", 1.4, .5, .1)                                                 # outside the screen is ignored
    assert abs(h.seconds("S04", (.05, .3, .3, .8)) - 3.0) < 1e-6
    img = colour(h.to_json()["S04"])
    assert img.shape == (20, 32, 4) and img[10, 4, 3] > 150 and img[2, 28, 3] == 0

    a, t = GazeAdapter(), 0.0                                                 # dwell on the third card
    got = []
    while t < 2.0:
        t += .1
        got.append(a.update("S04", .75, .5, t, cards=3))
    assert 2 in got and got.index(2) >= 11                                    # not before 1.2 s
    assert a.banner() == "bottom"
    for _ in range(40):
        t += .1
        a.update("S07", .3, .3, t)
    assert a.banner() == "top"                                                # cue goes where the user looks
    a.cue_started(t)
    for _ in range(25):
        t += .1
        a.update("S08", .3, .6, t)
    assert a.cue_missed(t)
    a.update("S08", .8, .55, t + .1)
    assert not a.cue_missed(t + .2)


def test_face_login_rules():
    data = tmp_data()
    s = Session(ContextEngine(data), clock=lambda: 0.0)
    s.on_bluetooth("U001", ["U001", "U002"])
    assert s.picking
    s.on_face("U002", .7)                                                     # face answers "who is training?"
    assert s.user_id == "U002" and not s.picking and s.content()["user"]["source"] == "Face ID"
    s.on_bluetooth(None, [])
    s.on_bluetooth(None, [])
    s.on_bluetooth(None, [])
    assert s.user_id == "U002"                                                # no phone needed
    s.screen = "S07"
    s.on_face("U001", .8)
    assert s.user_id == "U002" and s.other_user == "U001"                     # no switch during a set
    s.on_face("U999", .9)
    assert s.user_id == "U002"
    shutil.rmtree(data.parent)


def test_yolo_equipment_context():
    data = tmp_data()
    s = Session(ContextEngine(data), clock=lambda: 0.0)
    s.screen = "S03"                                                          # guest without a profile
    s.on_objects([{"id": "DB-01", "label": "dumbbell", "conf": .8, "box": [0, 0, 1, 1], "hidden": False}])
    s.on_command("thumbs_up")
    assert s.equipment == ["dumbbell"] and "goblet_squat" in s.engine.content["exercises"]
    assert any(c["id"].startswith(("db_", "goblet")) for c in s.content()["cards"])
    shutil.rmtree(data.parent)


def test_face_models():
    from face_service import EMOTIONS, FaceService
    fs = FaceService(Path(tempfile.mkdtemp()) / "faces.json")
    assert fs.aligned(np.zeros((480, 640, 3), np.uint8)) is None              # no face in a black picture
    a, b = (np.random.default_rng(i).integers(0, 255, (112, 112, 3), np.uint8) for i in (1, 2))
    va = fs.embed(a)
    assert va.shape == (128,) and abs(np.linalg.norm(va) - 1) < 1e-4
    fs.enroll("U001", [va] * 8)
    fs.reload()
    assert fs.match(va)[0] == "U001"
    assert [fs.identify(a)[0] for _ in range(4)] == [None, None, None, "U001"]           # needs four votes
    assert {fs.emotion(b)[0] for _ in range(30)} == {"neutral"}                # the resting face is neutral
    label, p = fs.emotion(a)
    assert label in EMOTIONS and 0 < p <= 1


def test_experiment_logger():
    data, t = tmp_data(), [100.0]
    folder = data / "experiment"
    s = Session(ContextEngine(data), clock=lambda: t[0])
    tl = TrialLogger("P01", "keyboard", s, folder, clock=lambda: t[0])
    assert not s.on_command("palm") and s.screen == "S01"                     # locked until "go"
    tl.start(s)

    def do(cmd, dt):
        t[0] += dt
        s.on_command(cmd)
        s.on_pose({"body_visible": True, "gesture": "palm"})                  # gestures are ignored here
        s.tick()
        tl.log(s.events, s)
        s.events = []
    for cmd, dt in (("palm", 2), ("palm", 3), ("crossed", 1), ("palm", 2), ("thumbs_up", 2), ("thumbs_up", 2)):
        do(cmd, dt)
    assert s.screen == "S06" and s.exercise == "bodyweight_squat" and s.gesture is None
    do("none", .5)
    do("none", 3.2)
    assert s.screen == "S07" and s.content()["target_reps"] == 5 and s.sets == 1
    for _ in range(5):
        s.on_rep({"label": "squat_good", "matches": True})
    do("none", 1)
    assert s.screen == "S12" and tl.done
    assert not tl.finished()
    t[0] += 6
    assert tl.finished()                                                      # the window closes by itself
    t[0] -= 6
    sel, total, errors, complete = (folder / "P01_keyboard_result.csv").read_text().splitlines()[1].split(",")
    assert abs(float(sel) - 15.7) < .05 and abs(float(total) - 16.7) < .05
    assert complete == "1" and int(errors) == 4, errors                       # wrong gesture + three unknown commands
    firsts = [order_for(f"P{i:02d}")[0] for i in range(1, 7)]
    assert sorted(firsts) == sorted(CONDITIONS * 2)                           # balanced order
    shutil.rmtree(data.parent)


def test_anova():
    # published worked example (Laerd Statistics): F(2, 10) = 12.53, p = .002
    x = [[45, 50, 55], [42, 42, 45], [36, 41, 43], [39, 35, 40], [51, 55, 59], [44, 49, 56]]
    r = rm_anova(x)
    assert abs(r["F"] - 12.53) < .01 and abs(r["p"] - .002) < .0006 and 1 / 2 <= r["eps"] <= 1
    from scipy import stats
    two = np.array(x, float)[:, :2]                                           # two conditions: F must equal t squared
    assert abs(rm_anova(two)["F"] - stats.ttest_rel(*two.T).statistic ** 2) < 1e-9
    assert np.allclose(holm([.01, .04, .03]), [.03, .06, .06])
    assert np.isnan(rm_anova([[1, 1, 1]] * 5)["F"])
    rng, rows, out = random.Random(5), [], Path(tempfile.mkdtemp())
    for p in range(1, 6):
        for i, c in enumerate(CONDITIONS):
            rows.append({"participant": f"P{p:02d}", "condition": c, "selection_time": 40 - 8 * i + rng.gauss(0, 2),
                         "total_time": 70 - 6 * i + rng.gauss(0, 3), "errors": rng.randint(0, 3), "ease": 3,
                         "satisfaction": min(5, 2 + i + rng.randint(0, 1)), "effort": 4 - i})
    text = analyse(rows, out).read_text(encoding="utf-8")
    assert "F(2, 8)" in text and "cannot be calculated" in text and (out / "selection_time.png").exists()
    try:
        analyse(rows[:6], out)
        raise AssertionError("two participants must be refused")
    except SystemExit:
        pass
    shutil.rmtree(out)


def test_marker_pose():
    from config import MARKER_SIZE_M
    from tools.simulate_ar import scene
    from vision_service import MarkerFinder
    m = MarkerFinder().find(scene(0.0, distance=.75))
    assert len(m) == 1 and m[0]["id"] == 0 and MARKER_SIZE_M == .10
    assert all(abs(a - b) < .02 for a, b in zip(m[0]["pos"], (.12, -.14, .75))), m[0]["pos"]
    assert m[0]["up"][1] > .98 and m[0]["normal"][2] < -.98                   # upright and facing the camera


def test_screens_draw():
    """Every screen is drawn in the normal, calm and energetic look with all overlays."""
    import pygame
    from gui_client import Renderer, apply_theme
    pygame.init()
    data = tmp_data()
    s = Session(ContextEngine(data), clock=time.monotonic)
    s.on_face("U001", .7)
    s.exercise, s.sets, s.set_log, s.cue = "goblet_squat", 2, [8], "knees_in"
    s.on_objects([{"id": "DB-01", "label": "dumbbell", "conf": .8, "box": [.3, .4, .5, .6], "hidden": True}])
    s.last_rep = {"label": "squat_good", "score": .8, "one_dollar": "squat", "one_dollar_score": .9,
                  "object": None, "object_score": 0, "min_angle": 92.0}
    r = Renderer()
    r.show_heat = True
    for mode in ("normal", "calm", "energetic"):
        s.emotion.mode, s.emotion.label = mode, "happy"
        for i in range(1, 13):
            s.screen = f"S{i:02d}"
            s.on_gaze(.4, .5)
            s.locked = i == 2
            r.draw(json.loads(json.dumps(s.snapshot())), None)
    apply_theme("neutral")
    shutil.rmtree(data.parent)


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in tests:
        try:
            t0 = time.time()
            fn()
            print(f"PASS {fn.__name__} ({time.time() - t0:.1f}s)", flush=True)
        except Exception as exc:                       # noqa: BLE001
            import traceback
            failed += 1
            print(f"FAIL {fn.__name__}: {exc!r}")
            traceback.print_exc()
    print("all tests passed" if not failed else f"{failed} test(s) failed")
    sys.exit(1 if failed else 0)
