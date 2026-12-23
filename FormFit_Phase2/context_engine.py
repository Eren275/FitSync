"""Context engine: decides WHICH content is loaded for the current situation.

Context sources
  * identity      - Bluetooth device -> user profile (name, language, level,
                    goal, equipment, limitations, voice preference)
  * equipment     - equipment confirmed on S03 (seen by YOLO, else from the profile)
  * emotion       - calm / normal / energetic mode from the facial expression
  * gaze          - looking time (see adaptation.py)
  * history       - previous sessions of the identified user (data/history.json)
  * time of day   - system clock
  * activity      - current screen / set state (from the session state machine)
  * movement      - DollarPy label + joint-angle rules of the last repetition
  * tracking      - body visibility reported by the vision service
Every decision appends a short reason to ``fired`` so the GUI and the report
can show why the content changed.
"""
import json
import datetime as dt
from pathlib import Path

from config import DATA_DIR, REPS_PER_SET
from content_store import equipment_matches, write_json

GUEST = {
    "id": None, "name": "Guest", "lang": "en", "level": "beginner",
    "goal": "general", "equipment": [], "limitations": [], "voice": True,
    "theme": "neutral",          # neutral | male | female (colour accent only, user's choice)
}

REPS_BY_LEVEL = {"beginner": 8, "intermediate": 10, "advanced": 12}
REST_BY_GOAL = {"strength": 90, "hypertrophy": 60, "general": 45}
SETS_BY_GOAL = {"strength": 3, "hypertrophy": 3, "general": 2}


def _load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


