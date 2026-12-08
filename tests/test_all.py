"""End-to-end test of every FileSortZip option, driven through the real (hidden) window.

Run:  python tests/test_all.py
RAR is tested when WinRAR is installed, 7Z when 7-Zip is installed.
Nothing outside a temporary folder is touched; your settings are not changed.
"""
import importlib.util, os, sys, json, time, shutil, tempfile, zipfile, tarfile, subprocess, threading, datetime

APP_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "filesortzip.pyw")
spec = importlib.util.spec_from_file_location("fsz", APP_PATH)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.App.deiconify = lambda self: None            # keep test windows off-screen
cfg = tempfile.mkdtemp(prefix="fsz_cfg_")
m.CONFIG_DIR = cfg; m.SETTINGS = os.path.join(cfg, "settings.json"); m.OLD_SETTINGS = os.path.join(cfg, "old.json")
opened = []; m.open_folder = lambda p: opened.append(p)          # record instead of opening Explorer
answers = {"yes": True}; m.messagebox.askyesno = lambda *a, **k: answers["yes"]
m.messagebox.showerror = lambda *a, **k: None
infos = []; m.messagebox.showinfo = lambda *a, **k: infos.append(a)
m.tk.Toplevel.deiconify = lambda self: None; m.tk.Toplevel.grab_set = lambda self: None   # dialogs stay hidden too

results = []
def check(cond, msg):
    results.append((bool(cond), msg)); print(("  PASS " if cond else "  FAIL ") + msg)

def section(t): print("\n== " + t)

def listing(path):
    low = path.lower()
    if low.endswith(".zip"): return sorted(zipfile.ZipFile(path).namelist())
    if low.endswith((".tar", ".tar.gz", ".tar.xz")):
        with tarfile.open(path) as t: return sorted(t.getnames())
    if low.endswith(".rar"):
        r = subprocess.run([m.RAR, "lb", path], capture_output=True, text=True)
        return sorted(x.strip().replace("\\", "/") for x in r.stdout.splitlines() if x.strip())
    if low.endswith(".7z"):
        r = subprocess.run([m.SEVEN_ZIP, "l", "-slt", path], capture_output=True, text=True)
        return sorted(l[7:].replace("\\", "/") for l in r.stdout.splitlines() if l.startswith("Path = ") and l[7:] != path)

def read_member(path, name):
    if path.endswith(".zip"): return zipfile.ZipFile(path).read(name).decode("utf-8")
    with tarfile.open(path) as t: return t.extractfile(name).read().decode("utf-8")

# ---------------------------------------------------------------- sample folder
root = tempfile.mkdtemp(prefix="fsz_all_")
src = os.path.join(root, "Brand Kit")
def make_src():
    shutil.rmtree(src, ignore_errors=True)
    os.makedirs(os.path.join(src, "Social")); os.makedirs(os.path.join(src, "Print"))
    text = ("FileSortZip test line with some repetition. " * 400).encode()
    for n in ("logo", "icon"):
        for e in ("ai", "png", "svg"):
            open(os.path.join(src, f"{n}.{e}"), "wb").write(text + n.encode() + e.encode())
    open(os.path.join(src, "banner.jpg"), "wb").write(text)
    open(os.path.join(src, "logo_proof.png"), "wb").write(b"proof")
    open(os.path.join(src, "old.zip"), "wb").write(b"PK")
    open(os.path.join(src, "Social", "cover.png"), "wb").write(text)
    open(os.path.join(src, "Print", "flyer.pdf"), "wb").write(text)
make_src()

