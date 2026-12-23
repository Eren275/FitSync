"""CRUD for the context content: users (profiles) and exercises.

The hub owns the files.  The manager window (manage_content.py) sends
{"type": "crud", "op": ..., "entity": ..., ...} over the socket and the hub answers
with "crud_result".  Every change is validated, written atomically and used by
the context engine straight away, so the next screen already shows it.
"""
import copy
import json
import os
import re

LEVELS = ("beginner", "intermediate", "advanced")
GOALS = ("general", "strength", "hypertrophy")
LANGS = ("en", "ar")
THEMES = ("neutral", "male", "female")
EQUIPMENT = ("none", "dumbbell", "kettlebell")
KNEE_LOAD = ("none", "low", "high")
RULE_NAMES = ("squat", "box_squat", "hinge", "press", "curl")
RULE_TEMPLATES = {"squat": ["squat_good", "squat_knees_in"], "box_squat": ["squat_good", "squat_knees_in"],
                  "hinge": ["romanian_deadlift"], "press": ["shoulder_press"], "curl": ["bicep_curl"]}
ADDRESS = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")


class ContentError(ValueError):
    """A problem the person can fix; the message is shown in the manager."""


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _choice(d, key, allowed, default):
    v = d.get(key, default)
    if v not in allowed:
        raise ContentError(f"{key} must be one of: {', '.join(allowed)}")
    return v


def _bilingual(d, key, required=True):
    v = d.get(key) or {}
    en = str(v.get("en", "")).strip()
    if required and not en:
        raise ContentError(f"{key} in English is required")
    return {"en": en, "ar": str(v.get("ar", "")).strip() or en}


def clean_user(d, others):
    name = str(d.get("name", "")).strip()
    if not name:
        raise ContentError("name is required")
    addrs = [a.strip().upper() for a in d.get("bt_addresses", []) if a.strip()]
    for a in addrs:
        if not ADDRESS.match(a):
            raise ContentError(f"'{a}' is not a Bluetooth address (AA:BB:CC:DD:EE:FF)")
        for uid, u in others.items():
            if a in [x.upper() for x in u.get("bt_addresses", [])]:
                raise ContentError(f"address {a} already belongs to {u['name']} ({uid})")
    equipment = [e for e in d.get("equipment", []) if e != "none"]
    if set(equipment) - set(EQUIPMENT):
        raise ContentError("unknown equipment")
    return {"name": name, "bt_addresses": addrs, "lang": _choice(d, "lang", LANGS, "en"),
            "level": _choice(d, "level", LEVELS, "beginner"), "goal": _choice(d, "goal", GOALS, "general"),
            "equipment": equipment, "limitations": [x for x in d.get("limitations", []) if x == "knee"],
            "voice": bool(d.get("voice", True)), "theme": _choice(d, "theme", THEMES, "neutral")}


def clean_exercise(d):
    tips = d.get("tips") or {}
    en = [t.strip() for t in tips.get("en", []) if t.strip()][:3]
    ar = [t.strip() for t in tips.get("ar", []) if t.strip()][:3]
    if not en:
        raise ContentError("at least one English tip is required")
    rule = _choice(d, "rule", RULE_NAMES, "squat")
    view = d.get("view") or ({"en": "Turn sideways to the camera", "ar": "قف بشكل جانبي للكاميرا"} if rule == "hinge"
                             else {"en": "Face the camera", "ar": "قف مواجهاً للكاميرا"})
    return {"name": _bilingual(d, "name"), "equipment": _choice(d, "equipment", EQUIPMENT, "none"),
            "muscles": _bilingual(d, "muscles"), "knee_load": _choice(d, "knee_load", KNEE_LOAD, "low"),
            "view": view, "rule": rule, "templates": RULE_TEMPLATES[rule], "tips": {"en": en, "ar": ar or en}}


