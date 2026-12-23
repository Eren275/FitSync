"""Writes output/FITSYNC_Research_Paper.docx (IEEE conference layout, A4).

Without experiment data the paper is complete and describes the user study as planned.
As soon as five people are in data/experiment/trials.csv, the same script writes the
version with result tables and a description of the results.

    python docs/build_paper.py [other_output_file.docx]
"""
import re
import sys
from pathlib import Path

import docx
import numpy as np
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analyze_anova import MEASURES, matrix, pairwise, rm_anova  # noqa: E402
from experiment import CONDITIONS, read_trials  # noqa: E402

IMAGES = ROOT / "docs" / "images"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "output" / "FITSYNC_Research_Paper.docx"
COL = 3.36                                                # column width in inches

REFS = {
    "chen": "S. Chen and R. R. Yang, \"Pose Trainer: Correcting exercise posture using pose estimation,\" arXiv:2006.11718, 2020.",
    "gymcam": "R. Khurana, K. Ahuja, Z. Yu, J. Mankoff, C. Harrison, and M. Goel, \"GymCam: Detecting, recognizing and tracking simultaneous exercises in unconstrained scenes,\" Proc. ACM Interact. Mob. Wearable Ubiquitous Technol., vol. 2, no. 4, pp. 1-17, 2018, doi: 10.1145/3287063.",
    "aifit": "M. Fieraru, M. Zanfir, S. C. Pirlea, V. Olaru, and C. Sminchisescu, \"AIFit: Automatic 3D human-interpretable feedback models for fitness training,\" in Proc. IEEE/CVF CVPR, 2021, pp. 9914-9923, doi: 10.1109/CVPR46437.2021.00979.",
    "velloso": "E. Velloso, A. Bulling, H. Gellersen, W. Ugulino, and H. Fuks, \"Qualitative activity recognition of weight lifting exercises,\" in Proc. 4th Augmented Human Int. Conf., 2013, pp. 116-123, doi: 10.1145/2459236.2459256.",
    "dey": "A. K. Dey, \"Understanding and using context,\" Personal and Ubiquitous Computing, vol. 5, no. 1, pp. 4-7, 2001, doi: 10.1007/s007790170019.",
    "azuma": "R. T. Azuma, \"A survey of augmented reality,\" Presence: Teleoperators and Virtual Environments, vol. 6, no. 4, pp. 355-385, 1997, doi: 10.1162/pres.1997.6.4.355.",
    "barrett": "L. F. Barrett, R. Adolphs, S. Marsella, A. M. Martinez, and S. D. Pollak, \"Emotional expressions reconsidered: Challenges to inferring emotion from human facial movements,\" Psychological Science in the Public Interest, vol. 20, no. 1, pp. 1-68, 2019, doi: 10.1177/1529100619832930.",
    "webgazer": "A. Papoutsaki, P. Sangkloy, J. Laskey, N. Daskalova, J. Huang, and J. Hays, \"WebGazer: Scalable webcam eye tracking using user interactions,\" in Proc. 25th Int. Joint Conf. Artificial Intelligence (IJCAI), 2016, pp. 3839-3845.",
    "mediapipe": "C. Lugaresi et al., \"MediaPipe: A framework for building perception pipelines,\" arXiv:1906.08172, 2019.",
    "blaze": "V. Bazarevsky, I. Grishchenko, K. Raveendran, T. Zhu, F. Zhang, and M. Grundmann, \"BlazePose: On-device real-time body pose tracking,\" arXiv:2006.10204, 2020.",
    "dollar1": "J. O. Wobbrock, A. D. Wilson, and Y. Li, \"Gestures without libraries, toolkits or training: A $1 recognizer for user interface prototypes,\" in Proc. ACM UIST, 2007, pp. 159-168, doi: 10.1145/1294211.1294238.",
    "dollarp": "R.-D. Vatavu, L. Anthony, and J. O. Wobbrock, \"Gestures as point clouds: A $P recognizer for user interface prototypes,\" in Proc. ACM ICMI, 2012, pp. 273-280, doi: 10.1145/2388676.2388732.",
    "yolo": "J. Redmon, S. Divvala, R. Girshick, and A. Farhadi, \"You only look once: Unified, real-time object detection,\" in Proc. IEEE CVPR, 2016, pp. 779-788, doi: 10.1109/CVPR.2016.91.",
    "yoloworld": "T. Cheng, L. Song, Y. Ge, W. Liu, X. Wang, and Y. Shan, \"YOLO-World: Real-time open-vocabulary object detection,\" in Proc. IEEE/CVF CVPR, 2024, pp. 16901-16911, doi: 10.1109/CVPR52733.2024.01599.",
    "imagenet": "O. Russakovsky et al., \"ImageNet large scale visual recognition challenge,\" Int. J. Computer Vision, vol. 115, no. 3, pp. 211-252, 2015, doi: 10.1007/s11263-015-0816-y.",
    "dino": "S. Liu et al., \"Grounding DINO: Marrying DINO with grounded pre-training for open-set object detection,\" in Proc. ECCV, 2024, pp. 38-55, doi: 10.1007/978-3-031-72970-6_3.",
    "openimages": "A. Kuznetsova et al., \"The Open Images Dataset V4,\" Int. J. Computer Vision, vol. 128, no. 7, pp. 1956-1981, 2020, doi: 10.1007/s11263-020-01316-z.",
    "yunet": "W. Wu, H. Peng, and S. Yu, \"YuNet: A tiny millisecond-level face detector,\" Machine Intelligence Research, vol. 20, no. 5, pp. 656-665, 2023, doi: 10.1007/s11633-023-1423-y.",
    "sface": "Y. Zhong, W. Deng, J. Hu, D. Zhao, X. Li, and D. Wen, \"SFace: Sigmoid-constrained hypersphere loss for robust face recognition,\" IEEE Trans. Image Processing, vol. 30, pp. 2587-2598, 2021, doi: 10.1109/TIP.2020.3048632.",
    "aruco": "S. Garrido-Jurado, R. Muñoz-Salinas, F. J. Madrid-Cuevas, and M. J. Marín-Jiménez, \"Automatic generation and detection of highly reliable fiducial markers under occlusion,\" Pattern Recognition, vol. 47, no. 6, pp. 2280-2292, 2014, doi: 10.1016/j.patcog.2014.01.005.",
    "gg": "S. W. Greenhouse and S. Geisser, \"On methods in the analysis of profile data,\" Psychometrika, vol. 24, no. 2, pp. 95-112, 1959, doi: 10.1007/BF02289823.",
    "lfw": "G. B. Huang, M. Ramesh, T. Berg, and E. Learned-Miller, \"Labeled Faces in the Wild: A database for studying face recognition in unconstrained environments,\" Univ. of Massachusetts, Amherst, Tech. Rep. 07-49, 2007.",
    "nm": "J. Nielsen and R. Molich, \"Heuristic evaluation of user interfaces,\" in Proc. ACM CHI, 1990, pp. 249-256, doi: 10.1145/97243.97281.",
    "nl": "J. Nielsen and T. K. Landauer, \"A mathematical model of the finding of usability problems,\" in Proc. ACM INTERCHI, 1993, pp. 206-213, doi: 10.1145/169059.169166.",
}
REFS.update({
    "yamada": "T. Yamada and K. Kondo, \"Non-contact fatigue estimation in healthy individuals using Azure Kinect: Contribution of multiple kinematic features,\" Sensors, vol. 25, no. 21, Art. no. 6633, 2025, doi: 10.3390/s25216633.",
    "deem": "Z. Liu, X. Liu, and K. Li, \"Deeper exercise monitoring for smart gym using fused RFID and CV data,\" in Proc. IEEE INFOCOM, 2020, pp. 11-19, doi: 10.1109/INFOCOM41043.2020.9155360.",
    "elshafei": "M. Elshafei and E. Shihab, \"Towards detecting biceps muscle fatigue in gym activity using wearables,\" Sensors, vol. 21, no. 3, Art. no. 759, 2021, doi: 10.3390/s21030759.",
    "dataset": "M. Elshafei and E. Shihab, \"Predicting biceps fatigue using wearables and the rating of perceived exertion: A preliminary perspective,\" data set, Zenodo, 2020, doi: 10.5281/zenodo.3698242.",
    "velocity": "L. Sánchez-Medina and J. J. González-Badillo, \"Velocity loss as an indicator of neuromuscular fatigue during resistance training,\" Medicine & Science in Sports & Exercise, vol. 43, no. 9, pp. 1725-1734, 2011, doi: 10.1249/MSS.0b013e318213f880.",
    "hagrid": "A. Kapitanov, K. Kvanchiani, A. Nagaev, R. Kraynov, and A. Makhliarchuk, \"HaGRID - HAnd Gesture Recognition Image Dataset,\" in Proc. IEEE/CVF WACV, 2024, pp. 4560-4569, doi: 10.1109/WACV57701.2024.00451.",
    "rapidocr": "RapidAI, \"RapidOCR: Open source OCR toolbox,\" software. [Online]. Available: https://github.com/RapidAI/RapidOCR",
})
REFS["claude"] = "Anthropic, \"Claude Opus 5.5,\" large language model, 2026. [Online]. Available: https://claude.ai"
# names of journals and proceedings are set in italics
ITALIC = ["Proc. IEEE/CVF WACV", "Proc. IEEE INFOCOM", "Sensors", "Medicine & Science in Sports & Exercise", "Proc. ACM Interact. Mob. Wearable Ubiquitous Technol.", "Proc. IEEE/CVF CVPR", "Proc. 4th Augmented Human Int. Conf.",
          "Personal and Ubiquitous Computing", "Presence: Teleoperators and Virtual Environments", "Psychological Science in the Public Interest",
          "Proc. 25th Int. Joint Conf. Artificial Intelligence (IJCAI)", "Proc. ACM UIST", "Proc. ACM ICMI", "Proc. IEEE CVPR", "Proc. ECCV",
          "Int. J. Computer Vision", "Machine Intelligence Research", "IEEE Trans. Image Processing", "Pattern Recognition", "Psychometrika",
          "Proc. ACM CHI", "Proc. ACM INTERCHI"]
