"""
FileSortZip  -  organize & zip files by extension, ready for delivery.

Double-click to open, drag a folder onto the shortcut, or right-click a folder
("Open in FileSortZip") after running install.ps1.
Settings are remembered between sessions (%APPDATA%/FileSortZip/settings.json,
~/.config/FileSortZip on macOS/Linux).
Originals are never deleted unless you choose "Move" when sorting into folders.
"""
import os, sys, io, json, shutil, zipfile, tarfile, tempfile, fnmatch, threading, subprocess, datetime
import re
from collections import Counter
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP = "FileSortZip"
HERE = os.path.dirname(os.path.abspath(__file__))
if sys.platform.startswith("win"):
    CONFIG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP)
else:
    CONFIG_DIR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), APP)
SETTINGS = os.path.join(CONFIG_DIR, "settings.json")
OLD_SETTINGS = os.path.join(HERE, "settings.json")      # used by early versions

def open_folder(path):
    """Open a folder in the system file manager (Windows, macOS, Linux)."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def find_tool(names, paths):
    for n in names:
        w = shutil.which(n)
        if w:
            return w
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return None


PF = [os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramW6432", "")]
SEVEN_ZIP = find_tool(["7z", "7za", "7zz"], [os.path.join(d, "7-Zip", "7z.exe") for d in PF if d])
RAR = find_tool(["rar"], [os.path.join(d, "WinRAR", "Rar.exe") for d in PF if d])

# label -> (extension, needs external tool, how to get it)
FORMATS = {
    "ZIP":    (".zip",    None,      ""),
    "7Z":     (".7z",     SEVEN_ZIP, "needs 7-Zip (7-zip.org)"),
    "RAR":    (".rar",    RAR,       "needs WinRAR (rarlab.com)"),
    "TAR.GZ": (".tar.gz", None,      ""),
    "TAR.XZ": (".tar.xz", None,      ""),
    "TAR":    (".tar",    None,      ""),
}
NEEDS_TOOL = {"7Z", "RAR"}
FORMAT_INFO = {"ZIP": "Universal", "7Z": "Smallest", "RAR": "WinRAR",
               "TAR.GZ": "Linux / Mac", "TAR.XZ": "Smaller tar", "TAR": "Uncompressed"}
MISSING_INFO = {"7Z": "Needs 7-Zip", "RAR": "Needs WinRAR"}


def format_ok(fmt):
    return fmt not in NEEDS_TOOL or bool(FORMATS[fmt][1])


def split_archive(path):
    """'a/b.tar.gz' -> ('a/b', '.tar.gz') for any known archive extension."""
    low = path.lower()
    for ext, *_ in sorted(FORMATS.values(), key=lambda v: -len(v[0])):
        if low.endswith(ext):
            return path[:-len(ext)], path[-len(ext):]
    return os.path.splitext(path)


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------- palette
BG, CARD, LINE = "#F4F5F8", "#FFFFFF", "#E1E4EA"
TEXT, MUTED = "#1D2433", "#6B7280"
ACCENT, ACCENT_DK, ACCENT_LT = "#2F4B9A", "#243B7A", "#E8EDFB"
OK = "#1E8E5A"
FONT = "Segoe UI"

MODES = [   # {A} = chosen format (Zip, RAR, 7Z …), {ext} = its extension
    ("by_format",  "{A} by type",          "One {A} per file type\nNAME_AI{ext}, NAME_PNG{ext} …"),
    ("by_name",    "{A} by name",          "Same name, different types\nlogo.ai + logo.png → logo{ext}"),
    ("package",    "One {A} package",      "Everything in a single {A},\norganised inside"),
    ("folders",    "Sort into folders",    "No archive – files copied or moved\ninto tidy folders"),
    ("subfolders", "{A} each subfolder",   "Every subfolder of the source\nbecomes its own {A}"),
]
USES_PREFIX = {"by_format", "package"}          # modes whose output names start with the prefix
ARCHIVE_EXTS = {"ZIP", "7Z", "RAR", "TAR", "GZ", "TGZ", "XZ", "BZ2"}


def mode_text(text, fmt):
    word = "Zip" if fmt == "ZIP" else fmt
    return text.replace("{A}", word).replace("{ext}", FORMATS.get(fmt, FORMATS["ZIP"])[0])

DEFAULTS = dict(folder="", mode="by_name", prefix="", suffix="", add_date=False,
                package_layout="By type", folder_layout="By type", move=False,
                readme=True, note="", out_mode="inside", out_custom="", conflict="Add number",
                compression="Maximum", archive="ZIP", recursive=False, include_zips=False, exclude="",
                open_after=True, unticked=[])


# ---------------------------------------------------------------- helpers
def human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def ext_of(p):
    return os.path.splitext(p)[1][1:].upper()


def stem_of(p):
    return os.path.splitext(os.path.basename(p))[0]


def common_prefix(paths):
    """Best guess for a package name: the most common leading word of the file names."""
    stems = [stem_of(p) for p in paths]
    if not stems:
        return "Files"
    words = [re.split(r"[_\-\s]+", st)[0] for st in stems]
    words = [w for w in words if w]
    if not words:
        return "Files"
    best, _ = Counter(w.lower() for w in words).most_common(1)[0]
    return next(w for w in words if w.lower() == best)


def safe(name):
    return "".join(c for c in name if c not in '<>:"/\\|?*').strip()


def unique_inner(members):
    """Avoid two entries with the same path inside one archive/folder (adds _2, _3 …)."""
    seen, out = set(), []
    for src, inner in members:
        name, (b, e) = inner, os.path.splitext(inner)
        i = 2
        while name.lower() in seen:
            name = f"{b}_{i}{e}"; i += 1
        seen.add(name.lower()); out.append((src, name))
    return out


class Packager:
    """All file logic, independent of the UI."""

    def __init__(self, s):
        self.s = s

    def scan(self, folder):
        s, out = self.s, []
        skip = {os.path.normcase(os.path.abspath(self.out_dir(folder)))}
        if s["recursive"] or s["mode"] == "subfolders":        # subfolder mode always needs subfolders
            for root, dirs, files in os.walk(folder):
                dirs[:] = [d for d in dirs if not d.startswith((".", "_Packaged"))
                           and os.path.normcase(os.path.abspath(os.path.join(root, d))) not in skip]
                out += [os.path.join(root, f) for f in files]
        else:
            out = [os.path.join(folder, f) for f in os.listdir(folder)
                   if os.path.isfile(os.path.join(folder, f))]
        pats = [p.strip() for p in s["exclude"].split(",") if p.strip()]
        res = []
        for p in out:
            b = os.path.basename(p)
            if not ext_of(p) or b.startswith(("~$", ".")) or b.lower() in ("desktop.ini", "thumbs.db"):
                continue
            if os.path.dirname(os.path.abspath(p)) == HERE:     # the app's own files
                continue
            if ext_of(p) in ARCHIVE_EXTS and not s["include_zips"]:
                continue
            if any(fnmatch.fnmatch(b.lower(), x.lower()) for x in pats):
                continue
            res.append(p)
        return sorted(res, key=lambda p: os.path.basename(p).lower())

    def tag(self):
        s, parts = self.s, []
        if s["suffix"].strip():
            parts.append(safe(s["suffix"].strip()))
        if s["add_date"]:
            parts.append(datetime.date.today().isoformat())
        return ("_" + "_".join(parts)) if parts else ""

    def plan(self, folder, files):
        """-> list of (kind, output_name, [(src, inner_path)])  kind: zip (any archive) | dir"""
        ext = FORMATS.get(self.s.get("archive"), FORMATS["ZIP"])[0]
        return [(k, n[:-4] + ext if k == "zip" and n.endswith(".zip") else n, unique_inner(m))
                for k, n, m in self._plan(folder, files)]

    def _plan(self, folder, files):
        s, mode = self.s, self.s["mode"]
        pre = safe(s["prefix"].strip()) or "Files"
        tag = self.tag()
        def group(key):            # case-insensitive, named after the first file seen
            g = {}
            for p in files:
                g.setdefault(key(p).lower(), (key(p), []))[1].append(p)
            return {name: v for _, (name, v) in sorted(g.items())}
        rel = lambda p: os.path.relpath(p, folder)
        if mode == "by_format":
            return [("zip", f"{pre}_{k}{tag}.zip", [(p, os.path.basename(p)) for p in v])
                    for k, v in group(ext_of).items()]
        if mode == "by_name":
            return [("zip", f"{k}{tag}.zip", [(p, os.path.basename(p)) for p in v])
                    for k, v in group(stem_of).items()]
        if mode == "package":
            lay = s["package_layout"]
            inner = {"By type": lambda p: f"{ext_of(p)}/{os.path.basename(p)}",
                     "By name": lambda p: f"{stem_of(p)}/{os.path.basename(p)}",
                     "Flat": lambda p: os.path.basename(p)}.get(lay, lambda p: os.path.basename(p))
            return [("zip", f"{pre}_Package{tag}.zip", [(p, inner(p)) for p in files])] if files else []
        if mode == "folders":
            key = ext_of if s["folder_layout"] == "By type" else stem_of
            return [("dir", k, [(p, os.path.basename(p)) for p in v]) for k, v in group(key).items()]
        if mode == "subfolders":
            top = lambda p: rel(p).split(os.sep)[0] if os.sep in rel(p) else None
            g = {}
            for p in files:
                t = top(p)
                if t:
                    g.setdefault(t, []).append(p)
            return [("zip", f"{safe(k)}{tag}.zip", [(p, os.path.relpath(p, os.path.join(folder, k))) for p in v])
                    for k, v in sorted(g.items())]
        return []

    def readme(self, name, members):
        s = self.s
        lines = [name, "=" * len(name), "",
                 f"Created: {datetime.datetime.now():%Y-%m-%d %H:%M}",
                 f"Files:   {len(members)}", ""]
        if s["note"].strip():
            lines += [s["note"].strip(), ""]
        lines += ["Contents", "--------"]
        for src, inner in members:
            lines.append(f"{inner:<60} {human(os.path.getsize(src)):>9}")
        return "\r\n".join(lines) + "\r\n"

    def write_archive(self, fmt, target, members, readme, step):
        lvl = self.s["compression"]
        if fmt == "ZIP":
            method, level = {"Maximum": (zipfile.ZIP_DEFLATED, 9), "Normal": (zipfile.ZIP_DEFLATED, 6),
                             "None (fastest)": (zipfile.ZIP_STORED, None)}[lvl]
            kw = {"compresslevel": level} if level else {}
            with zipfile.ZipFile(target, "w", method, **kw) as z:
                for src, inner in members:
                    z.write(src, inner); step(inner)
                if readme:
                    z.writestr("README.txt", readme)
            return
        if fmt.startswith("TAR"):
            mode = {"TAR": "w", "TAR.GZ": "w:gz", "TAR.XZ": "w:xz"}[fmt]
            kw = {}
            if fmt == "TAR.GZ":
                kw["compresslevel"] = {"Maximum": 9, "Normal": 6, "None (fastest)": 1}[lvl]
            elif fmt == "TAR.XZ":
                kw["preset"] = {"Maximum": 9, "Normal": 6, "None (fastest)": 0}[lvl]
            with tarfile.open(target, mode, **kw) as t:
                for src, inner in members:
                    t.add(src, arcname=inner.replace(os.sep, "/")); step(inner)
                if readme:
                    data = readme.encode("utf-8")
                    info = tarfile.TarInfo("README.txt"); info.size = len(data)
                    info.mtime = int(datetime.datetime.now().timestamp())
                    t.addfile(info, io.BytesIO(data))
            return
        # 7Z / RAR: stage the files with their inner paths, then call the external tool
        with tempfile.TemporaryDirectory(prefix="filesortzip_") as stage:
            for src, inner in members:
                dst = os.path.join(stage, inner)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst); step(inner)
            if readme:
                with open(os.path.join(stage, "README.txt"), "w", encoding="utf-8", newline="") as f:
                    f.write(readme)
            if fmt == "7Z":
                mx = {"Maximum": "-mx=9", "Normal": "-mx=5", "None (fastest)": "-mx=0"}[lvl]
                cmd = [FORMATS["7Z"][1], "a", "-t7z", mx, "-r", "-y", target, "*"]
            else:
                m = {"Maximum": "-m5", "Normal": "-m3", "None (fastest)": "-m0"}[lvl]
                cmd = [FORMATS["RAR"][1], "a", m, "-r", "-ep1", "-idq", "-y", target, "*"]
            r = subprocess.run(cmd, cwd=stage, capture_output=True, text=True, creationflags=NO_WINDOW)
            if r.returncode != 0 or not os.path.exists(target):
                raise RuntimeError(f"{fmt} failed (code {r.returncode}): {(r.stderr or r.stdout).strip()[:300]}")

    def out_dir(self, folder):
        s = self.s
        if s["out_mode"] == "custom" and s["out_custom"].strip():
            return s["out_custom"].strip()
        return os.path.join(folder, "_Packaged")

    def run(self, folder, files, progress):
        s = self.s
        out = self.out_dir(folder)
        os.makedirs(out, exist_ok=True)
        items = self.plan(folder, files)
        total = sum(len(m) for _, _, m in items) or 1
        fmt = s.get("archive", "ZIP")
        if not format_ok(fmt):
            raise RuntimeError(f"{fmt} {FORMATS[fmt][2]} - install it or choose another format.")
        done, made, skipped = 0, [], []
        for kind, name, members in items:
            target = os.path.join(out, name)
            if os.path.exists(target) and kind == "zip":
                if s["conflict"] == "Skip":
                    skipped.append(name); done += len(members); progress(done / total, name); continue
                if s["conflict"] == "Add number":
                    base, ext = split_archive(target); i = 2
                    while os.path.exists(f"{base}_{i}{ext}"):
                        i += 1
                    target = f"{base}_{i}{ext}"
            if kind == "zip":
                if os.path.exists(target):
                    os.remove(target)                     # Overwrite: start clean (rar/7z would append)
                readme = self.readme(split_archive(os.path.basename(target))[0], members) if s["readme"] else None

                def step(inner):
                    nonlocal done
                    done += 1; progress(done / total, inner)
                try:
                    self.write_archive(fmt, target, members, readme, step)
                except BaseException:
                    if os.path.exists(target):
                        os.remove(target)                 # never leave a broken archive behind
                    raise
                made.append(os.path.basename(target))
            else:
                os.makedirs(target, exist_ok=True)
                for src, inner in members:
                    dst = os.path.join(target, inner)
                    if os.path.exists(dst):
                        if s["conflict"] == "Skip":
                            skipped.append(inner); done += 1; continue
                        if s["conflict"] == "Add number":
                            b, e = os.path.splitext(dst); i = 2
                            while os.path.exists(f"{b}_{i}{e}"):
                                i += 1
                            dst = f"{b}_{i}{e}"
                    (shutil.move if s["move"] else shutil.copy2)(src, dst)
                    done += 1; progress(done / total, inner)
                made.append(name + os.sep)
        return out, made, skipped


# ---------------------------------------------------------------- UI
class App(tk.Tk):
    def __init__(self, start=None):
        super().__init__()
        self.s = dict(DEFAULTS); self.s.update(self._load())
        if start:
            self.s["folder"] = start; self.s["prefix"] = ""
        self.pk = Packager(self.s)
        self.files, self.ext_vars, self.busy = [], {}, False
        self.title(APP)
        try:
            self.iconbitmap(os.path.join(HERE, "filesortzip.ico"))
        except Exception:
            pass
        W = min(1200, self.winfo_screenwidth() - 40); H = min(780, self.winfo_screenheight() - 90)
        x = max(0, (self.winfo_screenwidth() - W) // 2); y = max(0, (self.winfo_screenheight() - H) // 2 - 20)
        self.geometry(f"{W}x{H}+{x}+{y}"); self.minsize(980, 660); self.configure(bg=BG)
        self._style(); self._vars(); self._build(); self.paint_formats()
        if self.s["folder"] and os.path.isdir(self.s["folder"]):
            self.after(50, self.scan)
        self.protocol("WM_DELETE_WINDOW", self.close)

    # ---------- settings
    def _load(self):
        try:
            src = SETTINGS if os.path.exists(SETTINGS) else OLD_SETTINGS
            with open(src, encoding="utf-8") as f:
                d = {k: v for k, v in json.load(f).items() if k in DEFAULTS}
            old = {"By design": "By name", "By format": "By type"}   # names used by older versions
            for k in ("package_layout", "folder_layout"):
                d[k] = old.get(d.get(k), d.get(k, DEFAULTS[k]))
            if d.get("mode") == "by_design":
                d["mode"] = "by_name"
            if d.get("archive") not in FORMATS:
                d.pop("archive", None)
            return d
        except Exception:
            return {}

    def _save(self):
        self._pull()
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            tmp = SETTINGS + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.s, f, indent=2)
            os.replace(tmp, SETTINGS)
        except Exception:
            pass

    def _save_soon(self):
        """Save a moment after the last change, so every choice is kept for next time."""
        if getattr(self, "_save_job", None):
            self.after_cancel(self._save_job)
        self._save_job = self.after(400, self._save)

    def close(self):
        if self.busy and not messagebox.askyesno(APP, "Packaging is still running. Quit anyway?"):
            return
        self._save(); self.destroy()

    # ---------- style
    def _style(self):
        st = ttk.Style(self); st.theme_use("clam")
        st.configure(".", background=BG, foreground=TEXT, font=(FONT, 10), bordercolor=LINE)
        st.configure("Card.TFrame", background=CARD)
        st.configure("TLabel", background=BG)
        st.configure("Card.TLabel", background=CARD)
        st.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        st.configure("Step.TLabel", background=CARD, foreground=ACCENT, font=(FONT, 9, "bold"))
        st.configure("H.TLabel", background=CARD, font=(FONT, 11, "bold"))
        st.configure("TCheckbutton", background=CARD, indicatorbackground="white", indicatorforeground="white",
                     indicatormargin=(0, 0, 6, 0), padding=2)
        st.map("TCheckbutton", background=[("active", CARD)],
               indicatorbackground=[("selected", ACCENT), ("!selected", "white")])
        st.configure("TRadiobutton", background=CARD, indicatorbackground="white", indicatormargin=(0, 0, 6, 0))
        st.map("TRadiobutton", indicatorbackground=[("selected", ACCENT)], indicatorforeground=[("selected", "white")])
        st.map("TRadiobutton", background=[("active", CARD)])
        st.configure("TEntry", fieldbackground="#FFFFFF", padding=6)
        st.configure("TCombobox", padding=4)
        st.configure("TNotebook", background=CARD, borderwidth=0)
        st.configure("TNotebook.Tab", padding=(14, 6), background="#EEF0F4")
        st.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", ACCENT)])
        st.configure("Accent.TButton", background=ACCENT, foreground="white", font=(FONT, 11, "bold"),
                     padding=(26, 10), borderwidth=0)
        st.map("Accent.TButton", background=[("disabled", "#9AA6C8"), ("active", ACCENT_DK)])
        st.configure("Ghost.TButton", background=CARD, foreground=ACCENT, padding=(10, 5), borderwidth=1)
        st.map("Ghost.TButton", background=[("active", ACCENT_LT)])
        st.configure("Link.TButton", background=CARD, foreground=ACCENT, padding=(4, 0), borderwidth=0,
                     font=(FONT, 9, "underline"))
        st.map("Link.TButton", background=[("active", CARD)])
        st.configure("Treeview", rowheight=24, fieldbackground=CARD, background=CARD, borderwidth=0)
        st.configure("Treeview.Heading", background="#EEF0F4", font=(FONT, 9, "bold"), relief="flat")
        st.configure("Horizontal.TProgressbar", troughcolor="#E6E9F0", background=ACCENT, thickness=6)

    def _vars(self):
        S = self.s
        self.v = {k: (tk.BooleanVar if isinstance(S[k], bool) else tk.StringVar)(value=S[k])
                  for k in DEFAULTS if k != "unticked"}
        for k in ("prefix", "suffix", "add_date", "package_layout", "folder_layout", "archive", "readme"):
            self.v[k].trace_add("write", lambda *_: self.preview())
        self.v["mode"].trace_add("write", lambda *_: self.scan())     # subfolder mode changes what is scanned
        for var in self.v.values():
            var.trace_add("write", lambda *_: self._save_soon())
        for k in ("recursive", "include_zips"):
            self.v[k].trace_add("write", lambda *_: self.scan())

    def _pull(self):
        for k, var in self.v.items():
            self.s[k] = var.get()
        if self.ext_vars:
            self.s["unticked"] = [k for k, v in self.ext_vars.items() if not v.get()]

    # ---------- layout helpers
    def card(self, parent, step, title, sub=None):
        outer = tk.Frame(parent, bg=LINE, padx=1, pady=1)
        f = ttk.Frame(outer, style="Card.TFrame", padding=(14, 10))
        f.pack(fill="both", expand=True)
        head = ttk.Frame(f, style="Card.TFrame"); head.pack(fill="x")
        if step:
            ttk.Label(head, text=step, style="Step.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(head, text=title, style="H.TLabel").pack(side="left")
        if sub:
            ttk.Label(f, text=sub, style="Muted.TLabel").pack(anchor="w", pady=(2, 0))
        body = ttk.Frame(f, style="Card.TFrame"); body.pack(fill="both", expand=True, pady=(8, 0))
        return outer, body, head

    def _build(self):
        # header
        hdr = tk.Frame(self, bg=ACCENT, height=64); hdr.pack(fill="x")
        tk.Label(hdr, text="  " + APP, bg=ACCENT, fg="white", font=(FONT, 16, "bold")).pack(side="left", padx=14, pady=14)
        tk.Label(hdr, text="Organize & zip files by extension  ·  client-ready in one click",
                 bg=ACCENT, fg="#C9D3F2", font=(FONT, 10)).pack(side="left", pady=(18, 12))

        self._footer()
        main = tk.Frame(self, bg=BG); main.pack(fill="both", expand=True, padx=16, pady=12)
        main.columnconfigure(0, weight=5, uniform="c"); main.columnconfigure(1, weight=4, uniform="c")
        main.rowconfigure(0, weight=1)
        left = tk.Frame(main, bg=BG); left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        right = tk.Frame(main, bg=BG); right.grid(row=0, column=1, sticky="nsew")

        # 1 source
        c, b, _ = self.card(left, "STEP 1", "Choose a folder"); c.pack(fill="x")
        row = ttk.Frame(b, style="Card.TFrame"); row.pack(fill="x")
        e = ttk.Entry(row, textvariable=self.v["folder"]); e.pack(side="left", fill="x", expand=True)
        e.bind("<Return>", lambda _: self.scan())
        ttk.Button(row, text="Browse…", style="Ghost.TButton", command=self.browse).pack(side="left", padx=(8, 0))
        opt = ttk.Frame(b, style="Card.TFrame"); opt.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(opt, text="Include subfolders", variable=self.v["recursive"]).pack(side="left")
        ttk.Checkbutton(opt, text="Include existing archives (.zip, .rar …)", variable=self.v["include_zips"]).pack(side="left", padx=16)

        # 2 types
        c, b, head = self.card(left, "STEP 2", "File types"); c.pack(fill="x", pady=(10, 0))
        ttk.Button(head, text="None", style="Link.TButton", command=lambda: self.tick_all(False)).pack(side="right")
        ttk.Button(head, text="All", style="Link.TButton", command=lambda: self.tick_all(True)).pack(side="right")
        self.types = ttk.Frame(b, style="Card.TFrame"); self.types.pack(fill="x")
        ttk.Label(self.types, text="Choose a folder to see its file types.", style="Muted.TLabel").pack(anchor="w")

        # 4 mode
        c, b, _ = self.card(left, "STEP 4", "How should they be packaged?"); c.pack(fill="x", pady=(10, 0))
        mode_card = c
        grid = tk.Frame(b, bg=CARD); grid.pack(fill="x")
        self.mode_tiles = {}
        for i, (key, title, desc) in enumerate(MODES):
            t = tk.Frame(grid, bg=CARD, highlightthickness=1, highlightbackground=LINE, cursor="hand2")
            t.grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0 if i % 3 == 0 else 8, 0), pady=(0, 8))
            grid.columnconfigure(i % 3, weight=1, uniform="m")
            l1 = tk.Label(t, text=title, bg=CARD, fg=TEXT, font=(FONT, 10, "bold"), anchor="w")
            l2 = tk.Label(t, text=desc.replace(chr(10), " "), bg=CARD, fg=MUTED, font=(FONT, 9), justify="left",
                          anchor="nw", wraplength=190)
            l1.template, l2.template = title, desc.replace(chr(10), " ")
            l1.pack(fill="x", padx=12, pady=(8, 0)); l2.pack(fill="both", expand=True, padx=12, pady=(2, 8))
            t.bind("<Configure>", lambda e, lab=l2: lab.configure(wraplength=max(80, e.width - 26)))
            for w in (t, l1, l2):
                w.bind("<Button-1>", lambda _e, k=key: self.v["mode"].set(k))
            self.mode_tiles[key] = (t, l1, l2)
        self.mode_opts = tk.Frame(grid, bg=CARD)                 # options for the selected mode
        self.mode_opts.grid(row=1, column=2, sticky="nsew", padx=(8, 0), pady=(0, 8))
        self.v["mode"].trace_add("write", lambda *_: self.paint_modes())

        # 3 archive format (shown above the modes, whose names follow it)
        c, b, head = self.card(left, "STEP 3", "Save as"); c.pack(fill="x", pady=(10, 0), before=mode_card)
        self.fmt_hint = ttk.Label(head, text="", style="Muted.TLabel")
        self.fmt_hint.pack(side="right")
        grid = tk.Frame(b, bg=CARD); grid.pack(fill="x")
        self.fmt_tiles = {}
        for i, fmt in enumerate(FORMATS):
            ok = format_ok(fmt)
            t = tk.Frame(grid, bg=CARD, highlightthickness=1, highlightbackground=LINE,
                         cursor="hand2" if ok else "arrow")
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0))
            grid.columnconfigure(i, weight=1, uniform="f")
            l1 = tk.Label(t, text=fmt, bg=CARD, fg=TEXT if ok else "#A0A6B2", font=(FONT, 10, "bold"))
            l2 = tk.Label(t, text=FORMAT_INFO[fmt] if ok else MISSING_INFO[fmt], bg=CARD,
                          fg=MUTED if ok else "#B0B5BF", font=(FONT, 8))
            l1.pack(padx=4, pady=(8, 0)); l2.pack(padx=4, pady=(0, 8))
            if ok:
                for w in (t, l1, l2):
                    w.bind("<Button-1>", lambda _e, k=fmt: self.v["archive"].set(k))
            self.fmt_tiles[fmt] = (t, l1, l2, ok)
        self.v["archive"].trace_add("write", lambda *_: self.paint_formats())

        # 5 options (tabs)
        c, b, _ = self.card(right, "STEP 5", "Options"); c.pack(side="bottom", fill="x", pady=(10, 0))
        nb = ttk.Notebook(b); nb.pack(fill="both", expand=True)
        nb.add(self.tab_naming(nb), text="Naming")
        nb.add(self.tab_output(nb), text="Output")
        nb.add(self.tab_extras(nb), text="Extras")

        # preview
        c, b, head = self.card(right, None, "Preview", "What will be created"); c.pack(fill="both", expand=True)
        ttk.Button(head, text="Expand all", style="Link.TButton", command=lambda: self.expand(True)).pack(side="right")
        ttk.Button(head, text="Collapse", style="Link.TButton", command=lambda: self.expand(False)).pack(side="right")
        tv = ttk.Frame(b, style="Card.TFrame"); tv.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tv, columns=("type", "n", "size"), show="tree headings")
        for c, t in (("#0", "Output"), ("type", "Type"), ("n", "Files"), ("size", "Size")):
            self.tree.heading(c, text=t, anchor="w" if c == "#0" else "center")
        self.tree.column("#0", width=280); self.tree.column("type", width=60, anchor="center", stretch=False)
        self.tree.column("n", width=50, anchor="center", stretch=False); self.tree.column("size", width=80, anchor="e", stretch=False)
        sb = ttk.Scrollbar(tv, orient="vertical", command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        self.tree.tag_configure("out", font=(FONT, 10, "bold"))
        self.tree.tag_configure("file", foreground=MUTED)
        self.summary = ttk.Label(b, text="", style="Muted.TLabel"); self.summary.pack(anchor="w", pady=(8, 0))

        self.paint_modes()

    def _footer(self):
        ft = tk.Frame(self, bg=CARD, highlightthickness=1, highlightbackground=LINE); ft.pack(fill="x", side="bottom")
        inner = tk.Frame(ft, bg=CARD); inner.pack(fill="x", padx=18, pady=10)
        self.btn = ttk.Button(inner, text="Create package", style="Accent.TButton", command=self.run)
        self.btn.pack(side="right")
        ttk.Checkbutton(inner, text="Open output folder when done", variable=self.v["open_after"]).pack(side="right", padx=16)
        stat = tk.Frame(inner, bg=CARD); stat.pack(side="left", fill="x", expand=True)
        self.status = tk.Label(stat, text="Ready.", bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w")
        self.status.pack(fill="x")
        self.prog = ttk.Progressbar(stat, style="Horizontal.TProgressbar", maximum=1.0)
        self.prog.pack(fill="x", pady=(4, 0), padx=(0, 20))

    def _row(self, parent, label, widget_fn, hint=None):
        r = ttk.Frame(parent, style="Card.TFrame"); r.pack(fill="x", pady=5)
        ttk.Label(r, text=label, style="Card.TLabel", width=16).pack(side="left")
        w = widget_fn(r); w.pack(side="left", fill="x", expand=True)
        if hint:
            ttk.Label(r, text=hint, style="Muted.TLabel").pack(side="left", padx=(10, 0))
        return w

    def tab_naming(self, nb):
        f = ttk.Frame(nb, style="Card.TFrame", padding=12)
        self.prefix_entry = self._row(f, "Name prefix", lambda r: ttk.Entry(r, textvariable=self.v["prefix"]),
                                      "e.g. FileSortZip")
        self.suffix_entry = self._row(f, "Suffix / version", lambda r: ttk.Entry(r, textvariable=self.v["suffix"]),
                                      "e.g. v2, Final")
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x", pady=5)
        ttk.Label(r, text="", style="Card.TLabel", width=16).pack(side="left")
        self.date_check = ttk.Checkbutton(r, text="Add today's date to names", variable=self.v["add_date"])
        self.date_check.pack(side="left")
        self.naming_note = ttk.Label(f, text="", style="Muted.TLabel"); self.naming_note.pack(anchor="w", pady=(6, 0))
        return f

    def tab_output(self, nb):
        f = ttk.Frame(nb, style="Card.TFrame", padding=12)
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x", pady=4)
        ttk.Label(r, text="Save to", style="Card.TLabel", width=16).pack(side="left")
        ttk.Radiobutton(r, text="“_Packaged” inside the folder", value="inside", variable=self.v["out_mode"]).pack(side="left")
        ttk.Radiobutton(r, text="Somewhere else", value="custom", variable=self.v["out_mode"]).pack(side="left", padx=12)
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x", pady=4)
        ttk.Label(r, text="", style="Card.TLabel", width=16).pack(side="left")
        ttk.Entry(r, textvariable=self.v["out_custom"]).pack(side="left", fill="x", expand=True)
        ttk.Button(r, text="Choose…", style="Ghost.TButton", command=self.pick_out).pack(side="left", padx=(8, 0))
        self._row(f, "If it exists", lambda r: ttk.Combobox(r, textvariable=self.v["conflict"], state="readonly",
                  values=["Add number", "Overwrite", "Skip"], width=18))
        self._row(f, "Compression", lambda r: ttk.Combobox(r, textvariable=self.v["compression"], state="readonly",
                  values=["Maximum", "Normal", "None (fastest)"], width=18), "PNG/PDF barely shrink")
        return f

    def tab_extras(self, nb):
        f = ttk.Frame(nb, style="Card.TFrame", padding=12)
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x", pady=4)
        ttk.Label(r, text="README", style="Card.TLabel", width=16).pack(side="left")
        ttk.Checkbutton(r, text="Add README.txt with file list inside each archive", variable=self.v["readme"]).pack(side="left")
        self._row(f, "README note", lambda r: ttk.Entry(r, textvariable=self.v["note"]), "colours, usage …")
        e = self._row(f, "Exclude names", lambda r: ttk.Entry(r, textvariable=self.v["exclude"]), "*proof*, *.tmp")
        e.bind("<FocusOut>", lambda _: self.scan()); e.bind("<Return>", lambda _: self.scan())
        return f

    # ---------- behaviour
    def paint_modes(self):
        cur = self.v["mode"].get()
        for k, (t, l1, l2) in self.mode_tiles.items():
            on = k == cur
            bg = ACCENT_LT if on else CARD
            t.configure(bg=bg, highlightbackground=ACCENT if on else LINE, highlightthickness=2 if on else 1)
            l1.configure(bg=bg, fg=ACCENT if on else TEXT); l2.configure(bg=bg)
        # options that only matter for this mode live next to it
        for w in self.mode_opts.winfo_children():
            w.destroy()
        box = self.mode_opts

        def small(text):
            tk.Label(box, text=text, bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w").pack(fill="x", padx=4, pady=(6, 2))
        if cur == "package":
            small("Inside the package")
            ttk.Combobox(box, textvariable=self.v["package_layout"], state="readonly",
                         values=["By type", "By name", "Flat"], width=14).pack(anchor="w", padx=4)
        elif cur == "folders":
            small("Group folders")
            ttk.Combobox(box, textvariable=self.v["folder_layout"], state="readonly",
                         values=["By type", "By name"], width=14).pack(anchor="w", padx=4)
            ttk.Checkbutton(box, text="Move instead of copy", variable=self.v["move"]).pack(anchor="w", padx=2, pady=(4, 0))
        elif cur == "subfolders":
            small("Subfolders are always\nincluded in this mode")
        # naming fields only where they are used
        if hasattr(self, "prefix_entry"):
            self.prefix_entry.configure(state="normal" if cur in USES_PREFIX else "disabled")
            tag_ok = cur != "folders"
            self.suffix_entry.configure(state="normal" if tag_ok else "disabled")
            self.date_check.configure(state="normal" if tag_ok else "disabled")
            self.naming_note.configure(text="Prefix is used by “by type” and “package” names."
                                       if tag_ok else "Folders keep their type / name – no renaming.")
        if hasattr(self, "fmt_tiles"):
            self.paint_formats()

    def paint_formats(self):
        cur = self.v["archive"].get()
        for t, l1, l2 in self.mode_tiles.values():          # "Zip by name" -> "RAR by name" …
            l1.configure(text=mode_text(l1.template, cur)); l2.configure(text=mode_text(l2.template, cur))
        used = self.v["mode"].get() != "folders"             # Sort into folders makes no archive
        for k, (t, l1, l2, ok) in self.fmt_tiles.items():
            on = k == cur and used
            bg = ACCENT_LT if on else CARD
            t.configure(bg=bg, highlightbackground=ACCENT if on else LINE, highlightthickness=2 if on else 1)
            l1.configure(bg=bg, fg=ACCENT if on else (TEXT if ok and used else "#A0A6B2")); l2.configure(bg=bg)

    def browse(self):
        d = filedialog.askdirectory(initialdir=self.v["folder"].get() or os.path.expanduser("~"))
        if d:
            self.v["folder"].set(os.path.normpath(d)); self.v["prefix"].set(""); self.scan()

    def pick_out(self):
        d = filedialog.askdirectory()
        if d:
            self.v["out_custom"].set(os.path.normpath(d)); self.v["out_mode"].set("custom")

    def tick_all(self, val):
        for v in self.ext_vars.values():
            v.set(val)
        self.preview()

    def expand(self, val):
        for i in self.tree.get_children():
            self.tree.item(i, open=val)

    def scan(self):
        self._pull()
        d = self.s["folder"].strip().strip('"')
        for w in self.types.winfo_children():
            w.destroy()
        if not os.path.isdir(d):
            ttk.Label(self.types, text="Choose a folder to see its file types.", style="Muted.TLabel").pack(anchor="w")
            self.files = []; self.preview(); return
        self.files = self.pk.scan(d)
        counts = {}
        for p in self.files:
            counts[ext_of(p)] = counts.get(ext_of(p), 0) + 1
        prev = {k: v.get() for k, v in self.ext_vars.items()}
        self.ext_vars = {}
        if not counts:
            ttk.Label(self.types, text="No files found in this folder.", style="Muted.TLabel").pack(anchor="w")
        row = None
        for i, (k, n) in enumerate(sorted(counts.items())):
            if i % 6 == 0:
                row = ttk.Frame(self.types, style="Card.TFrame"); row.pack(fill="x", pady=2)
            v = tk.BooleanVar(value=prev.get(k, k not in self.s.get("unticked", [])))
            v.trace_add("write", lambda *_: (self.preview(), self._save_soon()))
            self.ext_vars[k] = v
            ttk.Checkbutton(row, text=f"{k}  ·  {n}", variable=v).pack(side="left", padx=(0, 14))
        if not self.v["prefix"].get().strip():
            self.v["prefix"].set(common_prefix([p for p in self.files if self.ext_vars[ext_of(p)].get()] or self.files))
        self.preview()

    def selected(self):
        return [p for p in self.files if self.ext_vars.get(ext_of(p)) is not None and self.ext_vars[ext_of(p)].get()]

    def preview(self):
        if not hasattr(self, "tree"):
            return
        self._pull()
        self.tree.delete(*self.tree.get_children())
        files = self.selected()
        folder = self.s["folder"].strip().strip('"')
        items = self.pk.plan(folder, files) if files else []
        fmt = self.s.get("archive", "ZIP")
        ok = format_ok(fmt)
        folders = self.s["mode"] == "folders"
        if hasattr(self, "fmt_hint"):
            self.fmt_hint.config(text=("Not used – sorting into folders" if folders
                                       else f"Saved as {FORMATS[fmt][0]}" if ok
                                       else f"⚠  {fmt} {FORMATS[fmt][2]} – not found"),
                                 foreground=MUTED if ok or folders else "#B42318")
        tot = 0
        for kind, name, members in items:
            size = sum(os.path.getsize(s) for s, _ in members); tot += size
            node = self.tree.insert("", "end", text=name, values=(fmt if kind == "zip" else "Folder", len(members), human(size)),
                                    open=len(items) <= 2, tags=("out",))
            for src, inner in members:
                self.tree.insert(node, "end", text=inner, values=(ext_of(src), "", human(os.path.getsize(src))), tags=("file",))
            if kind == "zip" and self.s["readme"]:
                self.tree.insert(node, "end", text="README.txt", values=("TXT", "", "auto"), tags=("file",))
        if not files:
            self.summary.config(text="Nothing selected yet.")
        else:
            where = self.pk.out_dir(folder)
            self.summary.config(text=f"{len(files)} files  ·  {human(tot)}  →  {len(items)} item(s)\nSaved to: {where}")
        needs_archive = any(k == "zip" for k, _, _ in items)
        if needs_archive and not ok:
            self.summary.config(text=f"{fmt} is not available – install it or pick another format in Step 3.")
        if self.busy:
            return
        n = len(items)
        if folders:
            label = f"Sort {len(files)} file{'s' * (len(files) != 1)}" if files else "Sort files"
        else:
            label = f"Create {n} {fmt} file{'s' * (n != 1)}" if n else "Create"
        self.btn.configure(text=label,
                           state="normal" if items and (ok or not needs_archive) else "disabled")
        if not items and files and self.s["mode"] == "subfolders":
            self.summary.config(text="This folder has no subfolders with matching files.")

    def run(self):
        files = self.selected()
        if not files or self.busy:
            return
        self._pull()
        folder = self.s["folder"].strip().strip('"')
        if self.s["mode"] == "folders" and self.s["move"]:
            if not messagebox.askyesno(APP, f"Move {len(files)} files into new folders?\nThey will no longer be in their current place."):
                return
        self.busy = True; self.btn.configure(state="disabled", text="Working…")
        self.prog["value"] = 0

        def progress(frac, name):
            self.after(0, lambda: (self.prog.configure(value=frac), self.status.config(text=f"Adding  {name}", fg=MUTED)))

        job = Packager(json.loads(json.dumps(self.s)))     # snapshot: later clicks don't change this run

        def work():
            try:
                res = job.run(folder, files, progress); err = None
            except Exception as ex:
                res, err = None, ex
            self.after(0, lambda: self.finish(res, err))
        threading.Thread(target=work, daemon=True).start()

    def finish(self, res, err):
        self.busy = False
        if err:
            self.status.config(text=f"Error: {err}", fg="#B42318")
            messagebox.showerror(APP, f"Something went wrong:\n\n{err}")
        else:
            out, made, skipped = res
            self.prog["value"] = 1.0
            msg = f"✓  Done — {len(made)} created in {out}"
            if skipped:
                msg += f"   ·   {len(skipped)} skipped (already existed)"
            self.status.config(text=msg, fg=OK)
            if self.s["open_after"]:
                open_folder(out)
        self._save()
        if self.s["mode"] == "folders" and self.s["move"]:
            self.scan()
        else:
            self.preview()


if __name__ == "__main__":
    start = None
    if len(sys.argv) > 1:
        arg = sys.argv[1].strip('"')
        if os.path.isfile(arg):
            arg = os.path.dirname(arg)
        if os.path.isdir(arg):
            start = arg
    App(start).mainloop()
