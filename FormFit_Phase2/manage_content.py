"""Content manager: create, read, update and delete users and exercises.

A separate window connected to the hub over the socket (press M in FITSYNC).
The exercise list is tied to the current context: it shows which exercises fit
the person, equipment and injury right now, and a new exercise starts with
values that match that context.  Saved changes are live on the next screen.

    python manage_content.py        (the hub must be running)
"""
import argparse
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from config import HUB_HOST, HUB_PORT
from content_store import EQUIPMENT, GOALS, KNEE_LOAD, LANGS, LEVELS, RULE_NAMES, THEMES
from protocol import connect

BG, PANEL, FIELD, FG, MUTED, TEAL, AMBER = ("#0b1220", "#111a2e", "#16213a", "#f0f3f7", "#93a1b8",
                                            "#2dd4bf", "#f0c050")

# key, label, kind, options
USER_FIELDS = [
    ("name", "Name", "text", None), ("lang", "Language", "choice", LANGS), ("level", "Level", "choice", LEVELS),
    ("goal", "Goal", "choice", GOALS), ("theme", "Colour theme", "choice", THEMES),
    ("equipment", "Owns", "checks", ("dumbbell", "kettlebell")), ("limitations", "Injury", "checks", ("knee",)),
    ("voice", "Spoken cues", "bool", None), ("bt_addresses", "Bluetooth addresses", "lines", 2)]
EXERCISE_FIELDS = [
    ("name.en", "Name (English)", "text", None), ("name.ar", "Name (Arabic)", "text", None),
    ("muscles.en", "Muscles (English)", "text", None), ("muscles.ar", "Muscles (Arabic)", "text", None),
    ("equipment", "Equipment", "choice", EQUIPMENT), ("knee_load", "Knee load", "choice", KNEE_LOAD),
    ("rule", "Movement to track", "choice", RULE_NAMES),
    ("tips.en", "Tips (English), one per line", "lines", 3), ("tips.ar", "Tips (Arabic), one per line", "lines", 3)]


def get_path(d, path, default=""):
    for k in path.split("."):
        d = d.get(k, {}) if isinstance(d, dict) else {}
    return d if d != {} else default


def set_path(d, path, value):
    *parents, last = path.split(".")
    for k in parents:
        d = d.setdefault(k, {})
    d[last] = value


class Form(tk.Frame):
    """Builds the input fields from a description and converts them to a dict."""

    def __init__(self, parent, fields):
        super().__init__(parent, bg=PANEL)
        self.fields, self.get, self.set = fields, {}, {}
        for r, (key, label, kind, opt) in enumerate(fields):
            tk.Label(self, text=label, bg=PANEL, fg=MUTED, anchor="w").grid(row=r, column=0, sticky="nw", padx=12, pady=6)
            cell = tk.Frame(self, bg=PANEL)
            cell.grid(row=r, column=1, sticky="ew", padx=12, pady=6)
            getattr(self, "_" + kind)(cell, key, opt)
        self.columnconfigure(1, weight=1)

    def _text(self, cell, key, _):
        v = tk.StringVar()
        tk.Entry(cell, textvariable=v, bg=FIELD, fg=FG, insertbackground=FG, relief="flat",
                 font=("Segoe UI", 11)).pack(fill="x", ipady=4)
        self.get[key], self.set[key] = v.get, lambda x: v.set(x or "")

    def _choice(self, cell, key, options):
        v = tk.StringVar(value=options[0])
        ttk.Combobox(cell, textvariable=v, values=options, state="readonly", width=18).pack(anchor="w")
        self.get[key], self.set[key] = v.get, lambda x: v.set(x or options[0])

    def _checks(self, cell, key, options):
        vs = {o: tk.BooleanVar() for o in options}
        for o, v in vs.items():
            tk.Checkbutton(cell, text=o, variable=v, bg=PANEL, fg=FG, selectcolor=FIELD, activebackground=PANEL,
                           activeforeground=FG).pack(side="left")
        self.get[key] = lambda: [o for o, v in vs.items() if v.get()]
        self.set[key] = lambda x: [v.set(o in (x or [])) for o, v in vs.items()]

    def _bool(self, cell, key, _):
        v = tk.BooleanVar(value=True)
        tk.Checkbutton(cell, variable=v, bg=PANEL, selectcolor=FIELD, fg=FG, activebackground=PANEL).pack(anchor="w")
        self.get[key], self.set[key] = v.get, lambda x: v.set(x is not False)

    def _lines(self, cell, key, height):
        t = tk.Text(cell, height=height, width=40, bg=FIELD, fg=FG, insertbackground=FG, relief="flat",
                    font=("Segoe UI", 11))
        t.pack(fill="x")

        def put(x):
            t.delete("1.0", "end")
            t.insert("1.0", "\n".join(x or []))
        self.get[key], self.set[key] = lambda: t.get("1.0", "end").strip().splitlines(), put

    def load(self, row):
        for key, *_ in self.fields:
            self.set[key](get_path(row, key, None))

    def data(self):
        out = {}
        for key, *_ in self.fields:
            set_path(out, key, self.get[key]())
        return out