cited = []


def cite(text):
    """[@key] or [@a,b] -> [1], [2], numbered in order of first use."""
    def number(m):
        out = []
        for k in m[1].split(","):
            if k not in cited:
                cited.append(k)
            out.append(f"[{cited.index(k) + 1}]")
        return ", ".join(out)
    return re.sub(r"\[@([\w,]+)\]", number, text)


doc = docx.Document()
normal = doc.styles["Normal"]
normal.font.name, normal.font.size = "Times New Roman", Pt(10)
normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
normal.paragraph_format.space_after = Pt(0)
normal.paragraph_format.line_spacing = 0.95
for name, size, before in (("Heading 1", 10, 10), ("Heading 2", 10, 6)):
    st = doc.styles[name]
    st.font.name, st.font.size, st.font.bold = "Times New Roman", Pt(size), False
    st.font.small_caps = name == "Heading 1"
    st.font.italic, st.font.color.rgb = name == "Heading 2", RGBColor(0, 0, 0)
    st.element.rPr.rFonts.set(qn("w:asciiTheme"), "")
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        st.element.rPr.rFonts.attrib.pop(qn(a), None)
    st.paragraph_format.space_before, st.paragraph_format.space_after = Pt(before), Pt(3)
    st.paragraph_format.keep_with_next = True


