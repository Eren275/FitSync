"""Phase IV experiment: 5 people, every person tries all three conditions.

  keyboard   walk to the laptop and use the keys (baseline)
  gesture    touchless gestures, adaptation switched off
  adaptive   gestures + gaze focus + expression-based adaptation

    python experiment.py --participant P01            # runs the three conditions in the right order
    python experiment.py --participant P01 --record   # also saves video (needs signed consent)
    python experiment.py --status

The task is the same each time: from the welcome screen, choose the bodyweight
squat, do 1 set of 5 reps and reach the summary screen.  The experimenter says
"go" and presses SPACE, which starts the clock.
Measured: selection time (go -> workout screen), total time, errors, ratings.
"""
import argparse
import csv
import subprocess
import sys
import time

from config import DATA_DIR, ROOT
from gaze import CALIBRATION

CONDITIONS = ["keyboard", "gesture", "adaptive"]
ORDERS = [[0, 1, 2], [1, 2, 0], [2, 0, 1], [0, 2, 1], [2, 1, 0], [1, 0, 2]]   # counterbalanced
FOLDER = DATA_DIR / "experiment"
TRIALS = FOLDER / "trials.csv"
FIELDS = ["participant", "condition", "order", "date", "selection_time", "total_time", "errors",
          "ease", "satisfaction", "effort", "complete"]
TASK_EXERCISE = "bodyweight_squat"          # available to everybody, with or without a weight
TASK_REPS = 5


class TrialLogger:
    """Runs inside the hub. Writes every event and one result file per trial.

    Errors = commands the screen could not accept + choosing the wrong exercise
    + every time the experimenter had to help with the keyboard in a touchless trial.
    """

    def __init__(self, participant, condition, session, folder=FOLDER, clock=time.monotonic):
        self.name = f"{participant}_{condition}"
        self.clock, self.folder, self.condition = clock, folder, condition
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"{self.name}_events.csv"
        self.path.write_text("seconds,event,detail\n", encoding="utf-8")
        session.input_mode, session.fixed_reps = condition, TASK_REPS
        session.locked = True                         # nothing reacts before "go"
        self.t0 = self.selected = None
        self.errors = 0
        self.done = False
        self.done_at = None

    def start(self, session):
        if self.t0 is None:
            self.t0 = self.clock()
            session.locked = False
            session.events = [("go", self.condition)]

    def log(self, events, session):
        if self.done or self.t0 is None:
            return
        now = self.clock() - self.t0
        with self.path.open("a", encoding="utf-8") as f:
            for name, detail in events:
                f.write(f"{now:.2f},{name},{detail}\n")
                if name in ("rejected", "assist") or (name == "exercise" and detail != TASK_EXERCISE):
                    self.errors += 1
                if name == "screen" and detail == "S07" and self.selected is None:
                    self.selected = now
                if name == "screen" and detail == "S12" and not self.done:
                    self.done, self.done_at = True, self.clock()
                    (self.folder / f"{self.name}_result.csv").write_text(
                        "selection_time,total_time,errors,complete\n"
                        f"{self.selected if self.selected is not None else -1:.2f},{now:.2f},{self.errors},"
                        f"{int(self.selected is not None)}\n", encoding="utf-8")


    def finished(self):
        """The window closes by itself 5 s after the summary screen appears."""
        return self.done and self.clock() - self.done_at > 5


def read_trials(path=TRIALS):
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write_trials(rows, path=TRIALS):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def order_for(participant):
    digits = "".join(ch for ch in participant if ch.isdigit())
    if not digits:
        raise SystemExit("Use a code with a number, for example P01 (never a real name).")
    return [CONDITIONS[i] for i in ORDERS[(int(digits) - 1) % len(ORDERS)]]


def ask(question):
    while True:
        v = input(question + " (1-5): ").strip()
        if v in ("1", "2", "3", "4", "5"):
            return int(v)


def calibrate():
    """Everybody looks differently, so the calibration of the last person is never reused."""
    CALIBRATION.unlink(missing_ok=True)
    while True:
        print("\nGaze calibration: the participant looks at nine dots, about 1 m from the screen.")
        input("Press Enter here to start...")
        subprocess.run([sys.executable, "gaze.py"], cwd=ROOT)
        if CALIBRATION.exists():
            return
        if input("Not calibrated. Try again? (yes/no): ").strip().lower() != "yes":
            print("Going on without calibration: write down that gaze is only rough for this participant.")
            return


def run_condition(participant, condition, position, record):
    result = FOLDER / f"{participant}_{condition}_result.csv"
    result.unlink(missing_ok=True)
    print(f"\n=== {participant}  condition {position}/3: {condition.upper()} ===")
    print("Tell the participant: 'Choose Bodyweight only, then Bodyweight squat, do 5 squats,")
    print("and stop when you see the summary screen.' The window then closes by itself.")
    if condition == "keyboard":
        print("They start 2-2.5 m away and walk to the laptop for every choice (Enter, Esc, arrows).")
    else:
        print("They stand 2-2.5 m away and use only gestures. Do not touch the keyboard unless they are stuck")
        print("(every key press is counted as an error).")
    print("When the window is open and the CAM light is on, say 'go' and press SPACE at the same moment.")
    input("Press Enter here to open the app...")
    cmd = [sys.executable, "run_all.py", "--fullscreen", "--participant", participant, "--condition", condition]
    if record:
        cmd += ["--record", str(FOLDER / f"{participant}_{condition}.mp4")]
    subprocess.run(cmd, cwd=ROOT)
    if not result.exists():
        print("The summary screen was not reached, so this trial was NOT saved. Run it again.")
        return None
    with result.open(encoding="utf-8") as f:
        r = next(csv.DictReader(f))
    if r["complete"] != "1":
        print("The workout was never started, so this trial was NOT saved. Run it again.")
        return None
    print("\nAsk the participant (1 = strongly disagree, 5 = strongly agree):")
    return {"participant": participant, "condition": condition, "order": position,
            "date": time.strftime("%Y-%m-%d %H:%M"), **r,
            "ease": ask("  It was easy to choose the exercise"),
            "satisfaction": ask("  I was satisfied with this way of control"),
            "effort": ask("  It was tiring to control the app")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--participant", help="code such as P01, never a real name")
    ap.add_argument("--record", action="store_true", help="save video; only with signed consent")
    ap.add_argument("--only", choices=CONDITIONS, help="repeat one condition")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    rows = read_trials()
    if a.status or not a.participant:
        for p in sorted({r["participant"] for r in rows}):
            print(p, "done:", ", ".join(r["condition"] for r in rows if r["participant"] == p))
        print(f"{len(rows)} trials saved in {TRIALS}" if rows else "No trials yet.")
        return
    order = order_for(a.participant)
    if a.record and input("Has the participant signed the consent form? (yes/no): ").strip().lower() != "yes":
        raise SystemExit("No recording without consent. Run again without --record, or get the form signed.")
    saved = {r["condition"] for r in rows if r["participant"] == a.participant}
    todo = [c for c in order if (c == a.only if a.only else c not in saved)]
    if not todo:
        print(f"{a.participant} has done all three conditions. Use --only to repeat one.")
        return
    calibrate()
    for i, condition in enumerate(order, 1):
        if condition not in todo:
            continue
        row = run_condition(a.participant, condition, i, a.record)
        if row:
            rows = [r for r in rows if (r["participant"], r["condition"]) != (a.participant, condition)] + [row]
            write_trials(rows)
            print("saved.")
    print("\nAfter all participants: python analyze_anova.py")


if __name__ == "__main__":
    main()