class Tab(tk.Frame):
    def __init__(self, parent, app, entity, fields, columns):
        super().__init__(parent, bg=BG)
        self.app, self.entity, self.columns = app, entity, columns
        self.rows, self.current = {}, None
        left = tk.Frame(self, bg=BG)
        left.pack(side="left", fill="both", expand=True, padx=(12, 6), pady=12)
        if entity == "exercise":
            self.only = tk.BooleanVar(value=False)
            tk.Checkbutton(left, text="Only show exercises that fit the current context", variable=self.only,
                           command=self.refresh, bg=BG, fg=FG, selectcolor=FIELD, activebackground=BG,
                           activeforeground=FG).pack(anchor="w", pady=(0, 6))
        self.tree = ttk.Treeview(left, columns=[c[0] for c in columns], show="headings", selectmode="browse")
        for key, title, width in columns:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        self.tree.tag_configure("no", foreground=AMBER)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select)
        right = tk.Frame(self, bg=PANEL)
        right.pack(side="right", fill="y", padx=(6, 12), pady=12)
        self.title = tk.Label(right, bg=PANEL, fg=TEAL, font=("Segoe UI", 13, "bold"), anchor="w")
        self.title.pack(fill="x", padx=12, pady=(12, 0))
        self.form = Form(right, fields)
        self.form.pack(fill="both", expand=True)
        bar = tk.Frame(right, bg=PANEL)
        bar.pack(fill="x", padx=12, pady=12)
        for label, cmd, color in (("New", self.new, FIELD), ("Save", self.save, TEAL), ("Delete", self.delete, FIELD)):
            tk.Button(bar, text=label, command=cmd, bg=color, fg=BG if color == TEAL else FG, relief="flat",
                      font=("Segoe UI", 11, "bold"), padx=18, pady=6).pack(side="left", padx=(0, 8))
        self.new()

    def new(self):
        """A new exercise is pre-filled from the context, so it fits the person training now."""
        self.current = None
        self.tree.selection_remove(*self.tree.selection())
        self.title.config(text=f"New {self.entity}")
        row = {}
        if self.entity == "exercise":
            ctx = self.app.context
            row = {"equipment": (ctx.get("equipment") or ["none"])[0],
                   "knee_load": "none" if "knee" in ctx.get("limitations", []) else "low"}
        self.form.load(row)

    def select(self, _=None):
        sel = self.tree.selection()
        if sel:
            self.current = sel[0]
            self.title.config(text=f"Edit {self.current}")
            self.form.load(self.rows[self.current])

    def save(self):
        msg = {"op": "update" if self.current else "create", "entity": self.entity, "data": self.form.data()}
        if self.current:
            msg["id"] = self.current
        self.app.send(msg)

    def delete(self):
        if not self.current:
            return self.app.say("Select a row first.", bad=True)
        extra = "\n\nTheir workout history and face data are deleted too." if self.entity == "user" else ""
        name = self.tree.item(self.current)["values"][0]
        if messagebox.askyesno("Delete", f"Delete {name}? This cannot be undone.{extra}", parent=self):
            self.app.send({"op": "delete", "entity": self.entity, "id": self.current})

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for key, row in self.rows.items():
            if self.entity == "exercise" and self.only.get() and not row.get("fits"):
                continue
            vals = [", ".join(v) or "-" if isinstance(v := get_path(row, c[0]), list) else v for c in self.columns]
            self.tree.insert("", "end", iid=key, values=vals, tags=() if row.get("fits", True) else ("no",))
        if self.current in self.tree.get_children():
            self.tree.selection_set(self.current)
        elif self.current:
            self.new()