def runs(par, text, size=None):
    """**bold**, _italic_ and {{yellow note}}."""
    for part in re.split(r"(\*\*.+?\*\*|\{\{.+?\}\}|(?<!\w)_[^_]+_(?!\w))", cite(text)):
        if not part:
            continue
        r = par.add_run(part)
        if part.startswith("**"):
            r.text, r.bold = part[2:-2], True
        elif part.startswith("{{"):
            r.text, r.font.highlight_color = "[" + part[2:-2] + "]", WD_COLOR_INDEX.YELLOW
        elif part.startswith("_") and part.endswith("_"):
            r.text, r.italic = part[1:-1], True
        if size:
            r.font.size = Pt(size)
    return par


def p(text, indent=True):
    par = runs(doc.add_paragraph(), text)
    par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    par.paragraph_format.first_line_indent = Pt(14.4 if indent else 0)
    par.paragraph_format.space_after = Pt(3)
    return par


def front(par):
    """Abstract and keywords: 9 pt bold, justified."""
    par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    par.paragraph_format.first_line_indent, par.paragraph_format.space_after = Pt(13.6), Pt(6)
    for run in par.runs:
        run.font.size, run.bold = Pt(9), True


def h1(text):
    doc.add_heading(text, 1).alignment = WD_ALIGN_PARAGRAPH.CENTER


def h2(text):
    doc.add_heading(text, 2)


def caption(text, above=False):
    par = runs(doc.add_paragraph(), text, 8)
    if above:                                             # table heads are centred small capitals
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in par.runs:
            run.font.small_caps = True
    par.paragraph_format.space_before = Pt(6 if above else 2)
    par.paragraph_format.space_after = Pt(3 if above else 8)
    par.paragraph_format.keep_with_next = above


