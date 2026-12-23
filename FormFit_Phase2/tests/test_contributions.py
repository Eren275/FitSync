"""Self-test of the two contributions: fatigue and dumbbell weight.   python tests/test_contributions.py

Generated movements only check the code.  The results reported in the paper come from
real recordings and photos, see docs/results/CONTRIBUTIONS.md.
"""
import os
import random
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import weight_estimator as we  # noqa: E402
from context_engine import ContextEngine  # noqa: E402
from exercise_rules import RepCounter  # noqa: E402
from fatigue import FatigueEstimator, rep_metrics  # noqa: E402
from session import Session  # noqa: E402
import context_engine  # noqa: E402
from test_all import tmp_data  # noqa: E402
from tools.synthetic import rep_frames  # noqa: E402


def workout(rule, lengths, seed=0, fps=25, depth=None):
    """Skeletons with camera noise and uneven timing, through the real repetition counter."""
    rng, rc, t, out = random.Random(seed), RepCounter(rule), 0.0, []
    for i, seconds in enumerate(lengths):
        for lm in rep_frames(rule, seed=seed * 100 + i, frames=int(seconds * fps), depth=depth[i] if depth else 1.0):
            t += rng.uniform(0.7, 1.3) / fps
            rep = rc.update(lm, t)
            if rep:
                out.append(rep_metrics(rep["frames"], rep["times"], rule))
        t += rng.uniform(0.2, 0.5)
    return out


def test_fatigue_needs_a_slowdown():
    for rule in ("squat", "press", "hinge", "curl"):
        for seed in range(8):
            est = FatigueEstimator()
            est.start_set("a")
            scores = [est.on_rep(m)["score"] for m in workout(rule, [2.0 + random.Random(seed).uniform(-.1, .1)] * 12, seed)]
            assert len(scores) == 12 and max(scores) < 35, (rule, seed, scores)          # steady = not tired
            est.start_set("b")
            scores = [est.on_rep(m)["score"] for m in workout(rule, [2.0] * 5 + [2.0 + .35 * i for i in range(1, 8)], seed)]
            assert max(scores[:4]) < 35 and scores[-1] >= 65, (rule, seed, scores)       # twice as slow = tired
            assert est.reason() in ("speed", "pause")


def test_face_alone_is_not_fatigue():
    est = FatigueEstimator()
    est.start_set("a")
    for _ in range(40):
        est.on_face(True)
    assert max(est.on_rep(m)["score"] for m in workout("curl", [2.0] * 10)) < 65


def test_baseline_is_kept_between_sets_only():
    est = FatigueEstimator()
    est.start_set(("U001", "curl", 5.0))
    for m in workout("curl", [2.0] * 6):
        est.on_rep(m)
    est.start_set(("U001", "curl", 5.0))
    assert [est.on_rep(m)["score"] for m in workout("curl", [3.6] * 4, 3)][-1] >= 65      # slow second set is noticed
    est.start_set(("U001", "curl", 7.5))
    assert est.level == "learning" and est.on_rep(None)["score"] == 0                     # new weight, new baseline


def test_session_reacts_to_fatigue():
    data, t = tmp_data(), [0.0]
    s = Session(ContextEngine(data), clock=lambda: t[0])
    s.on_face("U001", .9)
    base, rest = s.content()["target_reps"], s.content()["rest_seconds"]
    s.exercise, s.sets, s.screen = "db_bicep_curl", 2, "S06"
    s.on_objects([{"id": "DB-01", "label": "dumbbell", "conf": .8, "box": [0, 0, 1, 1], "hidden": False,
                   "weight": {"kg": 10, "label": "10 kg", "source": "number"}}])
    s.go("S07")
    assert not s.on_command("thumbs_up")                                      # resting early only after the message
    for m in workout("curl", [2.0] * 3 + [4.5] * 3):
        s.on_rep({"label": "bicep_curl", "matches": True, "metrics": m})
    assert s.tired_alert and s.content()["target_reps"] == base               # the running set is not changed
    assert s.on_command("thumbs_up") and s.screen == "S11" and s.set_log == [6]
    c = s.content()
    assert c["target_reps"] == base - 2 and c["rest_seconds"] == rest + 30 and "8 kg" in c["fatigue_note"], c["fatigue_note"]
    assert s.fatigue_log[0] >= 65
    s.input_mode = "gesture"
    assert s.content()["target_reps"] == base                                 # experiment without adaptation
    s.input_mode = "adaptive"
    s.reps, s.screen = 4, "S10"
    s.finish()
    s.tick()
    saved = s.engine.history["U001"][-1]
    assert saved["weight_kg"] == 10 and len(saved["fatigue"]) == 2
    shutil.rmtree(data.parent)


