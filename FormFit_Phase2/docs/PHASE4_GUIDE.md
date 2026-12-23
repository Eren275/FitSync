# Phase IV guide

Open PowerShell in the `FormFit_Phase2` folder. First time only: double-click `install.bat`.

## What was built

| Phase IV item | Where | How to show it |
|---|---|---|
| CRUD content based on context | `content_store.py`, `manage_content.py` | Press **M**: add, edit and delete users and exercises. The list shows what fits the current person. |
| Context awareness | `context_engine.py` | The "Context" line on every screen (key **C**) explains each decision. |
| AR object | `FormFit_Unity/` | `run_ar.bat`, then show the printed marker. |
| YOLO detection and tracking | `object_tracker.py` | Hold a dumbbell in the picture: it gets a box and an ID (DB-01). |
| $1 for objects and skeleton | `one_dollar.py` | "Last rep" card: `$1 body` and `$1 weight`. Drawing a circle with the weight confirms. |
| Face identification | `face_service.py` | The chip at the top right says "Face ID". |
| Expression and adaptive interface | `face_service.py`, `adaptation.py` | Smile for 3 s: 2 extra reps. Frown for 3 s: calm colours, larger cue, longer rest. |
| Gaze heatmap and adaptive interface | `gaze.py`, `adaptation.py` | Key **H** shows the heatmap. Looking at a card for 1.2 s selects it. |
| Experiment with 5 users | `experiment.py` | See below. |
| ANOVA | `analyze_anova.py` | See below. |
| Heuristic evaluation | `docs/HEURISTIC_EVALUATION.md` | |

## The two contributions

| Contribution | Where | How to show it |
|---|---|---|
| Fatigue | `fatigue.py` | First set: 2 normal repetitions. Second set: move clearly slower. The FATIGUE card rises; at 65 the app says "You look tired". Thumbs-up = rest now. |
| Dumbbell weight | `weight_estimator.py` | On the equipment screen, hold the number about 50 cm from the camera for a few seconds. Arrow up / down corrects it by hand. |

**Hand control while choosing (not during a set)**

| Hand | Effect |
|---|---|
| Index finger only | Moves a pointer. Stay 1.3 s on a card or button to choose it. |
| Thumb and index finger together, other fingers open | Move sideways to turn the 3D coach (preview screen and Unity). |
| Two fingers (index and middle) for a moment | Next exercise, or number of sets 1, 2, 3, 1 ... |
| Thumbs-up or fist, 2 s | Confirm |
| Open palm, 2 s | Start or pause; Back on the exercise screens |
| Crossed arms, 2 s | Finish |

**Repetitions per set:** 2, for short demonstrations. For real training set `REPS_PER_SET = None` in `config.py`
(8, 10 or 12 by level). The experiment always uses 5.

**Register your own dumbbells** (recognised later even without a visible number). Hold the dumbbell sideways, 1.5 to 2.5 m away:

```
venv\Scripts\python.exe weight_estimator.py --learn 5
venv\Scripts\python.exe weight_estimator.py --list
```
A number without a unit is read as kg. For dumbbells in pounds set `WEIGHT_UNIT = "lb"` in `config.py`.
Test results and what is not tested yet: `docs/results/CONTRIBUTIONS.md`.

## Set up once

1. **Faces.** For every team member (the IDs are listed by the first command):

   ```
   venv\Scripts\python.exe face_service.py --list
   venv\Scripts\python.exe face_service.py --enroll U001
   ```
   Check it with `--test`. Only numbers are stored, never a photo.
2. **Gaze.** Sit or stand where you will use the app, then look at nine dots:

   ```
   venv\Scripts\python.exe gaze.py
   ```
   Calibrate again for each person. A webcam measures gaze roughly, best within 1 m.
3. **Exercise templates.** Replace the synthetic ones with real recordings. This saves $P and $1 templates together:

   ```
   venv\Scripts\python.exe record_templates.py --label squat_good --webcam --reps 3
   ```
   Repeat for `squat_knees_in`, `shoulder_press`, `romanian_deadlift` and `bicep_curl`. Then delete
   `templates\synthetic_*.json` and `templates\one_dollar\*synthetic*.json`.
4. **AR marker.** Print `docs/AR_MARKER.pdf` at 100 %, check that the black square is 10 cm wide, glue it on cardboard.
5. **Unity program.** In Unity Hub: Add > `FormFit_Unity`, open it with Unity 6000.6.5f1, then use the menu
   **FITSYNC > 2. Build Windows program**. The build is not stored on GitHub, so every PC that shows AR needs this once.

## Run

| File | Purpose |
|---|---|
| `run_real.bat` | webcam + Bluetooth |
| `run_ar.bat` | the same plus the Unity AR window |
| `run_demo.bat` | simulated user, no camera |
| `run_tests.bat` | all automatic tests |

Useful options: `run_all.py --fullscreen` (needed for accurate gaze), `--no-bluetooth`, and `--prop bottle`, which counts
a bottle as a dumbbell if you have no weight.

## Experiment

**Easiest way:** double-click `run_study.bat`. It leads through all five people and then calculates everything.
The single steps are:

1. Print `docs/CONSENT_FORM.md` and get it signed. Use codes (P01 to P05), never names.
2. For each participant:

   ```
   venv\Scripts\python.exe experiment.py --participant P01 --record
   ```
   The program first calibrates gaze for this person, then tells you what to say, chooses the order of the conditions, measures the times and asks the questions.
   Leave out `--record` if the person did not agree to video.
3. `experiment.py --status` shows what is done. `--only gesture` repeats one condition.
4. After the fifth person:

   ```
   venv\Scripts\python.exe analyze_anova.py
   venv\Scripts\python.exe tools\gaze_heatmap.py
   venv\Scripts\python.exe docs\build_phase4_report.py
   venv\Scripts\python.exe docs\build_paper.py
   ```
   The results and charts appear in `docs/results/`, and the Word report is written again with the real numbers.
   The research paper is rewritten from "planned study" to a version with result tables. These scripts overwrite the Word files, so run them **before** you
   edit the files by hand. The slides are not updated by a script: add your results to
   `FITSYNC_Presentation.pptx` yourself.

## Privacy

Face data, gaze data and videos stay on the PC. They are excluded from git. Deleting a user in the content manager
also deletes their face data and workout history.

## If something does not work

| Problem | Solution |
|---|---|
| "CAMERA NOT AVAILABLE" or no picture | Close Teams, Zoom and the Camera app. Check Windows Settings > Privacy > Camera. |
| Face not recognised | Enrol again in the room where you present, with light from the front. |
| Weight stays unknown | Show the printed number closer, with light from the front, or use arrow up / down. |
| Dumbbell not found | Hold it side-on and nearer to the camera, against a plain background. |
| Unity says "Waiting for FITSYNC" | Start `run_ar.bat`; Unity alone has no camera picture. |
| The 3D object floats or is too small | The marker was not printed at 100 %. |
| Expression is wrong | Look relaxed for the first five seconds: the app learns your resting face then. |