def figure(name, text):
    par = doc.add_paragraph()
    par.paragraph_format.space_before = Pt(6)
    par.paragraph_format.keep_with_next = True
    par.add_run().add_picture(str(IMAGES / name), width=Inches(COL))
    caption(text)


def table(title, rows, widths):
    caption(title, above=True)
    t = doc.add_table(rows=0, cols=len(widths))
    t.style, t.autofit, t.alignment = "Table Grid", False, WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(rows):
        r = t.add_row()
        cant = OxmlElement("w:cantSplit")
        r._tr.get_or_add_trPr().append(cant)
        for cell, text, w in zip(r.cells, row, widths):
            cell.width = Inches(w)
            runs(cell.paragraphs[0], f"**{text}**" if i == 0 else text, 8)
            cell.paragraphs[0].paragraph_format.keep_with_next = i < len(rows) - 1
    doc.add_paragraph().paragraph_format.line_spacing = 0.7


def columns(section, n):
    cols = section._sectPr.find(qn("w:cols"))
    cols.set(qn("w:num"), str(n))
    cols.set(qn("w:space"), "360")


# ------------------------------------------------------------------ results of the experiment
rows = read_trials()
data = {}
for key, label, _ in MEASURES:
    x = matrix(rows, key)[1] if rows else np.empty((0, 3))
    data[key] = (label, x)
N = len(data["total_time"][1])
DONE = N >= 5


def pval(v):
    return "n/a" if np.isnan(v) else "< .001" if v < .001 else f"= {v:.3f}".replace("0.", ".")


NAMES = dict(zip(CONDITIONS, ("keyboard", "gesture", "adaptive")))
SHORT = dict(selection_time="selection time", total_time="total time", errors="the number of errors", ease="ease of choosing",
             satisfaction="satisfaction", effort="how tiring the control was")


def listed(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def describe():
    """Sentences that follow directly from the numbers; no interpretation."""
    sig, rest, out = [], [], []
    for key, (_, x) in data.items():
        a = rm_anova(x)
        if np.isnan(a["F"]):                       # same pattern for everybody: the table says so
            continue
        (sig if a["p_gg"] < .05 else rest).append(SHORT[key])
        if a["p_gg"] < .05:
            names, m = [NAMES[c] for c in CONDITIONS], x.mean(0)
            lo, hi = int(m.argmin()), int(m.argmax())
            pairs = [f"{names[i]} and {names[j]}" for i, j, *_, q in pairwise(x) if q < .05]
            out.append(f"For {SHORT[key]}, the mean was lowest with the {names[lo]} version ({m[lo]:.1f}) and highest with the {names[hi]} "
                       f"version ({m[hi]:.1f}). " + (f"Corrected pairwise tests show a difference between {listed(pairs)}."
                                                     if pairs else "No single pair differs after correction."))
    head = f"The three versions differ significantly in {listed(sig)}. " if sig else "None of the measures differs significantly between the versions. "
    if sig and rest:
        head += f"There is no significant difference in {listed(rest)}. "
    return head, out


# ------------------------------------------------------------------ title
sec = doc.sections[0]
sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)
sec.left_margin = sec.right_margin = Pt(44.65)            # margins of the IEEE A4 conference template
sec.top_margin, sec.bottom_margin = Pt(54), Pt(72)
t = doc.add_paragraph()
t.alignment = WD_ALIGN_PARAGRAPH.CENTER
t.paragraph_format.space_after = Pt(8)
t.add_run("FITSYNC: Estimating Fatigue and Dumbbell Weight with One Webcam for Adaptive Strength Training").font.size = Pt(24)
for line, size in (("Ibrahim Hafez Abdelhady, Mohammed Ramadan Gomaa, Ahmed Mohamed Tarek,", 11),
                   ("Kareem Mohamed, Omar Ammar, Omar Khaled, Osama Ahmed", 11),
                   ("October University for Modern Sciences and Arts (MSA)", 10), ("Giza, Egypt", 10)):
    a = doc.add_paragraph()
    a.alignment = WD_ALIGN_PARAGRAPH.CENTER
    name = a.add_run(line)
    name.font.size, name.italic = Pt(size), line.startswith("October")
doc.add_paragraph()
columns(sec, 1)
columns(doc.add_section(WD_SECTION.CONTINUOUS), 2)

# ------------------------------------------------------------------ text
result_line = (f"In a study with {N} people who used keyboard, gesture and adaptive control, " +
               (describe()[0][0].lower() + describe()[0][1:]).strip() if DONE else
               "A study with users is planned and its design is reported.")