def test_two_repetitions_per_set():
    """Short sets: the first set is the baseline, slow repetitions in the second set are noticed at once."""
    context_engine.REPS_PER_SET = 2
    try:
        for rule in ("squat", "press", "hinge", "curl"):
            for seed in range(6):
                est = FatigueEstimator(2)
                m = workout(rule, [2.0] * 6, seed)
                scores = []
                for k in range(0, 6, 2):
                    est.start_set("a")
                    scores += [est.on_rep(x)["score"] for x in m[k:k + 2]]
                assert max(scores) < 65, (rule, seed, scores)
        data, t = tmp_data(), [0.0]
        s = Session(ContextEngine(data), clock=lambda: t[0])
        s.on_face("U001", .9)
        assert s.content()["target_reps"] == 2 and s.fatigue.baseline == 2
        s.exercise, s.sets, s.screen = "db_bicep_curl", 3, "S06"
        s.go("S07")
        m = workout("curl", [2.0, 2.0, 4.6, 4.6])
        for x in m[:2]:
            s.on_rep({"label": "bicep_curl", "matches": True, "metrics": x})
        s.tick()
        assert s.screen == "S11" and s.set_log == [2] and s.fatigue_log == [0]
        s.go("S06")
        s.go("S07")
        s.on_rep({"label": "bicep_curl", "matches": True, "metrics": m[2]})
        assert s.tired_alert and s.reps == 1                                  # message during the second set
        s.on_rep({"label": "bicep_curl", "matches": True, "metrics": m[3]})
        s.tick()
        assert s.screen == "S11" and s.content()["target_reps"] == 1          # tired: one repetition fewer
        s.emotion.mode = s.plan_mode = "energetic"
        s.tired = None
        assert s.content()["target_reps"] == 2                                # never more than chosen
        shutil.rmtree(data.parent)
    finally:
        context_engine.REPS_PER_SET = None


def test_weight_text():
    p = we.parse
    assert p("5 KG") == (5.0, True, "5 kg") and p("10KGS")[0] == 10 and p("7,5 kg")[0] == 7.5
    assert p("20LBS")[:2] == (9.07, True) and p("3lb|1.4kg")[0] == 1.36
    assert p("15") == (15.0, False, "15 kg") and p("15", "lb")[2] == "15 lb"
    for junk in ("2006", "SON-3", "11", "500 KG", "KG", "", "1.4.5", "V8", "0"):
        assert p(junk) is None, junk


def picture(text, size=1.6):
    img = np.full((720, 1280, 3), (70, 80, 90), np.uint8)
    cv2.rectangle(img, (420, 260), (860, 460), (40, 40, 40), -1)
    cv2.putText(img, text, (520, 390), cv2.FONT_HERSHEY_SIMPLEX, size, (255, 255, 255), 5)
    return img, (420 / 1280, 260 / 720, 860 / 1280, 460 / 720)


def test_weight_is_read_from_the_mirrored_preview():
    est = we.WeightEstimator(path=Path("missing.json"))
    img, b = picture("7.5 KG")
    mirrored, mb = cv2.flip(img, 1), (1 - b[2], b[1], 1 - b[0], b[3])
    seen = [est.update("DB-01", mirrored, mb, None, mirrored=True) for _ in range(12)]
    assert seen[0] is None and seen[-1] == {"kg": 7.5, "label": "7.5 kg", "source": "number"}, seen[-1]
    img, b = picture("")
    assert not any(est.update("DB-02", img, b, None) for _ in range(12))                  # nothing printed: unknown
    est.forget({"DB-02"})
    assert "DB-01" not in est.known


def person(ppm):
    """33 joints of a standing person at a given scale (pixels per metre) in a 1280 x 720 picture."""
    lm = [[.5, .5, 0.0, 0, 0, 0] for _ in range(33)]
    for i, (x, y) in {11: (.18, -.5), 12: (-.18, -.5), 13: (.22, -.22), 14: (-.22, -.22), 23: (.1, 0), 24: (-.1, 0),
                      25: (.1, .42), 26: (-.1, .42)}.items():
        lm[i] = [.5 + x * ppm / 1280, .5 + y * ppm / 720, .95, x, y, 0.0]
    return lm


def scene(ppm, cm, colour):
    img = np.full((720, 1280, 3), (90, 90, 90), np.uint8)
    n, h = cm / 100 * ppm, max(8, cm / 250 * ppm)
    x, y = 640 - n / 2, 360 - h / 2
    cv2.rectangle(img, (int(x), int(y)), (int(x + n), int(y + h)), colour, -1)
    return img, (x / 1280, y / 720, (x + n) / 1280, (y + h) / 720)