app = m.App(src); app.withdraw()
def pump(cond=lambda: True, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        app.update(); time.sleep(0.01)
        if cond(): app.update(); return True
    return False
def settle():
    pump(lambda: not app.scanning); time.sleep(0.15); app.update(); app.preview_now(); app.update()
def setv(**kw):
    for k, v in kw.items(): app.v[k].set(v)
    settle()
def out_dir(tag):
    d = os.path.join(root, "out_" + tag); shutil.rmtree(d, ignore_errors=True); return d
def run(tag, **kw):
    d = out_dir(tag)
    setv(out_mode="custom", out_custom=d, **kw)
    app.run(); pump(lambda: not app.busy, 60); app.update()
    return d, (sorted(os.listdir(d)) if os.path.isdir(d) else [])
def preview_names():
    return [app.tree.item(i, "text") for i in app.tree.get_children()]
settle()

# ---------------------------------------------------------------- step 1
section("Step 1 · folder, subfolders, existing archives")
check(sorted(app.ext_vars) == ["AI", "JPG", "PNG", "SVG"], f"top level types found: {sorted(app.ext_vars)}")
check(not any(p.endswith("old.zip") for p in app.files), "existing .zip ignored by default")
setv(include_zips=True)
check(any(p.endswith("old.zip") for p in app.files), "Include existing archives adds old.zip")
setv(include_zips=False, recursive=True)
check("PDF" in app.ext_vars and any("cover.png" in p for p in app.files), "Include subfolders finds Social/cover.png and Print/flyer.pdf")
setv(recursive=False)
check("PDF" not in app.ext_vars, "turning subfolders off drops them again")

section("Step 2 · file types")
app.ext_vars["JPG"].set(False); settle()
check(not any(n.startswith("banner") for n in preview_names()), "unticked JPG disappears from preview")
app.tick_all(False); settle()
check(preview_names() == [] and str(app.btn["state"]) == "disabled", "None: nothing selected, button off")
app.tick_all(True); settle()
check(len(preview_names()) >= 3, "All: everything back")
setv(exclude="*proof*")
app.scan(); settle()
check(not any("proof" in p for p in app.files), "exclude *proof* removes logo_proof.png")

# ---------------------------------------------------------------- formats x modes
section("Step 3 × 4 · every format with every mode")
fmts = [f for f in m.FORMATS if m.format_ok(f)]
for fmt in fmts:
    ext = m.FORMATS[fmt][0]
    d, made = run(f"name_{fmt}", archive=fmt, mode="by_name", prefix="Studio", suffix="", add_date=False, readme=True)
    check(made == sorted(f"{n}{ext}" for n in ("banner", "icon", "logo")), f"{fmt} by name -> {made}")
    check(listing(os.path.join(d, "logo" + ext)) == ["README.txt", "logo.ai", "logo.png", "logo.svg"], f"{fmt} logo{ext} has all 3 types + README")
    d, made = run(f"type_{fmt}", mode="by_format")
    check(made == sorted(f"Studio_{t}{ext}" for t in ("AI", "JPG", "PNG", "SVG")), f"{fmt} by type -> {made}")
    check(listing(os.path.join(d, "Studio_PNG" + ext)) == ["README.txt", "icon.png", "logo.png"], f"{fmt} Studio_PNG{ext} holds both PNGs")
    for lay, expect in (("By type", "PNG/logo.png"), ("By name", "logo/logo.png"), ("Flat", "logo.png")):
        d, made = run(f"pkg_{fmt}_{lay}", mode="package", package_layout=lay)
        inside = listing(os.path.join(d, f"Studio_Package{ext}"))
        check(made == [f"Studio_Package{ext}"] and expect in inside, f"{fmt} one package, inside {lay}: has {expect}")
    d, made = run(f"sub_{fmt}", mode="subfolders", recursive=False)
    check(made == sorted([f"Print{ext}", f"Social{ext}"]), f"{fmt} each subfolder (without ticking subfolders) -> {made}")
    check("cover.png" in listing(os.path.join(d, f"Social{ext}")), f"{fmt} Social{ext} contains cover.png")
if not m.format_ok("7Z"):
    setv(archive="7Z", mode="by_name")
    check(str(app.btn["state"]) == "disabled" and "not installed" in app.fmt_hint.cget("text"), "7Z without 7-Zip: tile disabled, button off, note shown")

section("One zip with folders · extracts into folders")
setv(archive="ZIP", readme=False)
check(app.mode_tiles["package"][1].cget("text") == "One Zip with folders", f"tile name: '{app.mode_tiles['package'][1].cget('text')}'")
for lay, dirs in (("By type", ["AI", "JPG", "PNG", "SVG"]), ("By name", ["banner", "icon", "logo"])):
    d, made = run("unz_" + lay, mode="package", package_layout=lay)
    ex = os.path.join(d, "extracted"); zipfile.ZipFile(os.path.join(d, made[0])).extractall(ex)
    check(sorted(os.listdir(ex)) == dirs and all(os.path.isdir(os.path.join(ex, x)) for x in dirs),
          f"{lay}: extracting gives folders {sorted(os.listdir(ex))}")
    top = app.tree.get_children()[0]
    shown = [app.tree.item(i, "text") for i in app.tree.get_children(top)]
    check(shown == [x + "/" for x in dirs], f"{lay}: preview shows folders {shown}")
    app.expand(True)
    check(all(app.tree.item(i, "open") for i in app.tree.get_children(top)), f"{lay}: Expand all opens the inner folders")
d, made = run("unz_flat", mode="package", package_layout="Flat")
check(listing(os.path.join(d, made[0])) == sorted(["banner.jpg", "icon.ai", "icon.png", "icon.svg", "logo.ai", "logo.png", "logo.svg"]),
      "No folders: files at the top of the zip")
setv(readme=True)

section("Sort into folders")
setv(archive="ZIP")
d, made = run("fold_type", mode="folders", folder_layout="By type", move=False)
check(made == ["AI", "JPG", "PNG", "SVG"] and os.path.exists(os.path.join(d, "PNG", "logo.png")), f"folders by type -> {made}")
check(os.path.exists(os.path.join(src, "logo.png")), "copy keeps the originals")
d, made = run("fold_name", folder_layout="By name")
check(made == ["banner", "icon", "logo"] and len(os.listdir(os.path.join(d, "logo"))) == 3, f"folders by name -> {made}")
check(str(app.prefix_entry["state"]) == "disabled" and str(app.suffix_entry["state"]) == "disabled", "naming fields off in folders mode")
check("Not used" in app.fmt_hint.cget("text"), "Save as says not used in folders mode")
answers["yes"] = False
d, made = run("fold_move_no", move=True)
check(made == [] and os.path.exists(os.path.join(src, "logo.png")), "Move: answering No does nothing")
answers["yes"] = True
d, made = run("fold_move", move=True, folder_layout="By type")
check(made == ["AI", "JPG", "PNG", "SVG"] and not os.path.exists(os.path.join(src, "logo.png")),
      f"Move: files moved out of the source (made={made}, left={sorted(f for f in os.listdir(src) if os.path.isfile(os.path.join(src, f)))}, status={app.status.cget('text')[:60]})")
settle()
check(not any(p.endswith("logo.png") for p in app.files), "after a move the list refreshes")
setv(move=False); make_src(); app.scan(); settle()

# ---------------------------------------------------------------- naming
section("Naming · prefix, suffix, date")
today = datetime.date.today().isoformat()
d, made = run("naming", mode="by_format", archive="ZIP", prefix="Client", suffix="v2", add_date=True)
check(made == sorted(f"Client_{t}_v2_{today}.zip" for t in ("AI", "JPG", "PNG", "SVG")), f"prefix + suffix + date -> {made[0]}")
d, made = run("naming_pkg", mode="package")
check(made == [f"Client_Package_v2_{today}.zip"], f"package name -> {made}")
d, made = run("naming_name", mode="by_name")
check("logo_v2_%s.zip" % today in made, "by name uses suffix + date (no prefix)")
check(str(app.prefix_entry["state"]) == "disabled", "prefix field off in by-name mode")
setv(prefix="Studio", suffix="", add_date=False)

# ---------------------------------------------------------------- output
section("Output · location, conflicts, compression")
setv(mode="by_name", archive="ZIP", out_mode="inside")
app.run(); pump(lambda: not app.busy, 60)
inside_dir = os.path.join(src, "_Packaged")
check(sorted(os.listdir(inside_dir)) == ["banner.zip", "icon.zip", "logo.zip"], "_Packaged folder created inside the source")
check(opened and opened[-1] == inside_dir, "open output folder when done")
app.scan(); settle()
check(not any("_Packaged" in p for p in app.files), "_Packaged output is never re-scanned")
setv(open_after=False); n_open = len(opened)
app.run(); pump(lambda: not app.busy, 60)
check(len(opened) == n_open, "open-folder switch off: folder not opened")
check("logo_2.zip" in os.listdir(inside_dir), "If it exists = Add number -> logo_2.zip")
shutil.rmtree(inside_dir)
d = out_dir("conf"); setv(out_mode="custom", out_custom=d, conflict="Add number")
for _ in range(2): app.run(); pump(lambda: not app.busy, 60)
check("logo_2.zip" in os.listdir(d), "Add number works in custom folder")
setv(conflict="Skip"); before = sorted(os.listdir(d)); app.run(); pump(lambda: not app.busy, 60)
check(sorted(os.listdir(d)) == before and "skipped" in app.status.cget("text"), f"Skip: nothing new, status '{app.status.cget('text')[:40]}…'")
setv(conflict="Overwrite"); app.run(); pump(lambda: not app.busy, 60)
check(sorted(os.listdir(d)) == before and listing(os.path.join(d, "logo.zip")).count("logo.ai") == 1, "Overwrite replaces, no duplicates")
setv(conflict="Add number")
sizes = {}
for lvl in ("Maximum", "Normal", "None (fastest)"):
    dd, made = run("comp_" + lvl[:4], mode="package", compression=lvl)
    sizes[lvl] = os.path.getsize(os.path.join(dd, made[0]))
check(sizes["Maximum"] <= sizes["Normal"] < sizes["None (fastest)"], f"compression sizes {sizes}")
setv(compression="Maximum")

# ---------------------------------------------------------------- extras
section("Extras · README and note")
dd, made = run("readme", mode="by_name", readme=True, note="Colours: navy #1E40AF")
txt = read_member(os.path.join(dd, "logo.zip"), "README.txt")
check("Colours: navy #1E40AF" in txt and "logo.ai" in txt and "Files:   3" in txt, "README has the note and file list")
dd, made = run("noreadme", readme=False)
check("README.txt" not in listing(os.path.join(dd, "logo.zip")), "README off: not added")
setv(readme=True, note="")

# ---------------------------------------------------------------- settings
section("Settings are remembered")
setv(mode="package", archive="TAR.GZ", suffix="final", compression="Normal", conflict="Skip", exclude="*.tmp")
app.ext_vars["SVG"].set(False); settle(); time.sleep(0.6); app.update()
saved = json.load(open(m.SETTINGS, encoding="utf-8"))
check(saved["archive"] == "TAR.GZ" and saved["mode"] == "package" and saved["suffix"] == "final"
      and saved["conflict"] == "Skip" and "SVG" in saved["unticked"], "saved while the window is open")
app.destroy()
app = m.App(); app.withdraw(); settle()
check(app.v["archive"].get() == "TAR.GZ" and app.v["mode"].get() == "package" and app.v["suffix"].get() == "final"
      and app.v["exclude"].get() == "*.tmp" and not app.ext_vars["SVG"].get(), "reopened with the same choices")
check(app.btn["text"].startswith("Create 1 TAR.GZ"), f"button text follows format: '{app.btn['text']}'")
setv(archive="RAR" if m.format_ok("RAR") else "ZIP")
check(all(mt in app.mode_tiles["by_name"][1].cget("text") for mt in ("by name",)) and
      app.mode_tiles["by_name"][1].cget("text").startswith(("RAR", "Zip")), f"mode name follows format: '{app.mode_tiles['by_name'][1].cget('text')}'")
setv(archive="ZIP", suffix="", conflict="Add number", exclude="", mode="by_name")

# ---------------------------------------------------------------- command line / right-click
section("Right-click / command line argument")
for arg, want in ((src, src), (os.path.join(src, "logo.ai"), src), ("C:/nope/nowhere", "")):
    r = subprocess.run([sys.executable, "-c",
        "import sys,runpy,tkinter;res={};tkinter.Tk.deiconify=lambda self:None;"
        "tkinter.Tk.mainloop=lambda self,n=0:(self.withdraw(),self.update(),res.setdefault('f',self.v['folder'].get()),self.destroy());"
        f"sys.argv=['x',{arg!r}];runpy.run_path({APP_PATH!r},run_name='__main__');print(res['f'])"],
        capture_output=True, text=True, env=dict(os.environ, APPDATA=cfg))
    got = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
    check(os.path.normcase(got) == os.path.normcase(want), f"argument {os.path.basename(arg) or arg} -> '{got}'")

# ---------------------------------------------------------------- robustness
section("Robustness · big folder, typing, junk folders, cap")
big = os.path.join(root, "Big")
for i in range(60):
    sub = os.path.join(big, f"part{i:02d}"); os.makedirs(sub)
    for j in range(100): open(os.path.join(sub, f"f{i}_{j}.{('png','svg','ai','pdf')[j % 4]}"), "wb").write(b"x")
nm = os.path.join(big, "node_modules", "pkg"); os.makedirs(nm)
for j in range(500): open(os.path.join(nm, f"junk{j}.js"), "wb").write(b"x")
gaps, last = [], [time.time()]
def beat():
    now = time.time(); gaps.append(now - last[0]); last[0] = now; app.after(20, beat)
app.after(20, beat)
app.tick_all(True); setv(folder=big, recursive=True, mode="by_format")
app.scan(); t0 = time.time(); pump(lambda: not app.scanning, 60); app.preview_now(); pump(timeout=0.3)
check(len(app.files) == 6000, f"6,000 files in 60 subfolders scanned in {time.time()-t0:.1f}s")
check(not any("node_modules" in p for p in app.files), "node_modules skipped")
for ch in "Typing":                           # type into the prefix like a user
    app.v["prefix"].set(app.v["prefix"].get() + ch); app.update()
pump(timeout=0.5)
check(max(gaps) < 1.0, f"window kept responding (longest pause {max(gaps):.2f}s)")
setv(mode="by_name")
kids = app.tree.get_children()
check(len(kids) <= m.MAX_ROWS + 1 and "more" in app.tree.item(kids[-1], "text"), f"preview capped: {len(kids)} rows, last '{app.tree.item(kids[-1], 'text')}'")
app.tick_all(True); settle()
check(str(app.btn["state"]) == "normal" and "6,000" in app.btn["text"], f"button counts all 6,000 archives: '{app.btn['text']}'")

section("Menu bar · File, Edit, View, Help")
labels = lambda menu: [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) not in ("separator", "tearoff")]
bar = app.menubar
check(labels(bar) == ["File", "Edit", "View", "Help"], f"menu bar: {labels(bar)}")
sub = {n: app.nametowidget(bar.entrycget(i, "menu")) for i, n in enumerate(labels(bar))}
check({"Open folder…", "Recent folders", "Open output folder", "Rescan folder", "Create", "Exit"} <= set(labels(sub["File"])), f"File: {labels(sub['File'])}")
check(f"About {m.APP}" in labels(sub["Help"]) and "How to use" in labels(sub["Help"]), f"Help: {labels(sub['Help'])}")
check(app.s["recent"] and os.path.normcase(app.s["recent"][0]) == os.path.normcase(os.path.normpath(app.v["folder"].get())), "scanned folder is first in Recent folders")
app._fill_recent()
check(app.recent_menu.entrycget(0, "label") == app.s["recent"][0], "Recent folders menu lists it")
app.show_about(); app.update()
txt = lambda w: [c.cget("text") for c in w.winfo_children() if isinstance(c, m.tk.Label)] + sum((txt(c) for c in w.winfo_children()), [])
about = txt(app.about_win)
check(m.DEVELOPER in about and f"Version {m.VERSION}" in about and any("MIT" in x for x in about), "About shows developer, version and license")
check(all(u.split("://")[-1].replace("www.", "").rstrip("/") in about for u in m.DEV_LINKS.values() if u), "About shows the GitHub and LinkedIn links")
app.about_win.destroy()
app.show_help(); app.update()
check("How to use" in txt(app.help_win) and "Ctrl+O" in txt(app.help_win), "How to use lists the steps and shortcuts")
app.help_win.destroy()
opened.clear(); infos.clear()
d0 = os.path.join(root, "menu_src"); os.makedirs(d0); open(os.path.join(d0, "a.png"), "wb").write(b"x")
setv(folder=d0, out_mode="inside"); settle()
app.open_output()
check(infos and "Nothing has been created yet" in infos[-1][1], "Open output folder before a run explains where files go")
pump(lambda: not app.scanning); app.run(); pump(lambda: not app.busy and "Done" in app.status.cget("text"), 30); opened.clear(); app.open_output()
check(opened and opened[-1].endswith("_Packaged"), f"Open output folder after a run opens it: {opened}")
setv(suffix="v9", archive="TAR", mode="folders"); answers["yes"] = True; app.reset_options(); settle()
check(app.v["suffix"].get() == "" and app.v["archive"].get() == "ZIP" and app.v["mode"].get() == "by_name"
      and os.path.normcase(app.v["folder"].get()) == os.path.normcase(d0), "Reset all options keeps the folder, resets the rest")