par = doc.add_paragraph()
r = par.add_run("Abstract—")
r.bold = r.italic = True
runs(par, "A workout app should notice two things that a trainer sees at once: that you are getting tired, and how heavy the dumbbell in your hand is. "
     "Existing systems need a depth camera, wearable sensors or radio tags for this. FITSYNC tries to do both with the webcam of a laptop. Our first contribution is a "
     "fatigue score that is updated after every repetition. It compares the lifting speed with the person's own first repetitions and adds four weaker signs, among them "
     "a strained face. Our second contribution estimates the weight of the dumbbell. The system reads the number on it, or recognises a dumbbell that was registered "
     "before by its size and colour, using the body as a ruler. If neither works it says that the weight is unknown. Both results change the next set: fewer "
     "repetitions, a longer rest and a lighter weight. On published recordings of real dumbbell curls, the fatigue score separated tired sets from other sets with an "
     "area under the curve of 0.91. On 24 unseen photos with a readable number, the weight was right in 14, wrong in one and left open in nine. " + result_line)
front(par)
par = doc.add_paragraph()
r = par.add_run("Keywords—")
r.bold = r.italic = True
runs(par, "fatigue detection, dumbbell weight, strength training, webcam, context awareness, adaptive interfaces")
front(par)

h1("I. Introduction")
p("Somebody who trains at home decides alone when to stop and which weight to take. Both decisions are easy to get wrong. People continue when they are too tired to "
  "move cleanly, or they pick up the same dumbbell every week. A trainer would look at them for a few seconds and know better.", False)
p("Fitness apps rarely have this information. They count repetitions, but the tenth repetition of a fresh person and the tenth of an exhausted one look the same in a counter. "
  "They also do not know the load, so the user has to type it in. We asked how much of this a normal webcam can find out while the hands are busy with a dumbbell.")
p("FITSYNC is a touchless coach for a laptop. It follows the body, counts repetitions, corrects posture and is controlled with gestures. This paper adds two contributions:")
for item in ("**Fatigue from the webcam.** A score from 0 to 100 after every repetition, based on the loss of lifting speed, range, pauses, steadiness and facial strain. "
             "The screen always names the strongest reason.",
             "**Dumbbell weight from the webcam.** The printed number is read, or the person's own dumbbell is recognised by length and colour. The system "
             "answers \"unknown\" instead of guessing."):
    b = p("• " + item, False)
    b.paragraph_format.left_indent, b.paragraph_format.first_line_indent = Inches(0.2), Inches(-0.12)
p("The two belong together. Slower repetitions mean something different with 5 kg than with 10 kg, and a tired person can only be advised to take a lighter dumbbell if the "
  "system knows the current one.")

h1("II. Related Work")
h2("A. Detecting Fatigue")
p("In strength training, the loss of movement speed during a set is an accepted sign of fatigue. Sánchez-Medina and González-Badillo [@velocity] measured it with a "
  "position sensor on the bar and found high correlations with other mechanical and metabolic measures. Elshafei and Shihab [@elshafei] used a wrist sensor during dumbbell curls. They report that "
  "tired people move more slowly, and their neural network reached 88 % accuracy for people it had not seen.", False)
p("The work closest to our first contribution is by Yamada and Kondo [@yamada]. They estimate perceived fatigue without contact, from the skeleton of an Azure Kinect depth camera. Ten "
  "young adults repeated one simple whole-body movement for up to three minutes and rated their fatigue every 30 s. A random forest reached 86 % accuracy for three levels. "
  "The analysis was done afterwards and no equipment was used.")
h2("B. Recognising the Equipment")
p("The closest system for our second contribution is DEEM by Liu et al. [@deem]. It combines a Kinect camera with radio-frequency identification (RFID) in a gym and recognises "
  "exercises, users and the objects they hold. The authors report 95 % matching accuracy and 94 % for the exercises. RFID needs tags and a reader, which a gym can install. At home this is unlikely.", False)
p("Camera-only detectors such as YOLO [@yolo] can find a dumbbell, but a box around it says nothing about its weight. We searched for work that reads the weight "
  "of a dumbbell with a camera alone and found none. That does not prove that none exists.")
h2("C. Feedback and Context")
p("Pose Trainer [@chen] and AIFit [@aifit] analyse exercise videos and explain mistakes. They do not deal with fatigue or load. For the interface we follow Dey [@dey], who describes context as "
  "information that characterises a situation, and use it as a test: a signal is worth sensing only if something changes for the user. Barrett et al. [@barrett] warn that a face does not "
  "reliably show an emotion. A strained face is therefore only a weak sign in our score.", False)
