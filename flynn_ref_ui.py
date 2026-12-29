"""Local reference profiles. Optional YouTube lookups request only title metadata."""
import json
import queue
import re
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler

from flynn_reference import analyze_wav, parse_label
from flynn_ui import button

BG, PANEL, FIELD = "#10141D", "#1A2130", "#111926"
TEXT, DIM, MINT = "#F0F3FC", "#A6B2C9", "#73E0C1"
FACE = "Segoe UI"
KEYS = "C C# D D# E F F# G G# A A# B".split()
TAGS = "Piano Keys Guitar Strings Pad Pluck Bell Lead Drums 808 Bass".split()


def _video_id(text):
    try:
        p = urlsplit(text.strip() if "://" in text else "https://" + text.strip())
        if p.scheme not in ("http", "https") or p.username or p.password or p.port:
            return None
        bits = p.path.strip("/").split("/")
        if p.hostname in ("youtu.be", "www.youtu.be") and len(bits) == 1:
            value = bits[0]
        elif p.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
            if bits == ["watch"]:
                value = parse_qs(p.query).get("v", [""])[0]
            elif len(bits) == 2 and bits[0] in ("shorts", "live", "embed"):
                value = bits[1]
            else:
                return None
        else:
            return None
        return value if re.fullmatch(r"[\w-]{11}", value, re.ASCII) else None
    except ValueError:
        return None


def _identity(text):
    video = _video_id(text)
    return "video:" + video if video else "name:" + " ".join(text.casefold().split())


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _video_title(video):
    if not re.fullmatch(r"[\w-]{11}", video, re.ASCII):
        raise ValueError("Invalid video ID.")
    query = urlencode(dict(url="https://www.youtube.com/watch?v=" + video, format="json"))
    try:
        with build_opener(_NoRedirect()).open("https://www.youtube.com/oembed?" + query, timeout=6) as res:
            if res.headers.get_content_type() != "application/json":
                raise ValueError
            title = json.loads(res.read(65536))["title"]
            if not isinstance(title, str) or not title.strip():
                raise ValueError
            return title.strip()[:300]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError("Could not get the title. Enter traits or choose a local WAV.") from exc


def _read(path):
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or any(
            not isinstance(p, dict) or not isinstance(p.get("name"), str)
            or not isinstance(p.get("title", ""), str)
            or not isinstance(p.get("instruments", []), list)
            for p in data.values()):
        raise ValueError("Invalid reference profile data.")
    return data


def _save(path, profiles):
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            json.dump(profiles, f, indent=2, ensure_ascii=False)
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


