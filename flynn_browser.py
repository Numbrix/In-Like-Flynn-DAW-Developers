"""Local sound browser for Flynn Studio AI."""
from functools import lru_cache
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

from flynn_samples import GROUPS, Library, sample_group, sample_info
from flynn_ui import BG, MINT, MUTED, PANEL, TXT, button, card, combo, label

LANES = ("Melody", "Chords", "Drums", "808")
HITS = {36: "Kick", 38: "Snare / clap", 42: "Closed hat", 46: "Open hat", 49: "Crash"}
FILTERS = ("All sounds", "Drums", *GROUPS)
WARN = "#FFBA9C"


class _Browser:
    def __init__(self, app, lane, pitch):
        self.app = app
        self.win = w = tk.Toplevel(app.root, bg=BG)
        w.title("Sound library  •  Flynn Studio AI")
        w.transient(app.root)
        width = min(940, max(600, w.winfo_screenwidth() - 50))
        height = min(650, max(450, w.winfo_screenheight() - 110))
        w.geometry(f"{width}x{height}")
        w.minsize(min(690, width), min(490, height))
        self.library = app.library or Library(())
        self.closed = self.busy = False
        self.timer = self.chunk = None
        self.path = None
        self.paths = []
        self.group_for = lru_cache(maxsize=6000)(sample_group)
        self.query = tk.StringVar(w)
        self.group = tk.StringVar(w, FILTERS[0])
        self.lane = tk.StringVar(w, LANES[lane])
        self.hit = tk.StringVar(w, HITS.get(pitch, HITS[36]))

        outer = tk.Frame(w, bg=BG, padx=16, pady=12)
        outer.pack(fill="both", expand=True)
        head = tk.Frame(outer, bg=BG)
        head.pack(fill="x")
        for text, fn in (("Open WAV…", self.open_file), ("Rescan", self.rescan),
                         ("Add folder", self.add_folder)):
            b = button(head, text, fn, size=9)
            b.pack(side="right", padx=(7, 0))
            if text == "Rescan":
                self.scan_button = b
            elif text == "Add folder":
                self.add_button = b
        label(head, "Sound library", 16, TXT, True).pack(side="left")

        filters = tk.Frame(outer, bg=BG)
        filters.pack(fill="x", pady=(10, 6))
        self.filter_box = combo(filters, self.group, FILTERS, 16, self.refresh)
        self.filter_box.pack(side="right")
        button(filters, "Clear", self.clear, size=9).pack(side="right", padx=7)
        label(filters, "Search", 10, MUTED).pack(side="left", padx=(0, 9))
        self.entry = ttk.Entry(filters, textvariable=self.query)
        self.entry.pack(side="left", fill="x", expand=True)
        self.query.trace_add("write", self.changed)

        meter = tk.Frame(outer, bg=BG)
        meter.pack(fill="x", pady=(0, 6))
        self.count = label(meter, color=MINT, bold=True, anchor="w")
        self.count.pack(side="left")
        self.hint = label(meter, "Double-click a sound to preview", 9, MUTED,
                          anchor="e", width=1)
        self.hint.pack(side="right", fill="x", expand=True)

        foot = tk.Frame(outer, bg=BG)
        foot.pack(side="bottom", fill="x")
        self.apply_button = button(foot, "Use sound", self.apply, True)
        self.apply_button.pack(side="right", padx=(6, 0))
        button(foot, "Cancel", self.close, size=9).pack(side="right")
        label(foot, "Assign to", 10, MUTED).pack(side="left", padx=(0, 8))
        combo(foot, self.lane, LANES, 10, self.route).pack(side="left")
        self.hit_box = combo(foot, self.hit, tuple(HITS.values()), 13)
        self.hit_box.pack(side="left", padx=(7, 0))
        self.route()

        lower = tk.Frame(outer, bg=BG)
        lower.pack(side="bottom", fill="x", pady=(10, 0))
        info = card(lower)
        button(info, "Stop", self.stop, size=9).pack(side="right", padx=(6, 0))
        self.preview_button = button(info, "Preview", self.preview, size=9)
        self.preview_button.pack(side="right", padx=(6, 0))
        meta = tk.Frame(info, bg=PANEL)
        meta.pack(fill="x", expand=True)
        self.name = label(meta, bold=True, anchor="w", width=1)
        self.name.pack(fill="x")
        self.details = label(meta, size=9, color=MUTED, anchor="w", width=1,
                             justify="left")
        self.details.pack(fill="x", pady=(3, 0))
        meta.bind("<Configure>", lambda e: self.details.configure(wraplength=max(80, e.width-4)))

        body = tk.Frame(outer, bg=BG)
        body.pack(fill="both", expand=True)
        self.tree = t = ttk.Treeview(body, columns=("name", "group", "folder"),
                                     show="headings", selectmode="browse", height=4)
        for key, title, size, minimum in (("name", "Sound", 355, 120),
                                          ("group", "Type", 132, 82),
                                          ("folder", "Folder", 310, 100)):
            t.heading(key, text="  " + title, anchor="w")
            t.column(key, width=size, minwidth=minimum, stretch=key != "group")
        scroller = ttk.Scrollbar(body, command=t.yview)
        scroller.pack(side="right", fill="y")
        t.configure(yscrollcommand=scroller.set)
        t.pack(fill="both", expand=True)
        t.bind("<<TreeviewSelect>>", self.selected)
        t.bind("<Double-Button-1>", self.double_click)
        t.bind("<space>", lambda e: self.preview())
        t.bind("<Return>", lambda e: self.apply())
        self.entry.bind("<Down>", self.focus_results)
        w.bind("<Escape>", self.close)
        w.bind("<Control-f>", self.focus_search)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Destroy>", self.disposed, add="+")
        self.refresh()
        self.entry.focus_set()

    def route(self):
        self.hit_box.configure(state="readonly" if self.lane.get() == "Drums" else "disabled")

    def changed(self, *_):
        if self.timer:
            self.win.after_cancel(self.timer)
        self.timer = self.win.after(110, self.refresh)

    def focus_search(self, event=None):
        self.entry.focus_set()
        self.entry.selection_range(0, "end")
        return "break"

    def focus_results(self, event):
        if self.timer:
            self.refresh()
        if self.paths:
            self.tree.focus_set()
            self.tree.focus("0")
            self.tree.selection_set("0")
            self.tree.see("0")
        return "break"

    def clear(self):
        self.query.set("")
        self.group.set(FILTERS[0])
        self.refresh()
        self.focus_search()

    def refresh(self, external=None):
        if self.closed:
            return
        for pending in (self.chunk, self.timer):
            if pending:
                self.win.after_cancel(pending)
        self.chunk = self.timer = None
        self.paths = ([external] if external else
                      self.library.search(self.query.get(), self.group.get()))
        self.tree.delete(*self.tree.get_children())
        self.path = None
        self.apply_button.enable(False)
        self.preview_button.enable(False)
        total, n = len(self.library.paths), len(self.paths)
        errors = len(self.library.errors)
        if not self.busy:
            self.count.configure(text=("Opened WAV" if external else f"{n:,} of {total:,} sounds"))
            self.hint.configure(text=(f"{errors} scan errors  •  {self.library.errors[0]}"
                                      if errors else "Double-click a sound to preview"),
                                fg=WARN if errors else MUTED)
        if n:
            self.populate(0)
            self.tree.selection_set("0")
            self.tree.focus("0")
            self.tree.yview_moveto(0)
        else:
            self.name.configure(text="No matching sounds" if total else "No WAVs indexed")
            self.details.configure(fg=MUTED, text=("Try another term or select All sounds."
                if total else "Add a sample folder or open a single WAV file."))

    def populate(self, first):
        self.chunk = None
        end = min(first + 100, len(self.paths))
        for i in range(first, end):
            path = self.paths[i]
            folder = " / ".join(path.parent.parts[-2:])
            self.tree.insert("", "end", iid=str(i),
                             values=(path.name, self.group_for(path), folder))
        if end < len(self.paths):
            self.chunk = self.win.after(6, self.populate, end)

    def selected(self, event=None):
        selection = self.tree.selection()
        if not selection:
            return
        path = self.paths[int(selection[0])]
        if self.path == path:
            return
        self.path = path
        self.name.configure(text=path.name)
        try:
            info = sample_info(path)
            channels = {1: "Mono", 2: "Stereo"}.get(info.channels, f"{info.channels} channels")
            self.details.configure(fg=MUTED, text=f"{info.duration:.2f} s   •   "
                f"{info.rate/1000:g} kHz   •   {info.bits}-bit {info.format}   •   {channels}")
            self.apply_button.enable(True)
            self.preview_button.enable(True)
        except ValueError as exc:
            self.apply_button.enable(False)
            self.preview_button.enable(False)
            self.error(exc)

    def error(self, exc):
        message = str(exc)
        if self.path:
            message = message.removeprefix(self.path.name + ": ")
        self.details.configure(fg=WARN, text=message[:190])

    def double_click(self, event):
        row = self.tree.identify_row(event.y)
        if row and self.tree.identify_region(event.x, event.y) == "cell":
            self.tree.selection_set(row)
            self.selected()
            self.preview()
        return "break"

    def preview(self):
        if self.path and self.preview_button.on:
            try:
                self.app.audition(self.path)
            except (ValueError, OSError, RuntimeError) as exc:
                self.error(exc)
        return "break"

    def stop(self):
        self.app.stop()

    def apply(self):
        if self.path and self.apply_button.on:
            lane = LANES.index(self.lane.get())
            pitch = next(p for p, name in HITS.items() if name == self.hit.get()) if lane == 2 else None
            try:
                self.app.set_sample(lane, pitch, self.path)
            except (ValueError, OSError, RuntimeError) as exc:
                self.error(exc)
            else:
                self.close()
        return "break"

    def open_file(self):
        file = filedialog.askopenfilename(parent=self.win, title="Open WAV sample",
            filetypes=(("WAV audio", "*.wav *.WAV *.wave *.WAVE"), ("All files", "*")))
        if file:
            self.query.set("")
            self.group.set(FILTERS[0])
            self.refresh(Path(file))

    def add_folder(self):
        folder = filedialog.askdirectory(parent=self.win, title="Add sound folder", mustexist=True)
        if folder:
            if Path(folder) not in map(Path, self.app.roots):
                self.app.roots.append(folder)
            self.query.set("")
            self.group.set(FILTERS[0])
            self.rescan()

    def rescan(self):
        if self.busy:
            return
        self.busy = True
        self.scan_button.enable(False)
        self.add_button.enable(False)
        self.count.configure(text="Scanning folders…")
        self.hint.configure(text="You can still preview indexed sounds.", fg=MUTED)

        def done():
            if self.closed or not self.win.winfo_exists():
                return
            self.busy = False
            self.scan_button.enable(True)
            self.add_button.enable(True)
            self.library = self.app.library or Library(())
            self.refresh()
        try:
            self.app.rescan(done)
        except (OSError, ValueError, RuntimeError) as exc:
            done()
            self.error(exc)

    def disposed(self, event):
        if event.widget is self.win:
            self.closed = True
            for pending in (self.chunk, self.timer):
                if pending:
                    self.win.after_cancel(pending)

    def close(self, event=None):
        if not self.closed:
            self.closed = True
            self.stop()
            self.win.destroy()
        return "break"


def open_browser(app, lane=0, pitch=None):
    """Open a nonblocking sound picker. The caller retains playback and storage."""
    return _Browser(app, lane, pitch).win