class ContentStore:
    def __init__(self, engine):
        self.engine = engine

    def _users_file(self):
        return self.engine.data_dir / "users.json"

    def _save_users(self):
        path = self._users_file()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        raw["users"] = self.engine.users
        write_json(path, raw)

    def _save_content(self):
        write_json(self.engine.data_dir / "content.json", self.engine.content)

    def _table(self, entity):
        if entity == "user":
            return self.engine.users
        if entity == "exercise":
            return self.engine.content["exercises"]
        raise ContentError("entity must be user or exercise")

    def _new_id(self, entity, data):
        table = self._table(entity)
        if entity == "user":
            return f"U{max([int(u[1:]) for u in table if u[1:].isdigit()] or [0]) + 1:03d}"
        base = re.sub(r"[^a-z0-9]+", "_", data["name"]["en"].lower()).strip("_") or "exercise"
        uid, i = base, 2
        while uid in table:
            uid, i = f"{base}_{i}", i + 1
        return uid

    # -------------------------------------------------------------- CRUD
    def create(self, entity, data, active=None):
        table = self._table(entity)
        row = clean_user(data, table) if entity == "user" else clean_exercise(data)
        key = self._new_id(entity, row)
        table[key] = row
        self._save(entity)
        return {"id": key, "row": row}

    def read(self, entity, context=None):
        """All rows; with a context (profile + equipment) each exercise says if it fits and why."""
        rows = copy.deepcopy(self._table(entity))
        if entity == "exercise" and context:
            for row in rows.values():
                row["fits"], row["reason"] = fits_context(row, context)
        return {"rows": rows, "context": context}

    def update(self, entity, key, data, active=None):
        table = self._table(entity)
        if key not in table:
            raise ContentError(f"{key} does not exist")
        merged = {**table[key], **data}
        if entity == "user":
            table[key] = clean_user(merged, {k: v for k, v in table.items() if k != key})
        else:
            table[key] = clean_exercise(merged)
        self._save(entity)
        return {"id": key, "row": table[key]}

    def delete(self, entity, key, active=()):
        table = self._table(entity)
        if key not in table:
            raise ContentError(f"{key} does not exist")
        if key in active:
            raise ContentError("this is in use by the current session; finish the workout first")
        if entity == "exercise" and len(table) <= 1:
            raise ContentError("the last exercise cannot be deleted")
        del table[key]
        self._save(entity)
        if entity == "user":                       # also forget personal data
            if self.engine.history.pop(key, None) is not None:
                write_json(self.engine.history_path, self.engine.history)
            from face_service import delete_face
            delete_face(key, self.engine.data_dir / "faces.json")
        return {"id": key}

    def _save(self, entity):
        self._save_users() if entity == "user" else self._save_content()

    def handle(self, msg, context=None, active=()):
        """One socket request -> one answer (never raises for bad input)."""
        op, entity = msg.get("op"), msg.get("entity")
        try:
            if op == "create":
                out = self.create(entity, msg.get("data") or {})
            elif op == "read":
                out = self.read(entity, context)
            elif op == "update":
                out = self.update(entity, msg.get("id"), msg.get("data") or {})
            elif op == "delete":
                out = self.delete(entity, msg.get("id"), active)
            else:
                raise ContentError(f"unknown operation {op}")
            return {"type": "crud_result", "ok": True, "op": op, "entity": entity, **out}
        except ContentError as exc:
            return {"type": "crud_result", "ok": False, "op": op, "entity": entity, "error": str(exc)}


def equipment_matches(exercise, equipment):
    """Kettlebells can replace a dumbbell for two-handed and hinge movements."""
    need = exercise["equipment"]
    return (need == "none" or need in equipment
            or (need == "dumbbell" and "kettlebell" in equipment and exercise["rule"] in ("squat", "hinge")))


def fits_context(exercise, context):
    if not equipment_matches(exercise, context.get("equipment") or []):
        return False, f"needs a {exercise['equipment']}"
    if "knee" in context.get("limitations", []) and exercise["knee_load"] == "high":
        return False, "too much knee load for this user"
    return True, "fits the current context"