class _Reference:
    def __init__(self, app):
        self.app = app
        self.file = Path(app.home) / "reference_profiles.json"
        self.profiles, self.matches, self.title = {}, [], ""
        self.pending, self.results = 0, queue.Queue()
        self.job, self.filter_id = False, None
        self.win = w = tk.Toplevel(app.root)
        w.title("Track reference  •  Flynn Studio AI")
        w.configure(bg=BG)
        w.transient(app.root)
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        width, height = min(920, sw-30), min(610, sh-82)
        w.geometry(f"{width}x{height}+{(sw-width)//2}+{max(10,(sh-height)//2-20)}")
        w.minsize(min(width, 620), min(height, 390))
        w.bind("<Escape>", lambda e: w.destroy())
        self.query, self.key, self.mode, self.tempo = [tk.StringVar(w) for _ in range(4)]
        self.use = [tk.BooleanVar(w) for _ in range(3)]
        self.tags = {tag: tk.BooleanVar(w) for tag in TAGS}

        canvas = tk.Canvas(w, bg=BG, bd=0, highlightthickness=0)
        ybar = ttk.Scrollbar(w, command=canvas.yview)
        xbar = ttk.Scrollbar(w, command=canvas.xview, orient="horizontal")
        canvas.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)
        w.columnconfigure(0, weight=1)
        w.rowconfigure(0, weight=1)
        canvas.grid(row=0, column=0, sticky="nsew")
        body = tk.Frame(canvas, bg=BG, padx=20, pady=15)
        wid = canvas.create_window(0, 0, window=body, anchor="nw")

        def layout(event=None):
            cw, ch = canvas.winfo_width(), canvas.winfo_height()
            bw, bh = max(cw, body.winfo_reqwidth()), max(ch, body.winfo_reqheight())
            canvas.itemconfigure(wid, width=bw, height=bh)
            canvas.configure(scrollregion=(0, 0, bw, bh))
            if bh > ch:
                ybar.grid(row=0, column=1, sticky="ns")
            else:
                ybar.grid_remove()
            if bw > cw:
                xbar.grid(row=1, column=0, sticky="ew")
            else:
                xbar.grid_remove()
        canvas.bind("<Configure>", layout)
        body.bind("<Configure>", layout)
        w.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
               if e.widget != self.listbox and canvas.yview() != (0., 1.) else None)

        def label(parent, text, color=TEXT, size=14, bold=False, **kw):
            return tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w",
                            font=(FACE, -size, "bold" if bold else "normal"), bd=0, **kw)

        label(body, "Track reference", size=23, bold=True).pack(fill="x")
        label(body, "Search saved names, YouTube links or WAVs. Get title contacts YouTube for metadata only.",
              DIM, 13).pack(fill="x", pady=(3, 12))
        top = tk.Frame(body, bg=BG)
        top.pack(fill="x")
        search = ttk.Entry(top, textvariable=self.query, width=12, font=(FACE, -15))
        search.pack(side="left", fill="x", expand=True)
        search.bind("<Return>", self.find)
        for text, cmd in (("Find", self.find), ("Get title", self.lookup), ("Open WAV", self.browse)):
            button(top, text, cmd, size=-14).pack(side="left", padx=(7, 0))
        split = tk.Frame(body, bg=BG)
        split.pack(fill="both", expand=True, pady=(15, 9))
        left, right = [tk.Frame(split, bg=PANEL, padx=14, pady=12) for _ in range(2)]
        split.columnconfigure(0, weight=3)
        split.columnconfigure(1, weight=2)
        split.rowconfigure(0, weight=1)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right.grid(row=0, column=1, sticky="nsew")
        label(left, "Saved references & WAVs", size=15, bold=True).pack(fill="x", pady=(0, 9))
        area = tk.Frame(left, bg=FIELD)
        area.pack(expand=True, fill="both")
        self.listbox = tk.Listbox(area, width=18, height=6, font=(FACE, -14), bg=FIELD, fg=TEXT,
                                  selectbackground="#264C4B", selectforeground=MINT, bd=0,
                                  highlightthickness=0, activestyle="none", exportselection=False)
        bar = ttk.Scrollbar(area, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True, padx=6, pady=5)
        for event in ("<Double-Button-1>", "<Return>"):
            self.listbox.bind(event, self.load)
        button(left, "Load selection", self.load, size=-14).pack(fill="x", pady=(8, 0))
        label(right, "Choose what to match", size=16, bold=True).pack(fill="x", pady=(0, 7))

        def row(index, title):
            line = tk.Frame(right, bg=PANEL)
            line.pack(fill="x", pady=4)
            tk.Checkbutton(line, text=title, variable=self.use[index], bg=PANEL, fg=TEXT,
                           selectcolor=FIELD, activebackground=PANEL, activeforeground=MINT,
                           width=11, anchor="w", bd=0, highlightthickness=0,
                           font=(FACE, -14, "bold")).pack(side="left")
            return line

        line = row(0, "Key")
        for var, choices, width in ((self.key, KEYS, 4), (self.mode, ["", "minor", "major"], 7)):
            box = ttk.Combobox(line, textvariable=var, values=choices, state="readonly",
                               width=width, font=(FACE, -14))
            box.pack(side="left", padx=(7, 0))
            box.bind("<<ComboboxSelected>>", lambda e: self.use[0].set(True))
            box.bind("<MouseWheel>", lambda e: "break")
        line = row(1, "Tempo")
        bpm = ttk.Entry(line, textvariable=self.tempo, width=5, font=(FACE, -14))
        bpm.pack(side="left", padx=7)
        bpm.bind("<KeyRelease>", lambda e: self.use[1].set(bool(self.tempo.get())))
        label(line, "BPM", DIM, 13).pack(side="left")
        for name, factor in (("½", .5), ("×2", 2)):
            button(line, name, lambda n=factor: self.scale(n), size=-13, width=42).pack(side="left", padx=(5, 0))
        row(2, "Instruments")
        tiles = tk.Frame(right, bg=PANEL)
        tiles.pack(fill="x")
        for i, (name, selected) in enumerate(self.tags.items()):
            tiles.columnconfigure(i % 4, weight=1, uniform="cols")
            chip = tk.Checkbutton(tiles, text=name, variable=selected, indicatoron=False, cursor="hand2",
                                  selectcolor="#255C54", bg="#29364A", fg=TEXT, activebackground="#375365",
                                  activeforeground=MINT, font=(FACE, -13), relief="flat", offrelief="flat",
                                  bd=0, pady=5, padx=5, highlightthickness=1, highlightbackground=PANEL,
                                  command=lambda: self.use[2].set(any(x.get() for x in self.tags.values())))
            chip.grid(row=i//4, column=i%4, padx=2, pady=2, sticky="ew")
        self.status = label(body, "", DIM, 14, justify="left", width=1, height=3)
        self.status.pack(fill="x", pady=(0, 7))
        self.status.bind("<Configure>", lambda e: self.status.configure(wraplength=max(100, e.width-3)))
        footer = tk.Frame(body, bg=BG)
        footer.pack(fill="x")
        button(footer, "Save reference", self.save, size=-14).pack(side="left")
        button(footer, "Apply selection", self.apply, True, size=-14).pack(side="right")
        button(footer, "Cancel", w.destroy, size=-14).pack(side="right", padx=10)
        self.say("Try “F minor 144 BPM piano 808”. A title alone cannot determine the music. "
                 "Use a local WAV for estimates or enter the traits yourself.")
        try:
            self.profiles = _read(self.file)
        except (OSError, ValueError):
            self.say("Saved references could not be read. The file will be preserved.", True)
        self.query.trace_add("write", self.changed)
        self.refresh()
        w.after_idle(layout)
        search.focus_set()

    def say(self, text, error=False):
        self.status.configure(text=text, fg="#F8AF9B" if error else DIM)

    def changed(self, *_):
        self.title = ""
        self.pending += 1
        if self.filter_id:
            self.win.after_cancel(self.filter_id)
        self.filter_id = self.win.after(140, self.refresh)

    def refresh(self):
        if self.filter_id:
            self.win.after_cancel(self.filter_id)
            self.filter_id = None
        text = self.query.get().strip()
        terms = text.casefold().split()
        self.listbox.delete(0, "end")
        self.matches = []
        identity = _identity(text)
        for key, item in self.profiles.items():
            title = item.get("title") or item["name"]
            if key == identity or all(t in (title+" "+item["name"]).casefold() for t in terms):
                self.listbox.insert("end", "Saved    " + title)
                self.matches.append(item)
        library = getattr(self.app, "library", None)
        if library and not _video_id(text):
            for p in library.search(text, limit=100):
                self.listbox.insert("end", "WAV      " + p.name + "    ·    " + p.parent.name)
                self.matches.append(p)
        if self.matches:
            self.listbox.selection_set(0)

    def fill(self, data):
        self.key.set(data.get("key") if data.get("key") in KEYS else "")
        self.mode.set(data.get("mode") if data.get("mode") in ("minor", "major") else "")
        self.tempo.set(str(data.get("bpm") or ""))
        for name, flag in self.tags.items():
            flag.set(name in data.get("instruments", []))
        for flag, value in zip(self.use, (self.key.get(), self.tempo.get(), any(x.get() for x in self.tags.values()))):
            flag.set(bool(value))

    def recall(self, item):
        self.query.set(item["name"])
        self.title = item.get("title", "")
        self.fill(item)
        self.say("Loaded saved traits for " + (self.title or item["name"])[:100])

    def find(self, event=None):
        text = self.query.get().strip()
        if not text:
            self.say("Enter a name, musical tags or a YouTube link.", True)
            return
        self.query.set(text)
        profile = self.profiles.get(_identity(text))
        if not profile:
            profile = next((item for item in self.profiles.values()
                            if item.get("title", "").casefold() == text.casefold()), None)
        if profile:
            self.recall(profile)
            return
        data = parse_label(text) if not _video_id(text) else {}
        self.fill(data)
        self.say(data.get("notes", "Choose Get title for video metadata. To estimate sound, attach a local WAV.")
                 + " Select a local match and choose Load selection.")

    def browse(self):
        path = filedialog.askopenfilename(parent=self.win, title="Choose a local reference",
                                          filetypes=[("WAV audio", "*.wav *.wave")])
        if path:
            self.wav(Path(path))

    def load(self, event=None):
        pick = self.listbox.curselection()
        if not pick:
            self.say("Pick a saved reference or WAV from the list.", True)
            return
        obj = self.matches[pick[0]]
        if isinstance(obj, dict):
            self.recall(obj)
        else:
            self.wav(obj)

    def wav(self, path):
        if self.job:
            self.say("Wait for the current lookup to finish.", True)
            return
        if not _video_id(self.query.get()):
            self.query.set(path.stem)
        self.fill({})
        self.start(lambda: (path.name, analyze_wav(path)), "Estimating key and tempo locally…")

    def lookup(self):
        video = _video_id(self.query.get())
        if not video:
            self.say("Paste a YouTube video URL to look up its title.", True)
            return

        def lookup_title():
            title = _video_title(video)
            return title, parse_label(title)
        self.start(lookup_title, "Requesting title metadata from YouTube…", video=True)

    def start(self, work, notice, video=False):
        if self.job:
            self.say("Wait for the current lookup to finish.", True)
            return
        self.pending += 1
        token = self.pending
        self.job = True
        self.say(notice)

        def worker():
            try:
                result = work()
            except Exception as err:
                result = str(err) or "Could not process this reference."
            self.results.put((token, result, video))
        threading.Thread(target=worker, daemon=True).start()
        self.win.after(80, self.poll)

    def poll(self):
        try:
            token, result, video = self.results.get_nowait()
        except queue.Empty:
            if self.job:
                self.win.after(80, self.poll)
            return
        self.job = False
        if token != self.pending:
            return
        if isinstance(result, str):
            self.say(result, True)
            return
        title, data = result
        if video:
            self.title = title
        self.fill(data)
        self.say(title[:80] + "   ·   " + data["notes"])

    def scale(self, factor):
        try:
            next_bpm = round(int(self.tempo.get()) * factor)
            if not 40 <= next_bpm <= 240:
                raise ValueError
            self.tempo.set(str(next_bpm))
            self.use[1].set(True)
        except ValueError:
            self.say("The resulting tempo must be between 40 and 240 BPM.", True)

    def values(self):
        if self.job:
            raise ValueError("Wait for the reference analysis to finish.")
        key = mode = bpm = names = None
        if self.use[0].get():
            key = self.key.get()
            mode = self.mode.get() or None
            if key not in KEYS:
                raise ValueError("Choose a key or uncheck Key.")
        if self.use[1].get():
            try:
                bpm = int(self.tempo.get())
                if not 40 <= bpm <= 240:
                    raise ValueError
            except ValueError:
                raise ValueError("Enter a tempo from 40 to 240 BPM or uncheck Tempo.") from None
        if self.use[2].get():
            names = [name for name, enabled in self.tags.items() if enabled.get()]
            if not names:
                raise ValueError("Select at least one instrument or uncheck Instruments.")
        if not (key or bpm or names):
            raise ValueError("Choose a trait to match.")
        return key, mode, bpm, names

    def save(self):
        name = self.query.get().strip()
        if not name or len(name) > 500:
            self.say("Enter a track name or YouTube link of up to 500 characters.", True)
            return
        try:
            key, mode, bpm, names = self.values()
            profiles = _read(self.file)
            identity = _identity(name)
            if identity in profiles and not messagebox.askyesno(
                    "Update reference", "Replace the saved traits for this reference?", parent=self.win):
                return
            profiles[identity] = dict(name=name, title=self.title, key=key, mode=mode, bpm=bpm,
                                      instruments=names or [])
            _save(self.file, profiles)
        except (OSError, ValueError) as err:
            self.say("Could not save. " + str(err), True)
            return
        self.profiles = profiles
        self.refresh()
        self.say("Saved the selected traits on this PC. Find them again by title or link.")

    def apply(self):
        try:
            self.app.apply_reference(*self.values())
        except ValueError as err:
            self.say(str(err), True)
            return
        self.win.destroy()


def open_reference(app):
    return _Reference(app).win
