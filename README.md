# FileSortZip

**Sort exported files into zips or folders by type, by name or by subfolder, with a live preview before anything is written.**

If you export the same work in several formats (AI, EPS, PDF, PNG, SVG …), the folder fills up fast. FileSortZip turns that folder into neat, named archives or folders that are ready to send.

![FileSortZip](docs/screenshot.png)

- **Windows app:** one `FileSortZip.exe`, with no Python and no admin rights needed
- Runs from source on Windows, macOS and Linux (Python 3.8+, standard library only)
- Adds **Open in FileSortZip** to the Windows right-click menu
- Your original files are never changed or deleted, unless you choose *Move*
- Free and open source ([MIT](LICENSE))

---

## Download

**Windows:** get `FileSortZip.exe` from the [latest release](../../releases/latest) and run it.

To add shortcuts and the right-click menu, put the exe next to `install.ps1` (or download the source zip and the exe into one folder) and double-click **`Install.bat`**. See [Install](#install-windows) below.

> Windows SmartScreen may warn about an unsigned app the first time. Click **More info → Run anyway**, or build the exe yourself (see [Build the exe](#build-the-exe)).

---

## What it does

### Five ways to package

| Mode | Result |
|---|---|
| **Zip by type** | One archive per extension: `Brand_AI.zip`, `Brand_PNG.zip`, `Brand_SVG.zip` |
| **Zip by name** | Same name, different types, one archive: `logo.ai` + `logo.png` + `logo.svg` → `logo.zip` |
| **One zip with folders** | One archive that extracts into folders: `AI/`, `PNG/`, `SVG/` (by type), `logo/` (by name), or no folders |
| **Sort into folders** | No archive. Files are copied (or moved) into folders by type or by name |
| **Zip each subfolder** | Every subfolder becomes its own archive |

### Archive formats

Pick one in **Save as**: **ZIP, 7Z, RAR, TAR.GZ, TAR.XZ, TAR**. The mode names and the preview follow your choice (*RAR by name*, *7Z by type* …).

| Format | Needs |
|---|---|
| ZIP, TAR, TAR.GZ, TAR.XZ | Nothing, built in |
| 7Z | [7-Zip](https://www.7-zip.org/) installed |
| RAR | [WinRAR](https://www.rarlab.com/) installed |

FileSortZip finds 7-Zip and WinRAR automatically and tells you when one is missing.

### Options

- **Naming:** a prefix (guessed from your file names), a suffix or version (`v2`, `Final`) and today's date
- **Output:** a `_Packaged` folder inside the source folder, or any folder you choose
- **Existing files:** add a number (`logo_2.zip`), overwrite, or skip
- **Compression:** maximum, normal, or none
- **README.txt** inside each archive, listing the files plus an optional note
- **Filters:** tick the file types to include, skip patterns like `*proof*, *.tmp`, include subfolders or existing archives
- **Live preview** of every archive or folder, with file counts and sizes
- **Remembers everything:** options are saved as you change them

Large folders are scanned in the background. Folders like `node_modules`, `.git` and `venv` are skipped, so the window never freezes.

---

## Use

1. **Choose a folder.** Click *Browse*, paste a path, or right-click a folder and pick *Open in FileSortZip*.
2. **Tick the file types** to include.
3. **Pick the format** in *Save as*: ZIP, 7Z, RAR …
4. **Pick a mode.** Options that belong to one mode, like *Move instead of copy*, appear next to it.
5. **Check the preview**, then adjust Naming, Output or Extras if needed.
6. **Click the main button.** It names the result, for example *Create 7 ZIP files* or *Sort 27 files*. The output folder opens when it is done.

**Menu bar:** *File* has Open folder, Recent folders, Open output folder, Rescan and Create. *Edit* selects all or no file types and resets every option. *View* expands or collapses the preview. *Help* has How to use, the settings folder and About.

| Shortcut | Action |
|---|---|
| `Ctrl+O` | Open folder |
| `F5` | Rescan folder |
| `Ctrl+Enter` | Create |
| `Ctrl+Shift+O` | Open output folder |
| `F1` | How to use |

From the command line:

```
FileSortZip.exe "D:\Exports\Brand Kit"
```

Passing a file instead of a folder opens the folder that contains it.

---

## Install (Windows)

`Install.bat` adds Start Menu and Desktop shortcuts and the **Open in FileSortZip** right-click entry for files, folders and folder backgrounds. It changes only your own user account and needs no admin rights.

- If `FileSortZip.exe` sits next to `install.ps1` (or in `dist\`), the shortcuts open the exe.
- Otherwise the installer looks for Python and runs `filesortzip.pyw`.

| Option | Effect |
|---|---|
| `-NoDesktop` | No Desktop shortcut |
| `-NoContextMenu` | No right-click entry |
| `-ClassicMenu` | Windows 11: switch to the full classic right-click menu |

**Windows 11 right-click menu.** Windows 11 hides extra entries under *Show more options* (or **Shift + right-click**). `Install.bat -ClassicMenu` switches your whole right-click menu back to the Windows 10 style, so the entry shows straight away. Undo it with `Uninstall.bat -RestoreMenu`, or with the `.reg` files in [`extras/`](extras/).

### Uninstall

Double-click **`Uninstall.bat`** to remove the shortcuts and the right-click entries. Add `-RestoreMenu` to switch back to the Windows 11 menu too. Then delete the folder.

Settings live in `%APPDATA%\FileSortZip\settings.json` on Windows and `~/.config/FileSortZip/settings.json` on macOS and Linux. Delete that file to reset.

---

## Run from source

Needs Python 3.8 or newer with tkinter. There are no packages to install.

```bash
git clone https://github.com/MishkatIT/FileSortZip.git
cd FileSortZip
python filesortzip.pyw                 # Windows: pythonw filesortzip.pyw (no console)
python3 filesortzip.pyw ~/Exports      # macOS / Linux, optional start folder
```

- **Windows:** the python.org installer includes tkinter; keep *tcl/tk and IDLE* ticked.
- **Linux:** `sudo apt install python3-tk` (Debian, Ubuntu) or `sudo dnf install python3-tkinter` (Fedora).
- **macOS:** the python.org installer includes tkinter; with Homebrew, `brew install python-tk`.

## Build the exe

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
```

The script creates a private virtual environment in `build\venv`, installs [PyInstaller](https://pyinstaller.org/) there and writes `dist\FileSortZip.exe`, a single windowed file with the app icon. Its version details read *FileSortZip*, so Task Manager and the taskbar show FileSortZip instead of Python.

## Tests

```bash
python tests/test_all.py
```

The test runs the real window hidden and checks every mode, format, option and conflict rule, plus settings persistence, end to end. RAR and 7Z cases are skipped when those tools are not installed.

---

## Project layout

```
filesortzip.pyw          the app (one file, standard library only)
filesortzip.ico          app icon
Install.bat              double-click installer (runs install.ps1)
Uninstall.bat            double-click uninstaller (runs uninstall.ps1)
install.ps1              shortcuts + right-click menu, exe or Python
uninstall.ps1            removes them again
packaging/
  build_exe.ps1          builds dist\FileSortZip.exe with PyInstaller
  version_info.txt       exe name, description and version
tests/test_all.py        end-to-end test suite
extras/                  .reg files for the Windows 11 classic menu
docs/screenshot.png      the screenshot above
```

## Developer

Made by **Mishkatul Islam**: [GitHub](https://github.com/MishkatIT) · [LinkedIn](https://www.linkedin.com/in/miskat141/)

## Contributing

Issues and pull requests are welcome. Please keep the app one file with no third-party dependencies, and run `python tests/test_all.py` before sending a change.

## License

[MIT](LICENSE)
