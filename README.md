# FITSYNC

A touchless workout coach for a normal laptop webcam. It counts repetitions, corrects posture, and answers two
questions a trainer sees at a glance: **are you tired, and how heavy is your dumbbell?**

![Workout screen with fatigue score and dumbbell weight](FormFit_Phase2/docs/images/paper_tired.png)

*Program screen with generated example data.*

## Read

- [Research paper (PDF)](paper/FITSYNC_Research_Paper.pdf) and [presentation (PDF)](paper/FITSYNC_Presentation.pdf)
- [How to use and show every part](FormFit_Phase2/docs/PHASE4_GUIDE.md)
- [Test results and what is not tested yet](FormFit_Phase2/docs/results/CONTRIBUTIONS.md)

## Two contributions

| | How | Test |
|---|---|---|
| **Fatigue** | Score from 0 to 100 after every repetition: speed, range, pauses, steadiness, face | AUC 0.91 on published wrist-sensor recordings (4 recordings, 19 sets) |
| **Dumbbell weight** | Reads the number, or recognises a registered dumbbell by size and colour. Otherwise "unknown" | 24 new photos: 14 right, 1 wrong, 9 unknown |

A study with users has not been recorded yet. The tool for it is included (`run_study.bat`).

## Run (Windows, Python 3.10 to 3.12)

1. Open `FormFit_Phase2` and double-click `install.bat` once.
2. `run_real.bat` starts the webcam version, `run_demo.bat` a simulated user without a camera.
3. For the 3D coach, open `FormFit_Unity` in Unity 6000.6.5f1, choose **FITSYNC > 2. Build Windows program**, then use `run_ar.bat`.

| Folder | Content |
|---|---|
| `FormFit_Phase2` | The program (Python): vision service, hub, screens, tests |
| `FormFit_Unity` | The 3D coach (Unity, C#) |
| `paper` | Research paper and presentation |

HCI project (CS484), MSA University, Fall 2026. An AI assistant was used for parts of the software, the tests and the text.