class Manager(tk.Tk):
    def __init__(self, host, port):
        super().__init__()
        self.title("FITSYNC content manager")
        self.geometry("1180x720")
        self.configure(bg=BG)
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG, rowheight=30,
                     font=("Segoe UI", 11), borderwidth=0)
        st.configure("Treeview.Heading", background=FIELD, foreground=MUTED, font=("Segoe UI", 10, "bold"), relief="flat")
        st.map("Treeview", background=[("selected", "#0f5f5a")], foreground=[("selected", FG)])
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", background=FIELD, foreground=FG, padding=(18, 8), font=("Segoe UI", 11))
        st.map("TNotebook.Tab", background=[("selected", "#0f5f5a")])
        self.context, self.inbox = {}, queue.Queue()
        self.banner = tk.Label(self, bg=BG, fg=FG, anchor="w", font=("Segoe UI", 11), justify="left")
        self.banner.pack(fill="x", padx=14, pady=(12, 4))
        book = ttk.Notebook(self)
        book.pack(fill="both", expand=True, padx=8)
        self.tabs = {
            "exercise": Tab(book, self, "exercise", EXERCISE_FIELDS,
                            [("name.en", "Exercise", 170), ("equipment", "Equipment", 90), ("knee_load", "Knee load", 80),
                             ("reason", "In this context", 230)]),
            "user": Tab(book, self, "user", USER_FIELDS,
                        [("name", "Name", 170), ("level", "Level", 100), ("goal", "Goal", 100), ("lang", "Lang", 50),
                         ("equipment", "Owns", 110), ("limitations", "Injury", 70)])}
        book.add(self.tabs["exercise"], text="Exercises")
        book.add(self.tabs["user"], text="Users")
        self.status = tk.Label(self, bg=BG, fg=MUTED, anchor="w", font=("Segoe UI", 11))
        self.status.pack(fill="x", padx=14, pady=10)
        self.conn = connect("admin", host, port, retries=10, verbose=False)
        threading.Thread(target=self.listen, daemon=True).start()
        self.reload()
        self.after(100, self.poll)
        self.after(3000, self.auto)

    def listen(self):
        for m in self.conn.messages():
            self.inbox.put(m)
        self.inbox.put({"type": "lost"})

    def send(self, msg):
        if not self.conn.send({"type": "crud", **msg}):
            self.say("FITSYNC is closed. Start it and open this window again.", bad=True)

    def reload(self):
        for e in ("user", "exercise"):
            self.send({"op": "read", "entity": e})

    def auto(self):
        """The context changes while somebody trains, so the list follows it."""
        self.send({"op": "read", "entity": "exercise"})
        self.after(3000, self.auto)

    def say(self, text, bad=False):
        self.status.config(text=text, fg=AMBER if bad else TEAL)

    def poll(self):
        while not self.inbox.empty():
            m = self.inbox.get()
            if m["type"] == "lost":
                self.say("Connection to FITSYNC lost. Changes cannot be saved.", bad=True)
            elif m["type"] == "crud_result":
                self.result(m)
        self.after(100, self.poll)

    def result(self, m):
        tab = self.tabs[m["entity"]]
        if not m["ok"]:
            return self.say(f"Not saved: {m['error']}", bad=True)
        if m["op"] == "read":
            if m.get("context"):
                self.context = c = m["context"]
                self.banner.config(text=f"Current context:  {c['user']}  |  {c['level']}, {c['goal']}  |  equipment: "
                                        f"{', '.join(c['equipment']) or 'none'}  |  injury: "
                                        f"{', '.join(c['limitations']) or 'none'}  |  {c['period']}  |  mood: {c['emotion']}")
            if m["rows"] != tab.rows:
                unsaved = tab.form.data() if tab.rows else None      # do not lose what is being typed
                tab.rows = m["rows"]
                tab.refresh()
                if unsaved and not m.get("after_save"):
                    tab.form.load(unsaved)
            return
        self.say({"create": "Created", "update": "Saved", "delete": "Deleted"}[m["op"]] + f" {m['id']}. It is live now.")
        tab.current = None if m["op"] == "delete" else m["id"]
        tab.title.config(text=f"Edit {m['id']}" if tab.current else f"New {m['entity']}")
        if m["op"] == "delete":
            tab.new()
        self.reload()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=HUB_HOST)
    ap.add_argument("--port", type=int, default=HUB_PORT)
    a = ap.parse_args()
    try:
        Manager(a.host, a.port).mainloop()
    except ConnectionError:
        tk.Tk().withdraw()
        messagebox.showerror("FITSYNC", "Start FITSYNC first (run_demo.bat or run_real.bat), then press M.")