h2("D. Comparison")
p("Table I compares FITSYNC with the two closest systems. The results in the last row come from different tasks and data and must not be ranked.", False)
table("TABLE I. FITSYNC and the Closest Systems", [
    ["", "Yamada and Kondo [@yamada]", "DEEM [@deem]", "FITSYNC"],
    ["Sensor", "Depth camera", "Kinect and RFID", "Laptop webcam"],
    ["Fatigue", "3 levels, offline", "Not in the abstract", "Score after each repetition"],
    ["Object in hand", "None used", "Yes, with RFID", "Dumbbell and its weight, no tag"],
    ["Reaction", "None", "Not in the abstract", "Rest, repetitions, lighter weight"],
    ["Reported result", "86 % accuracy", "95 % matching, 94 % exercise", "AUC 0.91 (wrist data); 14 of 24 weights"]],
      [0.66, 0.84, 0.86, 1.0])

h1("III. System Overview")
p("FITSYNC consists of separate programs that exchange messages over a local socket (Fig. 1). One vision service owns the camera. The hub keeps the state of the workout and decides "
  "what the windows show. Body, hand and face landmarks come from MediaPipe [@mediapipe,blaze]. Joint angles drive a repetition counter for squats, presses, deadlifts and curls, "
  "and the $1 recogniser [@dollar1] checks the shape of the movement.", False)
figure("paper_architecture.png", "Fig. 1. Programs and the information they exchange. Only the vision service uses the camera.")
p("Dumbbells are found by a small YOLOv8 model that we fine-tuned on about 1,750 images, among them the dumbbell class of ImageNet [@imagenet]. Boxes were drawn automatically by Grounding DINO [@dino]. "
  "A tracker keeps the identity of each dumbbell when it is hidden for a moment. A face matcher [@yunet,sface] loads the profile of the person. Unity shows a 3D coach on a printed marker "
  "[@aruco]. The user can choose by pointing with the index finger and turn the coach with a pinch. On public photos of hands [@hagrid], pointing was recognised in 51 of 53, the pinch in 52 of 57 and two fingers, the sign for the next item, in 84 of 91 "
  "photos in which a hand was found. Gaze moves the correction to the part of the picture the user looks at. These parts support the coach and are not the topic of this paper.")

h1("IV. Contribution 1: Is the Person Tired?")
h2("A. Signs")
p("We looked for signs that a webcam can see from two metres. Sweat and wet clothes were our first idea, but we rejected them. Light, the colour of the shirt and a warm room change them more than "
  "fatigue does. Table II shows the five signs we use. Each one is compared with the first three repetitions of the same person, exercise and weight, because a slow lifter is not a tired lifter. In very short sets two repetitions are used.", False)
table("TABLE II. Signs of Fatigue", [
    ["Sign", "Counts from", "Counts fully at", "Weight"],
    ["Lifting speed lost", "10 %", "40 %", "0.80"],
    ["Range of motion lost", "6 %", "25 %", "0.50"],
    ["Longer pauses", "0.5 s", "2.0 s", "0.30"],
    ["Less steady movement", "40 %", "150 %", "0.30"],
    ["Strained face", "30 % of pictures", "80 %", "0.30"]], [1.2, 0.85, 0.8, 0.5])
h2("B. Score")
p("Every sign is scaled to a strength _s_ between 0 and 1 and has a weight _w_. The signs are combined like independent pieces of evidence: score = 100 (1 − Π(1 − _w s_)). One strong sign is enough "
  "for a high score, and several weak signs add up. A strained face alone reaches 30 points at most, so effort is not mistaken for fatigue. From 35 points the state is called tiring, from 65 exhausted. "
  "We took the limits from the literature and from our own judgement before calculating any score on the test data.", False)
h2("C. What the User Sees")
p("The score is shown beside the repetition counter together with its main reason, for example \"53 % slower\" (Fig. 2). At 65 points a message appears and is spoken: \"You look tired.\" The person "
  "can finish the set or rest at once with a thumbs-up. The app never stops a set by itself. Afterwards the rest is 30 s longer, the next set is two repetitions shorter (one in very short sets) and, if the weight is known, "
  "a dumbbell that is about 20 % lighter is suggested.", False)
figure("paper_tired.png", "Fig. 2. Workout screen with fatigue score, dumbbell weight and message. Generated test data.")