class ContextEngine:
    def __init__(self, data_dir=DATA_DIR, clock=None):
        self.data_dir = Path(data_dir)
        self.content = _load(self.data_dir / "content.json", {})
        self.users = _load(self.data_dir / "users.json", {"users": {}})["users"]
        self.history_path = self.data_dir / "history.json"
        self.history = _load(self.history_path, {})
        self.clock = clock or dt.datetime.now

    # ------------------------------------------------------------ identity
    def user_for_address(self, addr):
        addr = (addr or "").upper()
        for uid, u in self.users.items():
            if addr in [a.upper() for a in u.get("bt_addresses", [])]:
                return uid
        return None

    def profile(self, user_id):
        if user_id and user_id in self.users:
            p = dict(GUEST)
            p.update(self.users[user_id])
            p["id"] = user_id
            return p
        return dict(GUEST)

    # ------------------------------------------------------------ helpers
    def t(self, key, lang, **kw):
        item = self.content.get("ui", {}).get(key, {})
        return item.get(lang, item.get("en", key)).format(**kw)

    def ex_name(self, ex_id, lang):
        e = self.content["exercises"][ex_id]["name"]
        return e.get(lang, e["en"])

    def period(self):
        h = self.clock().hour
        return "morning" if h < 12 else ("afternoon" if h < 18 else "evening")

    def last_session(self, user_id):
        runs = self.history.get(user_id or "", [])
        return runs[-1] if runs else None

    # ------------------------------------------------------------ exercises
    def recommend(self, profile, equipment):
        """Return up to three exercises filtered and ranked by context."""
        lang, fired, cards = profile["lang"], [], []
        last = self.last_session(profile["id"])
        recent_ex = None
        if last:
            age_h = (self.clock() - dt.datetime.fromisoformat(last["date"])).total_seconds() / 3600
            if age_h < 48:
                recent_ex = last["exercise"]
        for ex_id, ex in self.content["exercises"].items():
            if not equipment_matches(ex, equipment):
                continue
            score, why = 0.0, []
            if ex["equipment"] != "none":
                score += 2
                why.append({"en": "Uses your dumbbells", "ar": "يستخدم الدمبل"}[lang]
                           if "dumbbell" in equipment else
                           {"en": "Uses your kettlebell", "ar": "يستخدم الكيتل بل"}[lang])
            if "knee" in profile["limitations"]:
                if ex["knee_load"] == "high":
                    continue                        # removed: unsafe for this user
                if ex["knee_load"] == "low":
                    score += 1.5
                    why.append({"en": "Knee friendly", "ar": "مناسب للركبة"}[lang])
            if ex_id == recent_ex:
                score -= 3
                why.append({"en": "Trained recently", "ar": "تم تمرينه مؤخراً"}[lang])
            if profile["level"] == "beginner" and ex["rule"] in ("squat", "press", "curl"):
                score += 0.5
            cards.append({"id": ex_id, "rule": ex["rule"], "name": self.ex_name(ex_id, lang),
                          "muscles": ex["muscles"].get(lang, ex["muscles"]["en"]),
                          "why": why, "score": score})
        cards.sort(key=lambda c: -c["score"])
        if "knee" in profile["limitations"]:
            fired.append("limitation=knee -> high knee-load exercises hidden")
        if recent_ex:
            fired.append(f"history -> {recent_ex} moved down (trained < 48 h ago)")
        fired.append(f"equipment={equipment or ['none']} -> {len(cards)} matching exercises")
        return cards[:3], fired

    # ------------------------------------------------------------ main entry
    def build(self, s):
        """Build the content block for the GUI from the session snapshot ``s``."""
        p = self.profile(s["user_id"])
        lang = p["lang"]
        source = {"face": "Face ID", "bluetooth": "Bluetooth"}.get(s.get("id_source"), "Bluetooth")
        fired = [f"identity={source + ' ' + p['name'] if p['id'] else 'guest (no known device)'}"
                 f" lang={lang} level={p['level']} goal={p['goal']}"]
        c = {"lang": lang, "user": {"id": p["id"], "name": p["name"], "level": p["level"],
                                    "goal": p["goal"], "voice": p["voice"],
                                    "source": source, "theme": p.get("theme", "neutral")}}
        c["greeting"] = (self.t("welcome_known", lang, name=p["name"]) if p["id"]
                         else self.t("welcome_guest", lang))
        c["title"] = self.t("welcome_title", lang)
        per = self.period()
        c["period_note"] = self.content["time_of_day"][per][lang]
        fired.append(f"time={per}")

        equipment = s.get("equipment")
        if equipment is None:
            equipment = list(p["equipment"])
        c["profile_equipment"] = list(p["equipment"])
        c["cards"], f2 = self.recommend(p, equipment)
        fired += f2

        ex_id = s.get("exercise") or (c["cards"][0]["id"] if c["cards"] else None)
        if ex_id in self.content["exercises"]:
            ex = self.content["exercises"][ex_id]
            c["exercise"] = {"id": ex_id, "name": self.ex_name(ex_id, lang),
                             "name_en": ex["name"]["en"],
                             "muscles": ex["muscles"].get(lang, ex["muscles"]["en"]),
                             "tips": ex["tips"].get(lang, ex["tips"]["en"]),
                             "view": ex["view"].get(lang, ex["view"]["en"]),
                             "rule": ex["rule"]}
        c["target_reps"] = REPS_PER_SET or REPS_BY_LEVEL[p["level"]]
        fewer, least = (2, 4) if c["target_reps"] >= 6 else (1, 1)      # short sets lose one repetition
        c["default_sets"] = SETS_BY_GOAL[p["goal"]]
        rest = REST_BY_GOAL[p["goal"]] + (15 if p["level"] == "beginner" else 0) \
            + (15 if per == "evening" else 0)
        mode = s.get("plan_mode", "normal")
        if mode == "calm":
            c["target_reps"] = max(least, c["target_reps"] - fewer)
            rest += 20
            fired.append(f"expression=strained -> {fewer} reps fewer, 20 s more rest")
        elif mode == "energetic" and REPS_PER_SET:
            fired.append(f"expression=happy -> set length stays at the chosen {REPS_PER_SET} reps")
        elif mode == "energetic":
            c["target_reps"] += 2
            fired.append("expression=happy -> 2 extra reps")
        c["plan_mode"] = mode
        # contribution 1 + 2: tired -> easier next set, and a lighter weight when the weight is known
        tired, weight = s.get("fatigue"), s.get("weight")
        if tired == "exhausted":
            if mode != "calm":                  # both signs together are not counted twice
                c["target_reps"] = max(least, c["target_reps"] - fewer)
            rest += 10 if mode == "calm" else 30
            fired.append(f"fatigue=exhausted -> {fewer} reps fewer, 30 s more rest")
        elif tired == "tiring" and mode != "calm":
            rest += 15
            fired.append("fatigue=tiring -> 15 s more rest")
        if weight:
            fired.append(f"weight={weight['label']} ({weight['source']})")
        if tired:
            c["fatigue_note"] = self.t("fatigue_" + tired, lang)
            if tired == "exhausted" and weight and weight["kg"] > 1:
                lighter = max(1, round(weight["kg"] * 0.8 * 2) / 2)
                c["fatigue_note"] += " " + self.t("lighter", lang, kg=f"{lighter:g}")
        c["tired_title"], c["tired_action"] = self.t("tired_title", lang), self.t("tired_action", lang)
        if s.get("fixed_reps"):                 # experiment: same task for everybody
            c["target_reps"], c["default_sets"] = s["fixed_reps"], 1
        ui_mode = s.get("emotion_mode", "normal")
        c["ui_mode"] = ui_mode
        if ui_mode != "normal":
            c["mood_note"] = self.t("mood_" + ui_mode, lang)
        c["rest_seconds"] = rest
        fired.append(f"level/goal -> {c['target_reps']} reps, rest {rest}s")

        last = self.last_session(p["id"])
        if last and last.get("main_cue"):
            cue = self.content["cues"][last["main_cue"]][lang]["detail"]
            c["carry_over"] = ({"en": "Last time: ", "ar": "المرة السابقة: "}[lang]) + cue
            fired.append(f"history -> carry over cue '{last['main_cue']}'")

        # movement feedback: one cue at a time, wording by level
        cue_id = s.get("cue")
        if cue_id:
            form = "detail" if p["level"] == "beginner" else "short"
            c["cue_text"] = self.content["cues"][cue_id][lang][form]
            c["cue_text_en"] = self.content["cues"][cue_id]["en"][form]
            fired.append(f"movement cue={cue_id} ({form} wording)")
        if s.get("main_cue"):
            c["main_cue_text"] = self.content["cues"][s["main_cue"]][lang]["detail"]
        c["good_form"] = self.t("good_form", lang)
        c["recovery"] = self.t("recovery", lang)
        c["paused"] = self.t("paused", lang)
        c["rest_title"] = self.t("rest", lang)
        c["done_title"] = self.t("done", lang)
        if s.get("other_user"):
            other = self.profile(s["other_user"])["name"]
            c["other_user_note"] = f"{other} is nearby - session stays with {p['name']}"
            fired.append("second Bluetooth user -> no silent switch")
        c["fired"] = fired
        return c

    # ------------------------------------------------------------ history
    def save_session(self, user_id, summary):
        if not user_id:
            return False                    # guests are not stored
        self.history.setdefault(user_id, []).append(summary)
        write_json(self.history_path, self.history)
        return True
