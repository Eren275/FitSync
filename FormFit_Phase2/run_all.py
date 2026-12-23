"""Start every part of FITSYNC as separate processes connected by sockets.

    python run_all.py                      # webcam + real Bluetooth scan
    python run_all.py --sim                # no camera: simulated user + simulated phone
    python run_all.py --bt-sim AA:BB:CC:DD:EE:02   # real camera, pretend Laila's phone is near
Ctrl+C or closing the window stops everything.
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PY = sys.executable


def registered_addresses():
    """--sim pretends every phone in data/users.json is near the laptop."""
    import json
    users = json.loads((ROOT / "data" / "users.json").read_text(encoding="utf-8"))["users"]
    return [u["bt_addresses"][0] for u in users.values() if u.get("bt_addresses")] or ["AA:BB:CC:DD:EE:01"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", action="store_true", help="simulated vision + Bluetooth (no hardware)")
    ap.add_argument("--bt-sim", nargs="*", help="simulate these Bluetooth addresses")
    ap.add_argument("--video", help="use a video file instead of the webcam")
    ap.add_argument("--show", action="store_true", help="also show the OpenCV debug window")
    ap.add_argument("--fullscreen", action="store_true", help="full-screen GUI (needed for accurate gaze)")
    ap.add_argument("--prop", choices=["bottle"], help="count a bottle as a dumbbell")
    ap.add_argument("--no-bluetooth", action="store_true", help="identify users by face only")
    ap.add_argument("--ar", action="store_true", help="also open the Unity AR view")
    ap.add_argument("--participant", help="used by experiment.py")
    ap.add_argument("--condition", default="adaptive", help="used by experiment.py")
    ap.add_argument("--record", help="used by experiment.py: save the camera to this mp4")
    a = ap.parse_args()

    hub = [PY, "hub_server.py"]
    if a.participant:
        hub += ["--participant", a.participant, "--condition", a.condition]
    procs = [subprocess.Popen(hub, cwd=ROOT)]
    time.sleep(1.0)
    if a.sim or a.bt_sim is not None:
        addrs = a.bt_sim or registered_addresses()
        procs.append(subprocess.Popen([PY, "bluetooth_service.py", "--simulate", *addrs], cwd=ROOT))
    elif not (a.no_bluetooth or a.participant):      # experiment: everybody is a guest
        procs.append(subprocess.Popen([PY, "bluetooth_service.py"], cwd=ROOT))
    if a.sim:
        procs.append(subprocess.Popen([PY, "tools/simulate_vision.py"], cwd=ROOT))
    else:
        cmd = [PY, "vision_service.py"] + (["--video", a.video] if a.video else []) + (["--show"] if a.show else [])
        cmd += (["--prop", a.prop] if a.prop else []) + (["--record", a.record] if a.record else [])
        procs.append(subprocess.Popen(cmd, cwd=ROOT))
    if a.ar:
        exe = ROOT.parent / "FormFit_Unity" / "Build" / "FITSYNC_AR.exe"
        if exe.exists():
            procs.append(subprocess.Popen([str(exe)], cwd=exe.parent))
        else:
            print("Unity AR view is not built yet, see docs/PHASE4_GUIDE.md:", exe)
    gui = subprocess.Popen([PY, "gui_client.py"] + (["--fullscreen"] if a.fullscreen else []), cwd=ROOT)
    try:
        gui.wait()
    except KeyboardInterrupt:
        pass
    finally:
        procs[0].terminate()                 # hub first: the others then close cleanly (video file)
        for p in procs[1:] + [gui]:
            try:
                p.wait(timeout=4)
            except subprocess.TimeoutExpired:
                p.terminate()


if __name__ == "__main__":
    main()
