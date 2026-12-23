"""Writes output/HCI_Project_Phase_IV_FITSYNC.docx from the course template.

Experiment results and heatmaps are inserted from docs/results/ when they exist.
Until then the report says clearly that the experiment has not been run.
"""
import json
import re
import sys
from copy import deepcopy
from pathlib import Path

import docx
from docx.shared import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RESULTS, IMAGES = ROOT / "docs" / "results", ROOT / "docs" / "images"
TEMPLATE = ROOT / "docs" / "HCI_Project_Phase_IV_template.docx"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "output" / "HCI_Project_Phase_IV_FITSYNC.docx"
MEMBERS = [("247403", "Ibrahim Hafez Abdelhady"), ("247247", "Mohammed Ramadan Gomaa"),
           ("225119", "Ahmed Mohamed Tarek"), ("247639", "Kareem Mohamed"),
           ("", "Omar Ammar"), ("245209", "Omar Khaled"), ("243879", "Osama ahmed")]


FINDINGS = (0.35, 1.05, 0.65, 2.1, 0.65, 1.7)          # column widths of the findings table


def rich(par, text):
    for part in re.split(r"(\*\*.+?\*\*)", text):
        bold = part.startswith("**")
        par.add_run(part.strip("*") if bold else part).bold = bold


def table(doc, rows, widths=None):
    t = doc.add_table(rows=0, cols=len(rows[0]))
    t.style = "Table Grid"
    for i, r in enumerate(rows):
        for cell, text in zip(t.add_row().cells, r):
            rich(cell.paragraphs[0], f"**{text}**" if i == 0 and text else text)
            for run in cell.paragraphs[0].runs:
                run.font.size = Pt(9)
    if widths:
        t.autofit = False
        for r in t.rows:
            for cell, w in zip(r.cells, widths):
                cell.width = Inches(w)
    doc.add_paragraph()


def markdown(doc, path, level=1, skip_title=True, until=None):
    """Small Markdown subset: headings, tables, lists, pictures, paragraphs."""
    lines, i = path.read_text(encoding="utf-8").splitlines(), 0
    buffer = []

    def flush():
        if buffer:
            rich(doc.add_paragraph(), " ".join(buffer))
            buffer.clear()
    while i < len(lines):
        s = lines[i].strip()
        if until and s == until:
            break
        if s.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip().replace("`", "") for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            table(doc, rows, FINDINGS if rows[0][0] == "#" else None)
            continue
        pic = re.match(r"!\[(.*?)\]\((.+?)\)", s)
        if pic:
            flush()
            doc.add_picture(str(path.parent / pic[2]), width=Inches(5))
        elif s.startswith("#"):
            flush()
            n = len(s) - len(s.lstrip("#"))
            if not (n == 1 and skip_title):
                doc.add_heading(s.lstrip("# "), min(9, level + n - 1))
        elif s.startswith("- "):
            flush()
            item = s[2:]
            while i + 1 < len(lines) and lines[i + 1].startswith("  "):
                i += 1
                item += " " + lines[i].strip()
            rich(doc.add_paragraph(style="List Paragraph"), "•  " + item.replace("`", ""))
        elif s:
            buffer.append(s.replace("`", "").replace("*Keep", "Keep"))
        else:
            flush()
        i += 1
    flush()


def picture(doc, path, caption, width=6.0):
    if path.exists():
        doc.add_picture(str(path), width=Inches(width))
        doc.add_paragraph().add_run(caption).italic = True


