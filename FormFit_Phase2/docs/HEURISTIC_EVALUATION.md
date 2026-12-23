# Heuristic evaluation of FITSYNC

**Method.** Nielsen's 10 usability heuristics, applied to screens S01-S12, the content manager
and the Unity AR view. This is an inspection of the interface and the code. It is not user data.

**Evaluators.** This first pass was prepared with an AI assistant from the running build and its
source code. Nielsen recommends 3 to 5 independent evaluators, because one evaluator finds only
about a third of the problems. Each team member should do their own pass with the sheet in
`docs/HEURISTIC_EVALUATION.md` before reading the table below, and the severities should then be averaged.

**Severity:** 0 = not a problem, 1 = cosmetic, 2 = minor, 3 = major, 4 = catastrophe.

## Summary

| Severity | Found | Fixed in Phase IV | Open |
|---|---|---|---|
| 4 catastrophe | 0 | 0 | 0 |
| 3 major | 5 | 5 | 0 |
| 2 minor | 7 | 3 | 4 |
| 1 cosmetic | 2 | 0 | 2 |

## Findings

| # | Heuristic | Where | Problem | Severity | Status and recommendation |
|---|---|---|---|---|---|
| 1 | H1 Visibility of system status | S03 | The equipment screen showed DB-01 and DB-02 from the user's profile, even when no weight was in the room. The user could believe that the camera had seen them. | 3 | **Fixed.** The panel says "Seen by the camera", "From your profile" or "Nothing detected yet", and real detections show a confidence. |
| 2 | H9 Help users recover from errors | S01 | Login by phone address can fail silently, because phones change their Bluetooth address. The user stayed a guest without knowing why. | 3 | **Fixed.** Face ID identifies the user; the chip shows which method was used (Face ID, Bluetooth or Guest). |
| 3 | H1 Visibility of system status | S08 | The correction was always at the bottom of the picture. People who watch their upper body can miss it. | 3 | **Fixed.** The banner moves to the half the user looks at; a missed cue grows and is spoken once more. |
| 4 | H5 Error prevention | All | If one connected window stopped responding, the whole program froze, including rep counting. | 3 | **Fixed.** Every window has its own sender and old pictures are dropped. Covered by an automatic test. |
| 5 | H7 Flexibility and efficiency | Content | Adding a user or an exercise needed manual editing of JSON files. One typing mistake broke the app. | 3 | **Fixed.** The content manager (key M) checks every field and applies the change immediately. |
| 6 | H8 Aesthetic and minimalist design | S07 | Context strip, last-rep card, badges and counter compete for attention during exercise. | 2 | **Fixed for strained users.** Calm mode hides the details. Consider hiding the context strip for everybody outside demonstrations (key C). |
| 7 | H6 Recognition rather than recall | S04 | Swiping was the only way to move between cards and had to be remembered. | 2 | **Fixed.** Looking at a card also selects it, and the card says so. The gesture bar stays visible. |
| 8 | H3 User control and freedom | S03 | With a weight in the hand, a thumbs-up is hard to make. The user had to put the weight down. | 2 | **Fixed.** Drawing a circle with the weight confirms. |
| 9 | H4 Consistency and standards | All | An open palm means "start" on S01, "bodyweight" on S03 and "pause" on S07. | 2 | **Open.** Use the palm only for start and pause, and offer bodyweight as a card on S04. |
| 10 | H2 Match with the real world | S07 | "$P body" and "$1 body" scores are technical terms that mean nothing to an athlete. | 2 | **Open.** They are needed for grading. For a real release, show them only in a developer view. |
| 11 | H4 Consistency and standards | Arabic | Titles, cues and tips are translated, but buttons and hints stay in English, and the layout stays left to right. | 2 | **Open.** Move the remaining texts to `content.json` and mirror the layout. |
| 12 | H10 Help and documentation | S01 | First-time users see all gestures only on S02. Nothing lets them practise a gesture safely. | 2 | **Open.** Add a short practice step that asks for each gesture once. |
| 13 | H1 Visibility of system status | S02 | The hint "Stand 2-3 m from the laptop" is small text at the bottom and cannot be read from that distance. | 1 | **Open.** Show it large over the camera picture while the body is not fully visible. |
| 14 | H8 Aesthetic and minimalist design | S12 | The main correction is shown as a raw label ("knees in"), not as a sentence. | 1 | **Open.** Use the text of the cue from the content file. |

## What already works well

- **H5 Error prevention:** finishing needs two steps, gestures need a 2-second hold, and repetitions
  do not count while tracking is lost.
- **H1 Visibility:** a ring shows how long a gesture has been held, and badges show camera, body and hand status.
- **H3 Control and freedom:** pause works from every workout screen and keeps the count.
- **Accessibility:** status is shown with an icon, a text and a colour, never with colour alone, and cues are spoken.

## Analysis

The five major problems share two causes. The first is **the interface claiming more than the system knew**
(1, 2): it showed equipment and identity that were only assumed. The second is **no path around a single
point of failure** (3, 4, 5). Phase IV addressed both, mostly by adding a second source for the same
information: camera beside profile, face beside Bluetooth, voice beside text.

The open problems are mainly about consistency and learning (9, 11, 12). They matter most for first-time
users, so the 5-user experiment should confirm them: note every moment in which a participant
hesitates with the open palm or asks what a gesture means.

Adaptation also creates a new risk. A screen that changes by itself can violate H4 (consistency) and H3
(control). FITSYNC limits this: an expression must last 2.5 s, the plan never changes during a set, and the
change is explained on screen. Whether people accept it is an open question for the experiment.

## Sheet for each team member

Use the app for 10 minutes, then list problems **on your own**. Compare afterwards.

| Evaluator | Screen | Heuristic (H1-H10) | Problem | Severity (0-4) |
|---|---|---|---|---|
| | | | | |
| | | | | |
| | | | | |
| | | | | |
| | | | | |

H1 visibility of system status, H2 match with the real world, H3 user control and freedom, H4 consistency and
standards, H5 error prevention, H6 recognition rather than recall, H7 flexibility and efficiency of use,
H8 aesthetic and minimalist design, H9 help users recognise and recover from errors, H10 help and documentation.
