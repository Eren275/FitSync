# Tests of the two contributions (22 December 2026)

## Fatigue
Data: Elshafei and Shihab, Zenodo, doi 10.5281/zenodo.3698242 (wrist sensor, dumbbell curls, sets marked fatigued or not).
The file lists 10 participants but contains only 4 different recordings (P0, P1, P3, P4); the others are copies.

| | Fatigued sets (5) | Other sets (14) |
|---|---|---|
| Mean score | 35.2 | 10.6 |
| Last three repetitions at 35 or more | 4 | 3 |

AUC of the mean score 0.91 over 267 repetitions. The limits in `fatigue.py` were not changed after the test.
**Not tested:** the score measured by the webcam against the rating of real people.

## Dumbbell weight
Data: 320 random photos of the ImageNet class "dumbbell"; readable weights were written down by eye before the reader was run.

| | Right | Wrong | Unknown |
|---|---|---|---|
| Development photos, readable (24) | 11 | 1 | 12 |
| **New photos, readable (24)** | **14** | **1** | **9** |
| New photos without a single readable weight (136) | - | 5 | 131 |

Running program with three of these photos as video: right after 3 to 11 s.
**Not tested:** recognition of registered dumbbells by size and colour with real dumbbells (only 12 generated scenes, all right).

## Hand shapes (pointer and pinch)
Data: 60 random photos per class from HaGRID (sample of 30k, public). Counted where MediaPipe found a hand.

| Photo shows | Hand found | Recognised | Pointer or pinch by mistake |
|---|---|---|---|
| Index finger | 53 | 51 | - |
| Pinch ("OK") | 57 | 52 | - |
| Palm, fist, thumbs-up | 171 | - | 0 |
| Two fingers (second run, 50 photos per class) | 91 | 84 | 0; "two" was never seen in 229 photos of other shapes |
