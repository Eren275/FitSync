"""The whole experiment with one double-click (run_study.bat).

Continues with the next person (P01, P02, ...) and, after the fifth, calculates the ANOVA,
draws the gaze heatmaps and writes the paper and report with the real numbers.
"""
import subprocess
import sys

from config import ROOT
from experiment import CONDITIONS, read_trials

PEOPLE = 5


def complete():
    rows = read_trials()
    return [p for p in sorted({r["participant"] for r in rows})
            if {r["condition"] for r in rows if r["participant"] == p} >= set(CONDITIONS)]


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT).returncode


def main():
    while len(done := complete()) < PEOPLE:
        code = next(f"P{i:02d}" for i in range(1, 100) if f"P{i:02d}" not in done)
        print(f"\nFinished: {len(done)} of {PEOPLE}. Next person: {code} (about 10 minutes)")
        print("Write down who this code is on paper only. Get the consent form signed first.")
        if input("Press Enter to start, or type q to stop for now: ").strip().lower() == "q":
            return
        run("experiment.py", "--participant", code)
    print("\nAll five people are done. Calculating the results...")
    for step in (("analyze_anova.py",), ("tools/gaze_heatmap.py",), ("docs/build_paper.py",), ("docs/build_phase4_report.py",)):
        if not (ROOT / step[0]).exists():          # the paper scripts are not part of the public copy
            continue
        if run(*step):
            print("This step did not work:", step[0])
    print("\nResults: docs/results     New paper and report: the output folder")


if __name__ == "__main__":
    main()