section("Edge cases")
e = os.path.join(root, "Edge"); os.makedirs(os.path.join(e, "A")); os.makedirs(os.path.join(e, "B"))
open(os.path.join(e, "A", "logo.png"), "wb").write(b"a"); open(os.path.join(e, "B", "logo.png"), "wb").write(b"b")
open(os.path.join(e, "Logo.ai"), "wb").write(b"c"); open(os.path.join(e, "noext"), "wb").write(b"d")
dd, made = run("edge", folder=e, recursive=True, mode="by_name", prefix="")
check(made == ["Logo.zip"], f"Logo.ai + logo.png grouped case-insensitively -> {made}")
check(listing(os.path.join(dd, "Logo.zip")) == ["Logo.ai", "README.txt", "logo.png", "logo_2.png"], "same-name files from two subfolders both kept")
setv(folder=os.path.join(root, "missing"))
app.scan(); settle()
check(app.files == [] and str(app.btn["state"]) == "disabled", "missing folder: no crash, button off")
empty = os.path.join(root, "Empty"); os.makedirs(empty)
setv(folder=empty); app.scan(); settle()
check(app.files == [] and str(app.btn["state"]) == "disabled", "empty folder: no crash, button off")
orig = m.Packager.write_archive
def boom(self, fmt, target, *a):
    open(target, "wb").write(b"half"); raise RuntimeError("disk full")
m.Packager.write_archive = boom
setv(folder=src, recursive=False, mode="by_name"); app.scan(); settle()
dd, made = run("fail")
m.Packager.write_archive = orig
check(made == [] and "disk full" in app.status.cget("text"), "failure: status shows the error, broken archive removed")
settle(); check(str(app.btn["state"]) == "normal", "after a failure the button works again")

app.destroy()
shutil.rmtree(root, ignore_errors=True); shutil.rmtree(cfg, ignore_errors=True)
bad = [m_ for ok, m_ in results if not ok]
print(f"\nRESULT: {len(results) - len(bad)}/{len(results)} passed" + ("" if not bad else "\nFAILED:\n  " + "\n  ".join(bad)))