def test_own_dumbbells_by_size_and_colour():
    red, blue = (40, 40, 200), (200, 80, 30)
    mine = []
    for kg, cm, col in ((3, 20, red), (5, 25, blue), (10, 33, blue)):
        img, b = scene(300, cm, col)
        mine.append({"kg": kg, **we.look(img, b, person(300))})
    for ppm in (180, 240, 330, 420):                                          # nearer and farther away
        for kg, cm, col in ((3, 20, red), (5, 25, blue), (10, 33, blue)):
            img, b = scene(ppm, cm, col)
            got = we.match_set(we.look(img, b, person(ppm)), mine)
            assert got and got["kg"] == kg, (ppm, kg, got)
    img, b = scene(300, 25, red)
    assert we.match_set(we.look(img, b, person(300)), mine) is None           # right size, wrong colour
    img, b = scene(300, 25, blue)
    assert we.match_set(we.look(img, b, None), mine) is None                  # no body = no ruler



def hand(kind):
    """21 points of a hand held upright: 'point', 'pinch', 'palm' or 'fist'."""
    h = [[.5, .6] for _ in range(21)]
    for i, (mcp, pip, tip) in enumerate([(5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)]):
        x = .46 + .027 * i
        out = kind == "palm" or (kind == "point" and i == 0) or (kind == "pinch" and i > 0)
        h[mcp], h[pip], h[tip - 1], h[tip] = [x, .50], [x, .45 if out else .47], [x, .42 if out else .50], [x, .38 if out else .53]
    h[2], h[3], h[4] = [.44, .56], [.45, .54], [.47, .53]
    if kind == "pinch":
        h[6], h[7], h[8], h[4] = [.45, .455], [.44, .47], [.43, .49], [.43, .495]
    if kind == "palm":
        h[2], h[3], h[4] = [.42, .56], [.39, .53], [.36, .51]
    return h


def test_finger_and_pinch_shapes():
    from gestures import classify_hand, pinch_point, point_tip
    assert point_tip(hand("point")) and not pinch_point(hand("point")) and classify_hand(hand("point")) is None
    assert pinch_point(hand("pinch")) and not point_tip(hand("pinch"))
    for other in ("palm", "fist"):
        assert not point_tip(hand(other)) and not pinch_point(hand(other)), other


def test_pointer_chooses_and_pinch_turns():
    data, t = tmp_data(), [0.0]
    s = Session(ContextEngine(data), clock=lambda: t[0])
    s.on_face("U001", .9)
    s.screen = "S04"
    lm = [p[:3] for p in person(300)]
    width = abs(lm[11][0] - lm[12][0])

    def aim(px, py, seconds, **extra):
        """Hold the finger so that the pointer is at (px, py) of the 1440 x 900 screen."""
        tip = [.5 + (px / 1440 - .5) * 3.2 * width, (lm[11][1] + lm[12][1]) / 2 + (py / 900 - .5) * 2.6 * width]
        for _ in range(round(seconds * 15)):
            t[0] += 1 / 15
            s.on_pose({"body_visible": True, "landmarks": lm, "point": tip, **extra})
            s.tick()
    aim(720, 480, .8)
    assert s.focus == 1 and s.screen == "S04"                                 # second card, not chosen yet
    assert .3 < s.snapshot()["pointer"]["progress"] < 1
    aim(720, 480, 1.5)
    assert s.screen == "S05" and s.exercise == s.content()["exercise"]["id"]  # stayed: opened
    aim(1270, 690, .3)
    s.screen = "S05"
    aim(1000, 300, .4)
    aim(790 + 2 * 96, 620, 1.8)
    assert s.sets == 3
    aim(1270, 690, 1.8)
    assert s.screen == "S06"                                                  # Start button
    s.go("S05")
    aim(1270, 690, 3)
    assert s.screen == "S05"                                                  # a finger left there does not press again
    before = s.pointer.yaw
    for x in (.40, .45, .50, .55, .60):
        t[0] += 1 / 15
        s.on_pose({"body_visible": True, "landmarks": lm, "point": None, "pinch": [x, .4]})
    assert abs(s.pointer.yaw - before - 60) < 1
    s.on_pose({"body_visible": True, "landmarks": lm})
    s.on_pose({"body_visible": True, "landmarks": lm, "pinch": [.2, .4]})
    assert abs(s.pointer.yaw - before - 60) < 1                               # letting go and gripping again keeps the angle
    s.input_mode = "keyboard"
    s.screen = "S04"
    aim(270, 480, 2)
    assert s.screen == "S04"                                                  # keyboard condition of the experiment
    shutil.rmtree(data.parent)


if __name__ == "__main__":
    failed = 0
    for fn in [v for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)]:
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