h1("V. Contribution 2: How Heavy Is the Dumbbell?")
p("A picture contains no mass. Two dumbbells of the same size can have different weights, so a general formula from size to kilograms would often be wrong. We use two kinds of evidence instead.", False)
h2("A. Reading the Number")
p("The detected dumbbell is cut out and passed to an open text recogniser [@rapidocr]. A dumbbell is rarely held upright, so the cut-out is read in four rotations and two sizes. The preview is mirrored for "
  "the user and has to be turned back first. A result is accepted only if it is a weight that is sold. A number with a unit, such as \"5 kg\" or \"20 lb\", counts more than a bare number. In live video the same "
  "answer must appear three times within twelve looks.", False)
h2("B. Recognising One's Own Dumbbells")
p("Many dumbbells have no visible number, or a hand covers it. The user can therefore register their own set once. FITSYNC stores the weight, length and colour of each dumbbell. The length needs a ruler, "
  "and we use the body: MediaPipe gives the same joints in pixels and in metres, and the ratio converts the dumbbell's length into centimetres at any distance. A dumbbell is accepted if length and colour both fit. "
  "If two registered dumbbells fit equally well, the answer stays open.", False)
h2("C. When the Answer Is Unknown")
p("A wrong weight would lead to wrong advice, so \"unknown\" is a normal answer. The screen then asks the user to show the number from about 50 cm, and the arrow keys correct the value by hand. The screen "
  "also says whether a weight was read, recognised or entered.", False)

h1("VI. Evaluation")
h2("A. Fatigue")
p("We used the public recordings of dumbbell curls by Elshafei and Shihab [@dataset]. A sensor on the wrist measured the movement, and every set is marked as fatigued or not. The published file lists ten "
  "participants, but we found that it contains only four different recordings; the other six are copies of them. We used each recording once. This left 19 marked sets with 267 repetitions, five of them fatigued.", False)
p("The mean score was 35 for fatigued sets and 11 for the others. The area under the ROC curve is 0.91, which means that a random fatigued set gets a higher score than a random other set in 91 % of "
  "the pairs. At the end of the set, four of the five fatigued sets were above our limit of 35, and so were three of the 14 others (Fig. 3). The highest dot among the other sets is a marked piece of only two repetitions.")
figure("paper_fatigue.png", "Fig. 3. Mean fatigue score of every set in the four recordings. Each dot is one set.")
p("This test has two limits. Four recordings are very few. They also come from a wrist sensor, so the test checks the score itself and not the way the webcam measures speed. For the camera part we only have generated "
  "skeletons with noise: in 32 steady sets the score never reached 35, and in 32 sets that became slower it always passed 65.")
h2("B. Dumbbell Weight")
p("We took 320 photos of dumbbells from ImageNet [@imagenet] at random and wrote down by eye which ones show the readable weight of a single dumbbell, before the reader was run. The first 160 were used to improve the method, "
  "the other 160 only for the final test (Table III).", False)
table("TABLE III. Reading the Weight in 160 Unseen Photos", [
    ["Photos", "Right", "Wrong", "Unknown"],
    ["Readable number (24)", "14", "1", "9"],
    ["No single readable weight (136)", "-", "5", "131"]], [1.6, 0.55, 0.55, 0.65])
p("When the system answered on a readable dumbbell, it was right in 14 of 15 cases. Most unknown cases were numbers moulded into the metal without another colour. In the complete program, three of the test photos were shown as shaking video. "
  "The number was read correctly in all three, after 3 to 11 s. Recognition by size and colour worked in all 12 generated scenes at four distances. It has not been measured with real dumbbells yet.")
h2("C. The Complete System")
p("With all parts running, the system processes about 30 pictures per second from the webcam of our laptop. The dumbbell detector found a dumbbell in 72 of 88 photos from Open Images [@openimages] that people had labelled. "
  "Its recall over all single boxes is only 0.33, mainly in photos of full racks. Face matching was correct for 573 of 576 pictures of a public benchmark [@lfw].", False)
