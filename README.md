# FileSortZip

**Organize & zip files by extension, by name, or by folder, in one click.**

FileSortZip is a small desktop app for anyone who exports the same work in many formats (designers, photographers, developers) and needs to hand it over neatly. Pick a folder, choose how the files should be grouped, check the live preview, and click **Create**.

![FileSortZip screenshot](docs/screenshot.png)

- Free and open source (MIT)
- Pure Python + tkinter: no packages to install
- Works on Windows (with an installer and right-click menu), macOS and Linux
- Never deletes or changes your original files (unless you choose *Move*)

---

## Features

**Five ways to package**

| Mode | What you get |
|---|---|
| **Zip by type** | One archive per file extension: `FileSortZip_AI.zip`, `FileSortZip_PNG.zip`, `FileSortZip_SVG.zip` … |
| **Zip by name** | Files with the same name but different types go together: `logo.ai` + `logo.png` + `logo.svg` → `logo.zip` |
| **One package** | Everything in a single archive, organised inside by type, by name, or flat |
| **Sort into folders** | No archive: files are copied (or moved) into tidy folders by type or by name |
| **Zip each subfolder** | Every subfolder becomes its own archive |

**Archive formats:** ZIP, 7Z, RAR, TAR.GZ, TAR.XZ, TAR, picked in the **Save as** panel. The mode names follow your choice (*RAR by name*, *7Z by type* …), and so does the preview.
- ZIP and the TAR formats are built in.
- 7Z needs [7-Zip](https://www.7-zip.org/) installed; RAR needs [WinRAR](https://www.rarlab.com/) installed. FileSortZip finds them automatically and tells you if one is missing.

**Options**
- **Naming:** prefix (guessed from your file names), suffix/version (`v2`, `Final`), today's date
- **Output:** a `_Packaged` folder inside the source folder, or any folder you choose
- **If a file already exists:** add a number (`logo_2.zip`), overwrite, or skip
- **Compression:** Maximum, Normal, or None (fastest)
- **README.txt** inside each archive with the file list and your own note
- **Filters:** tick the file types to include, skip names with patterns like `*proof*, *.tmp`, include subfolders
- **Live preview** of every archive/folder, its files and sizes, before anything is written
- **Remembers your choices:** every option is saved as you change it and restored next time

---

## Install

### Windows

1. **Install Python 3.8 or newer** from [python.org/downloads](https://www.python.org/downloads/).
   In the installer keep **"tcl/tk and IDLE"** ticked (it is on by default).
2. **Download FileSortZip:** click **Code → Download ZIP** on this page and unzip it somewhere permanent, e.g. `C:\Tools\FileSortZip`, or clone it:
   ```
   git clone https://github.com/OWNER/FileSortZip.git
   ```
3. **Double-click `Install.bat`.**
   It creates Start Menu and Desktop shortcuts and adds **"Open in FileSortZip"** to the right-click menu for files, folders and folder backgrounds. No admin rights needed; it only changes your own user account.

**Windows 11 right-click menu.** Windows 11 hides extra entries under *Show more options* (or **Shift + right-click**). To show FileSortZip in the first menu, install with:
```
Install.bat -ClassicMenu
```
This switches your whole right-click menu to the classic (Windows 10 style) menu. Undo it any time with `Uninstall.bat -RestoreMenu`, or the files in [`extras/`](extras/).

**Installer options** (for `Install.bat` or `install.ps1`)

| Option | Effect |
|---|---|
| `-NoDesktop` | Don't create a Desktop shortcut |
| `-NoContextMenu` | Don't add the right-click menu |
| `-ClassicMenu` | Windows 11: use the full classic right-click menu |

### macOS / Linux

```bash
git clone https://github.com/OWNER/FileSortZip.git
cd FileSortZip
python3 filesortzip.pyw            # or: python3 filesortzip.pyw ~/path/to/folder
```
On Linux you may need tkinter first: `sudo apt install python3-tk` (Debian/Ubuntu) or `sudo dnf install python3-tkinter` (Fedora).
On macOS, the python.org installer includes tkinter; with Homebrew run `brew install python-tk`.

---

## Use

1. **Choose a folder**: use *Browse…*, right-click a folder → *Open in FileSortZip*, or pass a path on the command line.
2. **Tick the file types** you want to include.
3. **Pick the archive format** in *Save as* (ZIP, 7Z, RAR, TAR.GZ …).
4. **Pick how to package them** (see the modes above).
5. **Adjust options** in the Naming / Output / Extras tabs and watch the preview update. Options that only apply to one mode (like *Move instead of copy*) appear next to that mode.
6. Click **Create** (it says what it will do, e.g. *Create 7 ZIP files* or *Sort 27 files*). The output folder opens when it is done.

Command line:
```
pythonw filesortzip.pyw "D:\Exports\Brand Kit"     # Windows, no console window
python3 filesortzip.pyw ~/Exports/BrandKit          # macOS / Linux
```
Passing a file instead of a folder opens the folder that file is in.

---

## Uninstall (Windows)

Double-click **`Uninstall.bat`**. This removes the shortcuts and the right-click entries. Add `-RestoreMenu` to also switch back to the normal Windows 11 menu. Then delete the FileSortZip folder.

Settings are stored in `%APPDATA%\FileSortZip\settings.json` (Windows) or `~/.config/FileSortZip/settings.json` (macOS/Linux); delete that folder to reset everything.

---

## Project layout

```
filesortzip.pyw      the app (single file, standard library only)
filesortzip.ico      app icon
install.ps1          Windows installer (shortcuts + right-click menu)
uninstall.ps1        Windows uninstaller
Install.bat          double-click wrapper for install.ps1
Uninstall.bat        double-click wrapper for uninstall.ps1
extras/              .reg files to switch the Windows 11 classic menu on/off
docs/screenshot.png  screenshot used in this README
```

## Contributing

Issues and pull requests are welcome. Please keep the app a single file with no third-party dependencies.

## License

[MIT](LICENSE)