def main():
    doc = docx.Document(TEMPLATE)
    info, team = doc.tables[0], doc.tables[1]
    info.cell(0, 1).text = "FITSYNC: AI Gym Posture Coach"
    info.cell(1, 1).text = "https://github.com/omarrMohamed536/HCI-FormFit"
    while len(team.rows) < len(MEMBERS) + 1:
        team._tbl.append(deepcopy(team.rows[-1]._tr))
    for row, (sid, name) in zip(team.rows[1:], MEMBERS):
        row.cells[0].text, row.cells[1].text = sid, name

    h, p = doc.add_heading, lambda text: rich(doc.add_paragraph(), text)
    for row in team.rows[1:]:                         # all members must fit on page 1 with the signature line
        row.height = Pt(12.5)
        for cell in row.cells:
            for par in cell.paragraphs:
                par.paragraph_format.space_before = par.paragraph_format.space_after = Pt(0)
                par.paragraph_format.line_spacing = 1
    for par in [x for x in doc.paragraphs if not x.text.strip()]:
        par.paragraph_format.space_before = par.paragraph_format.space_after = Pt(0)
        for run in par.runs:
            run.font.size = Pt(4)
    h("FITSYNC: Phase IV report", 1).paragraph_format.page_break_before = True
    p("FITSYNC is a touchless workout coach for a laptop with a webcam. Phase IV adds content management, "
      "augmented reality, object detection, face identification, expression and gaze based adaptation, and an experiment.")
    h("1. System overview", 1)
    p("Every part is a separate program connected to one socket hub. The vision service reads the camera once and shares "
      "the results, so the Unity window needs no camera of its own.")
    table(doc, [["Part", "Technology", "Sends to the hub"],
                ["Vision service", "MediaPipe, YOLOv8, YuNet, SFace, $P, $1", "skeleton, gestures, repetitions, objects, face, expression, gaze"],
                ["Bluetooth service", "bleak", "registered phones in range"],
                ["GUI", "pygame", "keyboard input (baseline condition)"],
                ["Content manager", "tkinter", "create, read, update, delete requests"],
                ["AR view", "Unity 6", "nothing; receives pictures, marker pose and workout state"]])

    h("2. CRUD content based on the context", 1)
    p("The content manager creates, reads, updates and deletes **users** and **exercises**. It is tied to the context in three "
      "ways: the list shows for every exercise whether it fits the current person, equipment and injury, and why; a new exercise starts "
      "with values that match this context; and a saved change is used for the very next suggestion. All input is validated, "
      "and deleting a user also deletes their history and face data.")
    picture(doc, IMAGES / "content_manager.png", "Content manager: the person has a knee injury, so two exercises are marked as unsuitable.")
    h("3. Context awareness", 1)
    table(doc, [["Context", "Source", "Effect"],
                ["Identity", "Face ID, Bluetooth", "language, level, goal, history"],
                ["Equipment", "YOLO, otherwise the profile", "which exercises are suggested"],
                ["Injury", "profile", "hides exercises with a high knee load"],
                ["History", "earlier sessions", "recently trained exercises move down; last correction is repeated"],
                ["Time of day", "clock", "warm-up advice and longer rest in the evening"],
                ["Expression", "camera", "repetitions, rest, colours and amount of detail"],
                ["Gaze", "camera", "focused card and position of the correction"],
                ["Other people", "Bluetooth, Face ID", "a second person never takes over a running session"]])
    h("4. Augmented reality object", 1)
    p("The vision service finds a printed ArUco marker and calculates its 3D position. Unity places a 3D dumbbell on it while the user "
      "prepares, and a 3D coach demonstrating the selected exercise afterwards. During a knee correction, arrows push the coach's knees outwards. "
      "A 3D ring also follows every weight found by YOLO, without a marker.")
    picture(doc, IMAGES / "ar_test_scene.png", "Unity view with the 3D coach on the marker (generated test scene, not a camera picture).")
    h("5. Object detection and tracking with YOLO", 1)
    card = ROOT / "models" / "yolo_dumbbell.json"
    if card.exists():
        m = json.loads(card.read_text(encoding="utf-8"))
        p(m["report"])
    p("The tracker gives each weight an identity such as DB-01. It predicts the movement, and keeps the identity for up to 4 seconds when the "
      "weight is hidden, for example behind the body.")
    h("6. Action recognition with $1 for objects and skeleton", 1)
    p("**Skeleton:** a repetition becomes one stroke, the path of the wrists followed by the path of the shoulders. "
      "**Object:** the path of the weight during the repetition is one stroke (raise, lower, swing or circle). "
      "A swinging weight triggers a correction, and a circle drawn with the weight confirms a choice, so the user does not need to put it down.")
    p("Two changes were made to the original algorithm. Full rotation invariance is off, because up and down are different exercises, "
      "and thin strokes are scaled uniformly. $P (DollarPy) from Phase II still runs, so both results can be compared on screen.")
    h("7. Face identification", 1)
    p("YuNet finds the face that belongs to the tracked skeleton, and SFace turns it into 128 numbers that are compared with the registered "
      "users. Four of six pictures must agree before somebody is logged in. No photo is stored. "
      "On the public LFW benchmark, with teams of six, 573 of 576 single pictures were recognised correctly and none was matched "
      "to the wrong person. 12 of 4,800 pictures of strangers were accepted, before the rule of four matching pictures.")
    h("8. Facial expression and adaptive interface", 1)
    p("The first five seconds are taken as the person's resting face, because many relaxed faces look sad or angry to the model. "
      "An expression must last 2.5 seconds before the interface reacts. Physical effort can look like anger, so the number of repetitions never changes during a set.")
    table(doc, [["Expression", "Mode", "Adaptation"],
                ["happy", "energetic", "2 more repetitions in the next set, upbeat message"],
                ["neutral, surprised", "normal", "none"],
                ["angry, disgust, fearful, sad", "calm", "2 fewer repetitions and 20 s more rest in the next set, calm colours, fewer details, larger correction"]])
    h("9. Gaze heatmap and adaptive interface", 1)
    p("Iris position and head direction are mapped to the screen after a nine-dot calibration. Looking time is collected for every screen on a "
      "32 x 20 grid. The interface reacts in three ways: looking at an exercise card for 1.2 s selects it, the correction "
      "appears in the half of the picture the user looks at most, and a correction that was not seen within 2 s grows and is spoken again.")
    heat = sorted(RESULTS.glob("heatmap_*.png"))
    for f in heat:
        picture(doc, f, f"Gaze heatmap of screen {f.stem[8:]}", 5.5)
    if not heat:
        p("[TO DO: run the sessions, then tools/gaze_heatmap.py. The heatmaps are inserted here automatically.]")
    picture(doc, IMAGES / "adaptive_screens.png", "Equipment, gaze heatmap, energetic mode and calm mode. Generated test data, not results of participants.", 6.3)
    h("10. Experiment with five users", 1)
    p("**Question.** Does touchless and adaptive control make choosing and completing an exercise faster, less error-prone and more satisfying than the keyboard?")
    p("**Design.** Within subjects, one factor with three levels: keyboard, gesture, and adaptive (gesture with gaze and expression). The order is counterbalanced.")
    p("**Task.** From the welcome screen, choose the bodyweight squat, do one set of five repetitions and reach the summary screen, starting 2 to 2.5 m away.")
    p("**Measures.** Selection time, total time, errors, and three ratings from 1 to 5 (ease, satisfaction, tiring to control). Errors are rejected commands, "
      "a wrong exercise, and every time the experimenter had to help.")
    p("**Ethics.** Participants sign a consent form, are identified by a code, and video is optional.")
    h("11. Results (ANOVA)", 1)
    anova = RESULTS / "ANOVA_RESULTS.md"
    if anova.exists():
        markdown(doc, anova, level=1)
    else:
        p("[TO DO: the experiment has not been run yet. Run experiment.py with five people, then analyze_anova.py, "
          "then this script again. The real results are inserted here automatically.]")
    h("12. Heuristic evaluation", 1)
    markdown(doc, ROOT / "docs" / "HEURISTIC_EVALUATION.md", level=1, until="## Sheet for each team member")
    h("13. Limits", 1)
    for t in ("A webcam estimates gaze roughly. It separates large areas such as cards, not single words.",
              "Expression models are less reliable at a distance and differ between people. They are used for gentle changes only.",
              "Face identification has no protection against a photo of a registered person. It selects a profile and protects nothing secret.",
              "The coaching is training guidance and not medical advice."):
        doc.add_paragraph("•  " + t, style="List Paragraph")
    OUT.parent.mkdir(exist_ok=True)
    doc.save(OUT)
    print("written:", OUT)


if __name__ == "__main__":
    main()