h2("D. User Study" if DONE else "D. Planned User Study")
if DONE:
    p(f"{N} people used three versions of the system: **keyboard**, where they walked to the laptop for each choice; **gesture**, with adaptation "
      "switched off; and **adaptive**. Everybody tried all three, in a balanced order. The task was always the same: choose the bodyweight squat, do five repetitions and reach the summary screen. "
      "We recorded times and errors, and the participants rated ease, satisfaction and how tiring the control was, from 1 to 5. "
      "The results were analysed with a repeated-measures ANOVA with the Greenhouse-Geisser correction [@gg].", False)
    table(f"TABLE IV. Means (Standard Deviations), N = {N}",
          [["Measure"] + [NAMES[c].capitalize() for c in CONDITIONS]] +
          [[label] + [f"{m:.1f} ({d:.1f})" for m, d in zip(x.mean(0), x.std(0, ddof=1))] for label, x in data.values()],
          [1.1, 0.72, 0.72, 0.72])
    out = []
    for label, x in data.values():
        a = rm_anova(x)
        if np.isnan(a["F"]):
            out.append([label, "cannot be calculated", "", ""])
        else:
            out.append([label, f"F({a['df1']}, {a['df2']}) = {a['F']:.2f}", pval(a["p_gg"]).replace("= ", ""), f"{a['eta']:.2f}"])
    table("TABLE V. Repeated-Measures ANOVA (Corrected p)", [["Measure", "F", "p", "Partial eta²"]] + out, [1.05, 1.0, 0.65, 0.55])
    head, sentences = describe()
    p(head + " ".join(sentences), False)
else:
    p("Two studies with users should follow. In the first, five people will use keyboard, gesture and adaptive control in a different order. Times, errors and ratings will be compared with a repeated-measures ANOVA with the "
      "Greenhouse-Geisser correction [@gg]. The software for it is ready. In the second, people will rate their exertion after every set, and we will compare the ratings with the score from the webcam. "
      "Participants will sign a consent form and appear only under a code.", False)

h1("VII. Discussion")
p("**What we add.** Compared with Yamada and Kondo [@yamada], FITSYNC needs no depth camera, is made for strength exercises with weights, gives a result after each repetition instead of every 30 s, and tells the user what to do. Compared with "
  "DEEM [@deem], it needs no tags or readers and gives the weight in kilograms. As far as we know, the combination is new: the weight decides which baseline is used for fatigue, and fatigue decides which weight is suggested.", False)
p("**What they do better.** Yamada and Kondo tested ten people with their own sensor and ratings. We have not done this yet. An RFID tag also works when the number is hidden or worn off, where our reader fails. For a gym with a fixed "
  "set of dumbbells, tags remain the more reliable choice.")
p("**Honest answers.** Both contributions can be wrong, so the interface shows the reason for the fatigue score and the source of the weight. We consider this as important as the accuracy itself.")
p("**Limits.** Someone may slow down on purpose, and the score would call this fatigue. It needs three repetitions before it can say anything. Small or moulded numbers are often not readable, and adjustable dumbbells "
  "show only the weight of single plates. The score is training guidance and no medical measurement.")

h1("VIII. Conclusion")
p("A webcam can say more about a workout than the number of repetitions. FITSYNC estimates after each repetition how tired a person looks, and it can often tell the weight of the dumbbell without any tag. Both results lead to simple advice: "
  "rest longer, do less, or take a lighter weight. The first tests are promising, but small. The next step is to compare the score with what real people say about their own fatigue.", False)

h1("Acknowledgment")
p("An AI system, Claude [@claude], was used for parts of the software and its figures, for the tests, and to draft the text of all sections of this paper. "
  "The authors are responsible for the content.", False)

h1("References")
for i, k in enumerate(cited, 1):
    par = doc.add_paragraph()
    par.paragraph_format.left_indent, par.paragraph_format.first_line_indent = Inches(0.25), Inches(-0.25)
    par.paragraph_format.space_after = Pt(1)
    par.alignment, text = WD_ALIGN_PARAGRAPH.JUSTIFY, REFS[k]
    name = next((n for n in sorted(ITALIC, key=len, reverse=True) if re.search(r'[",] (in )?' + re.escape(n) + ",", text)), None)
    before, after = text.split(name + ",", 1) if name else (text, "")
    for part, italic in ((f"[{i}]\t{before}", False), (name or "", True), (("," if name else "") + after, False)):
        run = par.add_run(part)
        run.font.size, run.italic = Pt(8), italic
columns(doc.add_section(WD_SECTION.CONTINUOUS), 2)          # balances the two columns of the last page
assert set(cited) <= set(REFS)
doc.core_properties.title = "FITSYNC research paper"
doc.core_properties.author = "FITSYNC team"
OUT.parent.mkdir(exist_ok=True)
doc.save(OUT)
print("written:", OUT, "| with experiment results" if DONE else "| study described as planned")
