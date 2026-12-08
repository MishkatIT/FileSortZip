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
# one cool graphite ramp; the brand blue (from the app icon) only marks selection and the main action
BG, CARD, LINE, LINE_2 = "#F3F4F6", "#FFFFFF", "#E3E5E9", "#D3D7DE"
TEXT, TEXT_2, MUTED, FAINT = "#1C1F24", "#4B5160", "#6B7280", "#A3A9B4"
ACCENT, ACCENT_DK, ACCENT_LT = "#2F4B9A", "#243B7A", "#EEF1FA"
OK, ERR = "#1F7A4D", "#B42318"
FONT = "Segoe UI" if sys.platform.startswith("win") else ("SF Pro Text" if sys.platform == "darwin" else "DejaVu Sans")
FONT_MED = "Segoe UI Semibold" if sys.platform.startswith("win") else FONT   # weight 600 for titles only

ICONS = {   # 18px line icons + 16px check/radio marks, PNG base64 (drawn for FileSortZip)
    "folder": "iVBORw0KGgoAAAANSUhEUgAAABIAAAASCAYAAABWzo5XAAACN0lEQVR42q1TPWtUQRQ9Z2berlmTsFoEbcQfYKOdAVnED1JZuT9A7IwQDLGU2RexsDFqSCRBsLBzbe0Ef4FYaCWIYAIbv1Z32fDevjcz12I3axKSGIIHbjFzZ86ce+8Z4i9Yrb5Qg1UVQL2Oer3usV9Ya9VBcpvBfkilYs3p8cLZLAsEHIqFAtP1tPPk8d231loVxzWB7HAbFACgtVa1WjgZjH5eHCqNbz7nXI5uklYXH8Yv91Icx3EgAExO1+ojo+Wr7VbzI6m+QIQCoTHReYF89c6fiwJ+AGUkh7oCAENpwiRJZXn5fgsAFAAI8EEbE5RSTxce1C4tzMUXF+dmL+RZNlsqjRwj+N5prjjdWonydDXK01Wn+bl0ZPTT5K3aNQAw/SpTAiqARWutajaPRmtrx51PXt/raH1GG1Nx3oH9hwFARCITReUsy68DeGb6+6pHKBLHcbDW+vn5qQDAA7gyZefKLu2V5LNI60LuC647TqpXgLQHinaB9OYieBTz9/bkzZk7bZLcEPEvjwhAgQiBXlQqbwwg9H6riH2ZDWSPEJSxse8CUKjUFleZbf5S1loDwFhrd+RsNhvaWstvbaV3IgokAaITx7ED4PbQ5wDgxoz9tTGgAZEQpazbdSK4PDldKxFQAoRdmqYIBJFwwjvvhKqw2UentNHm8PDwRBQVJ/bTNu8dqBSSNPk5IIpEbifrnXd5nlPQCSLCvXtPEZKRUggMy/if4MYPbjQa+iAES0tLjqT8AYMaAfebGGLSAAAAAElFTkSuQmCC",
    "files": "iVBORw0KGgoAAAANSUhEUgAAABIAAAASCAYAAABWzo5XAAAChElEQVR42qVUTWsUQRB91T0zO7vJZiUYMAHRey6iJyHiQQQV9CAkeM7Nj6irBEWEcQx6UzEE9OAl4MkFEa/+gYhCECUHEWMMIomJbpL9mJ3trvKwH9nNBxF80FAUU29evapuYBuICGFn0KZgK1wJHu0qRxVpz/5Br7+HwjC7AkC2JQqCQAFQS2uYcF3vXFytEkR0SwFrx2Vm+5Hi6Oz4+P0lAFCtJIODLzQAtbBQ6AZomFkyBPYIpIlIg0iBiIwx6WSyY4DJP0BEMjSUU04rUS43ZOvh4oVrd4rWGr1C6d7nD0eLdbVOPo9Oo+klgKPicqVR6zTaCcOQz1++e8jvcE+ztS4zpwCgW1VuXr0xVtaOpxbXSp+ePA5fXcwGTERKmJvWOCJCRCTDw6Np7chr1/X6VsuriKIIAOD7ydsAkFSClJ/CyPWg3zIVSbXb22hNMpmUW2HuiCuROXn8iDhauwKAQAYETL2b5ny+4CpSGVFS3TikpkeJhC/lUskmEp5z5tQx2fjN7Lfv/GspT8lUUqpRpDYStSWIiEQEhUIRlhnGWhhra7GxICKI8tYI2F5RG7tS0EpBRBo/qJEwQ+LiAAg9zGyVWjfKwT+DVBzHSHeln2pjazttdlAkIs3TkhOlNUWl0nulndVKpTJdyGOqPnXbRiQA14z3mu00oDWJ1hpeyr30YOzW20Z+cjKs6W3sUTYbdMdE81prf/++PtFKty3K/I+f1hhxq9Xqid1pfjMz0+/kckPxps2emVkt9+zNfPAS/uHPX+bq95maWn3fV5btb2PoaxiGEgSB2eI9EQJIRkaCLq+r8yBzLIrXJ8KKxfM8Wl7Ozz2buDdbrxP8H7Z+8P4CWMgt92Q/694AAAAASUVORK5CYII=",
    "archive": "iVBORw0KGgoAAAANSUhEUgAAABIAAAASCAYAAABWzo5XAAACVklEQVR42q1UPW8TQRB9s7v35cR2zlEKUyDRhog/QEPjIlAiK//gJEIkQhCKUIrzigIJJEAKisA9TQSUVKkoaKjoEQ0SReKEyDnL9t3tDoXtAyUhgJQp5+PN2zczSxhbc3tbhjs7Av9h9XqdtdY5ztMojmOhdYuXV1s3vcBfyIZDY4EzmREzC6WENWZfZGF7c/NOqrTWdn19UE3S4LXjuK5SCgD9lYG1FlJKJL2DzwA+KAAYDHyC4F6vlzDYfgQoY2YiIv69mJlHHUaRK67vhdIKAgAFAGk6JAo8XwAeA9eklMSn8Jr4jDFs2RoppRrSCIOazaacn5+nvS7eB0GpMRj0vzL4GwBBTMRgAgHEI3ZMbAi46Lr+pSzPPrnWXC+XcaDCMBRa62xlNd4JSlONfr//cuuZfnKWPst3W/enpsuPf3T2tp8+150oihxVRAV5zAwCB3Eci05XXpaO3Miz9AuAgev6C+lw8Gauind7R7bEzAChNFGgGLNlnggrtNaWydyozc4tVWdqGzNh7WFYm12CoFtaayvGZQzYsXRQOCloDgDs+q8OdncTJls1llk5iVUyfzvpe7zuBNBk5FuPHhwS4cVpGvE/AQEijmO1tlZx4rjL3W632IJepUJ1IN0/Orn5BRBbHs8ZyfgQ/3iMK/daCYHAttD1F5AQ5GV5atiicXutVSJAHH/CxMcWV7M8NUKQVwDV63UeJ3VICDlVriy6rrt41manaQoSAgR0Jt9JkRtFkeNMX4iUUjMmzwwznXq5RMxSOTLP88Ms+d5ut9vZuf5HPwFf7wsEsFAzRAAAAABJRU5ErkJggg==",
    "grid": "iVBORw0KGgoAAAANSUhEUgAAABIAAAASCAYAAABWzo5XAAADAElEQVR42q2TP2wcRRTGv/dm5nbvznZCYQNSmpQcEQ1NAhIIylQUTCRoMRQ5RcnRmAJpvEWkBCkJlswfiYCUBiQvEmU6QAIpFEARom1TICQUcPDlbvf2bnbmUdjYOQwVfOU86Zvvzfcbwp6cc1wUTxKQ40AWeX4mAIC1VuEflOd5wP8pcs5xlmWxfz47pVOTNX5GIiKmlejG+x/H2/HtGzeyun/BrZo0fXU2rRsAaCWp9nX96Xvvrn9s7RnWRVEQAEDhUpq2n2u0gmIN33h0ut0XKJZfWGu/E8L7WiljFhYAABIFM8Iza2tv5Zcv50PezybRh6YJdTUejMbjF2d1/YOIBGig1+sJEU2rqiwnVXV6UlWnq6osQTT9tU4JAA6MiAIzq6j4yw+uua8E+J2ZeeabCAAiQgKRzSvu5uYVd1MgAhFK0rYAgN4PBCx630QO+OTsYH0E4ESIgYxuJUVxm5aPPZEoZum/6b7evZeSGKMoEp4zguCWNuqUUt2nmRkxRkyn9X0m+rnX68lvI/q+3Vk4CcjzeyugHI9urST1xDnH9DBH9yf6pMRI4puYLBxRs+Efv2xuXrwLAG+sXTrSYXrK+93WjEm1VNVPGxvZDiD0dxzYOcciQltbW4cAtHZLOefYOcfWzs/JWqvyPA/9C27VtFrv+MZriLAyJkqIt42El65ezbbPDtY/NC3zSuM9AYA2RvzMf7a8JP2iKOSgNaZVbcwjQFQCQuObbtrpPDsN+oS1lgF5XaIsQoQgQhJlkSCv3bs3XczzPOwbicgDIpZA8nKbu48S4RsAESZO9zgqQ2jGnLaOc9o6HkIzFqIyLB2N8xz9R+kDHmlJJJIS+nwipQBoA2B4ToriDi0f63W1NhTq2V0AUNp0Q+ODerDD84miXG8avw2wJ0jUWo8mk/LbRDV38jyPAH3ETEMhCkIUmGkIwvWVlWRkrVVz/Z8755aYwZO0lsfTxyjLBsNd6Hd13l07OqmnAgDtNKGNbLBzaEfn3L+9F/311w5NHjr7E0i7hWAX2DOoAAAAAElFTkSuQmCC",
    "sliders": "iVBORw0KGgoAAAANSUhEUgAAABIAAAASCAYAAABWzo5XAAACW0lEQVR42o2UP2sUYRCHn3nfvd29M1HEXEjQJhoLU9iqH0DQD3ABRTuNknBKOJH4BzZXGASLYEDF+gqLq7XV0lpkG0XsFE2il1zi7e3uOxY5RSUmN+XMj5nhNw9j6TOiKDLDw8MmjmPdri6/REBPVPlH0gQqNJuTOYCqyuTkpAGYmJiQOI612Wzm/S7E9HQ0UptbOPG/ugBMz0bjBd8/nSfZ21wwYpwCqDMCgHEHLLIUBKWDnc7GU6fumYeH8e1Y1kk/PnpYfyUAM7PzL8ojo2fb6y2M2L8mKYqIkCQdukniBgb3GkFQHL5fZHV1uS2JjnoABrv0fXVZ0jQzqLOImF4XB4qKqCjH/SAY3thovxbVDQXXDbpikOdDZd3s26Mrs7cPXp9bOLWr8ELtwR6A6q175Wqt3qjW6o1q9V55FyT8v8yemZ2/5YfB5aTz4x3IkTAsHgFIks574COKKIiIbpkDKDjPKxzK8iz+OqjnvS025GgYlsas9cZUHXm2hUVYLI1bY8dFBEVB/zyCw1qPtVZL9n/C8wDK+9zV1Xa7oc5JnmeeMXJxa6OkgbiUnDXje75krpiL6bXLKIYDxoaFN48X7/Rn9s27949NTUWlnTS/gfQKhTN5nr4VMLkzijprwTnRc6U9g5c6m5ufgWuIW3FqRDVzhUJ4OE2zD08Wo5d9AdleX3N+EJggCFFVdgBSl1rfVuh2uxbowaiCiCoM+EFwMuumX9I0fSO/8qqaBikGfTFUpj+Prs8tnJi+EY3s6lHvjWwb9Xpd6R1+O10cx9L3G6lUKnanYQA/Aa9/Jomkrw7pAAAAAElFTkSuQmCC",
    "list": "iVBORw0KGgoAAAANSUhEUgAAABIAAAASCAYAAABWzo5XAAAB7ElEQVR42rWUvWsUQRjGn3d29j70DlFuRTFaBAOyBxYpbfwrboxXWqyQWOWzsJjdSiyMBI0h+Qs0Wyt2CinsRALZMlgIgidH7gzH3e3svDZeLhJDmvWpppjnYZ53frxATqLRodHYdgAgjlUGAHe1lpfrdUYcA2j8wxrD931KkoTjOM6Q24u01iIKQ55bDO/BAi9XwzdKKeFdr8+QoD6zbbEVRMLyyORYQZmw7Ep30vTTr+tr0UcCQA+WnlaqwnSJCHemb8qdnd3blZr32WYZmO3xCRyJYVEolNFu/zykAV+VWmuKwuXD2YWoKQAopWywsrJvuwcbjnCmjEmZiE4kMTMPi0MSoLc1j3vIUwQAQbDpBsGmO/5FXTjLqPX4DjEzqfnVkke/PhGDfnzzpy9NfLniOqX3sLbPwAGYCUR8rBcxYKV0J0xmklaVm/Kv3sTk+3vcbrsXIKlePl8lBoNOGbbjSHQ7Hbr4HZL+VONRra2thwYAP5rXtwrFc9cGw15mrTiZBINyqSJSmN0XTx638gdydiGaAYD1Z/q1Ukp4N+pNB2JgLLcctpSRGAMpLGXWsuuWJtPU7G881x/yB3JuMbzPTHQEZKfzSjpiKjUpTgMyLaYQ4Hc1Dz387zVCjca28P09PisgSRLKdY38Btkq/m4XSjyzAAAAAElFTkSuQmCC",
    "check_off": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAABlElEQVR42s2Ty2pTURiF19qXs9OqvaAoCCIiiBWrYBFpOuqoDyCF4iuIz3AewoeoBqFPIAXBIMaBFygO6tQqKJqkR2OS8y8HKbY5CqU6ccGe/PB9a7MvlESSAoDnL7eumnC2t1uIJHEgklM6VoMTdm8tXHkGQHmeO+Z57lZWVmfk7H6I/nYMIQkCMMYDezMzMzM1rT+8u7h47TVJ4vGT1vrc5UtrJyaDshgAVuF9h8nULfpu6+32u9nj/mbYfNqaTyGtzk7VhimL/g/V1TBl2fDM6VMX3+/s3HEwnUu15J2jlw6FIY0kWYyScMFBGEg2mh6Kj+9EwMCNTvto5C8DQYd/zH8gcN7pb2EJcpL83jM7Mu9IHyR2yrIkwRKAlzS6z6qSYzUyMwrouJPT2Yui+Nb62u15AAOSJYGSrKz92fBLuwgfPn4qJiYnHhAAms1X8z4LD6dnpuayGA5U/v4ZzIR2u/u5UxT3lpdurIc8z129fv3NxsZmvRTWTHa+3/sOsWIwIKYoz9julz8eLS8tbDcaDf8Tj5qwle5Yjh4AAAAASUVORK5CYII=",
    "check_on": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAACc0lEQVR42n2TTYiNcRTGf+f833fu3BnmXoMUI4QFZkKxkO8NkZQkLGSFfBYrZXKTsrChLISysPFZSCg7GxQZnxuxUD4GwzRz587ce9/3/z8WI66heerszu8snuc5AghgAPPWXWg1C+N9JTFzQaiReDUihzjX13Fj66NBpqACBZ25oiUfZ/SUIOuBDMMriOiDxJLdr25teyEAbavPXqxvaN5UHfhuw5GCEMwszjRpUu17ZyTzpW3VmTZV7UAwLDgQ+S8skKSBOHKE4NMoboy8L+1Rp2GiqHPDw4L3xuh8lnI5QUQFzAg6RVGSocu1iiOlq7uflUumcv30BmbPGMdAOUFVBbFEzVRq4ST1v49ETukpVlgwdwKFfYtJfeBbdz9xpJgZBqK18EA5oTmXpVpNiSKlt1RlckuOc8fWYAa7Dt/l/Yce6mKH/bJbAVSFgXLKnJnjuHVuI5vXtvLpS5HR+XpOtK8gNzLDjvbbPH3dSb6pHh/+hBUBmEEUCd9+9NPZ1Uf77kVUKimrl09j1vSxFE7e51HHR5rzWdI0/OWRiqiZGXWx48PnIlsO3OTVm68cPbCMBXNbOH72IeevPac59y8siEUB7xRnIRgjGmOKpQo7Dt3h4M6FdPeUOX/1GWNGNZD6MDRdM8xF6qUXZwJ4781l62N6S1X2H72HqNCYjTGzoZW0Qd+lV6uNo54E7x9HmSZnZon3wTsV3zSizo9siD1m3moHS53LRN5XSipyafAXVp1pc3HmsoqbMfiY/y0khiEIZvY9Tct7X97ZflGgoHAkzF56Iq+5/CZMJoVQxbB/rjiNzcT1SLl4rePenrdsuOJ+Aj65Jd7HgM/rAAAAAElFTkSuQmCC",
    "radio_off": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAACf0lEQVR42oVTTU9TURScc99HbV9LK6JgNbowho1JxTRBUMGoCxMXbgx/wo0xIXGjf8AFib/AjYnp0p1xoREIhVQCDbQExBQEKUGxtH3t633v3eOCFpuIcJY3M5O5c84Q2iaVYm1khHwAWFz8dvFnZa83ZFpsCLGVSFzKEZFiZgIAImIAoBaZmYmIeDI9dwdCjBJowDSNqCBCoyEdX3EexK9u9idet+NBREilUhoAfJ6aHZvNLvNmcZfLFZsbUioppapUa7y9U+L8yneenJ5/v7Cw3nkgwswaEfmfJr6Mxc/Fn/SciviRiAUAos0hA2ApXX9rZ88oFNanu2KBoVwu5wMAJtLzt2azK1y1a5KZlVKKlVLcGrX/yMzMnuc3Vte2+eN45hkACGYW0nVfnO3ughUKiubfQHQQD2g/NDAzNE0YndGQEoKeTk1lu0U6PXfB0LSBsBXgpu3/TlOUwtYJxGKx0w2Wd4VUfm8wFAyZpt7E0FEaYAZ0XeewFWLfVwnBSgkhxLHEw9wwkRCmFthw6k7Ddb3WPRxDBJRSVKs7ZBAVhGm6S05DLts1CQDqaPsMAFy1HSqVSg7p+geRTCZd0ujl7u8KuZ7nt9I+nEwA4O1V6uRK781Q/9VlLZVKaQ/u38vmlr7e0PTA5YgVkEKIgyPiv2tkInibxV/G2vrmjhmJPjp/5mSdWuWYyec7ZVm+i/f0DEY7gugIB5VhGAwAnu+TbddFuepg40ex6Lrew+HBvhlmFtRejEwmYzieMSoEPbasUDxsWSACanUH5bJte77/lqX7fHg4ucXMgojUP20EgGx2tdtxndt2vdFn6BrrhlYAYfz6tSu5JlYQkQKAP769azcMcbmKAAAAAElFTkSuQmCC",
    "radio_on": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAADMElEQVR42o2TX0xTdxzFz/d3y73XVpl0MIcTNbJZAkbBLVkgaxyCzgyVxKXgzHggZDxsiTExRl7MDVm2V5NlCzJc3CA417IHqE6HTjNhkWhl7sUuDTGolcuA8e+W0t62v+8eGIrby05y3s45T59DWCGfz68EAnUZADj00cVN0T+nPCRUztY0s7/r0H0ikgDTUpoYAOhZnQkgLvd17p6eSZxI2qlyTXO8ABBSqVSCSAm7s7XPQ72N3/CK/NKAz68gUJcp3d9x2orjWFlJPirffBnbPS+xQyFERmfo1+Fx3AyZEJzs37Bh7fv9X9dNA0zw+fwKAGx/t/30jtrv+MuuUDqdTqeZWfIzSWbOXP5lxPYe6eHivW1DPsOv4p8uKuq7vIW7O7j9/LC9XAz8GObGk33ceLKPA5fDT5fu/P4kua2mm0v3d7QAgGIYhhgKK2fLSgq2fHr8LUjJ4pMvBvBZ2yDMiRgejc0jeD2CWDyFitcLUJCfLaamLR66Fy31Vn/QKe6NFm1Mpbh8T8V6dihC9F6LoOP735CftxprXCrWuFTk563GVxeGEfw5AmZQza7N0PVVeeNTC1VizFr06LrmLHktFwDo0o0ROHUVGcnP2amruHRjBERA4UY357ldbC2mdgiWLIiI1CwF/1cOh4CiCEiGEGudWjSRtJMjD2fAAGoqCxFP2FAEPed4wkZN5atgZjw252h6Nk6rNMeo8O0q+kMgE7kZMkGAPFjtQfPhnTAnY7AWbFgLNszJGJoP78TB6q0gIh4IRWl+PpbIzdGuAgDeqD3XULTvW742+MBmZpZScs+VMDe1BLmpJcg/XAmzlEtYjE9adnm9n4vfOXMWyxQazKJ4b9tV75EevjX8OPkviJ7C9Ghs1q4/dpG3Vp2ZONB0fh1gCFo+R1VDp9ucTPYJh7PivT2bsM+7WXq2vMhCEB4+maPBu1HRHXyAqb9mx905VDsU+PA2DBa08kjNze1ZITPrxKyV/FjT1PW5bheEIMzMLcKy4gsuZ9aFV9z6qZ+6G0wYhkBrq/zPGwHgwNHedRNR6+15yyqDUFjX1dEctzJw/VzDfQCAwQKtJAHgbzpxtShDY1yPAAAAAElFTkSuQmCC",
    "check_dis": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAABgklEQVR42s2TwU5TQRSG///MXC+lC4JuiKG3aSpxg0s3vgYb9sYVvsPtO/gQmsZ3YGdMJCHBBYkpCxqxCylSoLTce2d+F6ipQCLKxi85mdX3n8mZOZREkgKAwWC4Gk0Px2djgSBmkVe9nkLg2fLSg/cAlOe5+U6nw36/vxiZvipjWDNYWqvNX7EBAYhRkGL8PDh8d1FNNtqNxg5B4FNv/3Wrla2fjk7lnP0SZvkZKElprW4HB1/2EgtPubvXfzLn/fb9xQU5Rydda/57EIkQQlUG+MOjo5dmCo17SeIE/VH+cQOYGc1MIFtGWin8E6RU2rVp/2WI4Y78DwGC7uDLaHQ3/JtbyQSdgfEkxkgCkbz1gwgSRZ3Yo2Zzazqdfkjn5l2MsSQRgJuLl2clmD8eHY9rHm+MZOHI51+H33aLSklRyZVBrgy4UnJFkCsq+fH5ZFiW4UWWZT2f57m129nHzc3tZyuPl9djVHNyMZ3dn0uikKSpEudGo/PJ29WVrNftdt13GETFKMzpq04AAAAASUVORK5CYII=",
    "mark": "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAFHUlEQVR42pWWzW9dZxHGf/N+nHPu9b2Oi0Ndu5VjXBKRuDUCla/yEVYIpIgKQVggof4BVAjxoQqkygofCyoELLqNkAoSQmHDphILBKkQCiCUJk3dqiFOiJv4Ok3sxPb1vfec932HxbmObVZkNmekM3qeMzPPzByhNgF06DP+vZ9OZYNtxwOYy5th+cXnV5D7OAKoDB0AHv7GD78pYp9F4wxJH4gAIwFjr0tKL3cOhl9y6lQCRFhYMCzOycR7Fn/nmu0vp7IPMaJ7mI2AKKT7YAYA1QS6m7pYi8kKYq/7h85E/AqQLGfP6uTTc8+5Rvs7aWuzJCRBFZMSNikhKluV0sUCQoyJ0O0SBiWCxaGYNGQPSXXQr1yzPddaLzc2f37qb3J8YcFdvi6vifNHNQxAjDHAQIUSmPSG44+OM/PuNT58b5n++Hv51YdOUvYHXLnwd1Y3Is4qhVVSnUoS5yFU/z6wpU+6K1erCcE/JhoMKmpQBioctiUvZLd4MnZ5eL3AHxwjPPVpwtISHJ3kzanH+dGhP7N58wIvnJ/nrfWsJgGRqhLVNLXW9pMuBHHeYFTBKFigp4aP2W0+P2ZZnD9BNTXFCIFG1SNeep25Gxe5MjHDauuTfOHIm3zmnTXOrz7GSF7Wuql7ZiQGb5qVU4l1HSUqmpRGSrxWZtxMnioEwvo6NnXR/7xN1llm9fot3iktbb1LueX5Z6dFQYQIEhUZYknl1ABIAon1kwhFSlyLBe9udGEwIALpjbdIV68R2geYvnWZxkA5pJfYvLfG5bttmkQ0/g8WUGs9guwZNSdwu1IuNgu+fv5P3O2ViLEkn6PWcmCtw+id22hjhH91WtzeECaaSoiyf2ztkECSIqKgiqoSkzLWaLBoRgntQGhZrCpWICAUvQ2m71whva/BxbVxxoqMWA0AQUSGBEoe+sjsiYVptemSiGkbkm4Ponz/ax/hi0/P0h9UjFklqVLknr+ee5sj75/k4EMj9NRifWKrF8mynFfOLfHj3/yDIreqiKBp24jO1xkExZj663MRPnH0EcZHC7oDhw7zjd4xc2yGxaurfHZmEtsbIAijLWjmjo8fm6SwBoJiRNBhP2uCOFwLWvuuOEA+OgH9EmuEpAmf5Vx4vcMHn/gArfY4eR4RgahKnnvcHUViXX8R7u8VQ59dWQ0l5l2GyzK8z3A+w/sC5xyHDx9i+cYa1hc474fv6pjMZ/txou6qSFK9zNDaV91tuCqklBCbce36Ko9MPIQIpKQYM4ylnh+JQxENM9AKTMGubnc0vHsZarPWsrW5zW/P/IXTL/+RzY0uzhmG2PdtH85OibS7JWZPamZnY6U6g5QS1llWO2u0W01iTKx01jDOopqGMfXONrq/1FmK4oLmwUXSjnzLMiGAsRmZTxhbq2h2dpInjk2TUuLw41PIsLkpKsZmCBAGCe/qW4GSotXgRqvbt3oyftNY00YjqYzy0ulX+e5znyOzUg8gggg8c+JTCLCyeq8uTz1PVEl56fSrhH4gb3oF0ZR0Jba2VwRg7qM/+JbPRn5RlZuliLhev5Jmw5NnHt1T5BjTsCdmt+4IgzKw3StpFF5VtfJZO6/C9vNvnPvJiwIL5vhxzJ1u+XvvW8/E2ENESbGe4P/vHAvGCqqCtQ1C6L4Su/5Li4uEPUd/QeafCt+WxLOqaRoe8OgjATHLIvLrI7PzPztz5qtxR7H7fltOnjxpl5aOPQrBPwh8SoTRUXfj7NlTYS/mfwFo17jm5r0xpwAAAABJRU5ErkJggg==",
}


MODES = [   # {A} = chosen format (Zip, RAR, 7Z …), {ext} = its extension
    ("by_format",  "{A} by type",          "One {A} per file type,\nlike NAME_PNG{ext}"),
    ("by_name",    "{A} by name",          "logo.ai + logo.png\n→ logo{ext}"),
    ("package",    "One {A} package",      "Everything in one {A},\nsorted inside"),
    ("folders",    "Sort into folders",    "No archive, files copied\nor moved into folders"),
    ("subfolders", "{A} each subfolder",   "Each subfolder becomes\nits own {A}"),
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
        W = min(1240, self.winfo_screenwidth() - 40); H = min(840, self.winfo_screenheight() - 80)
        x = max(0, (self.winfo_screenwidth() - W) // 2); y = max(0, (self.winfo_screenheight() - H) // 2 - 20)
        self.geometry(f"{W}x{H}+{x}+{y}"); self.minsize(1000, 600); self.configure(bg=BG)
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
        self.img = {k: tk.PhotoImage(data=v) for k, v in ICONS.items()}
        for k in ("check_off", "check_on", "check_dis", "radio_off", "radio_on"):     # 16px mark + 8px gap
            wide = tk.PhotoImage(width=24, height=16)
            wide.tk.call(wide, "copy", self.img[k], "-to", 0, 0)
            self.img[k] = wide
        st = ttk.Style(self); st.theme_use("clam")
        st.configure(".", background=BG, foreground=TEXT, font=(FONT, 11), bordercolor=LINE_2,
                     lightcolor=LINE_2, darkcolor=LINE_2, focuscolor=ACCENT)
        st.configure("Card.TFrame", background=CARD)
        st.configure("TLabel", background=BG)
        st.configure("Card.TLabel", background=CARD, foreground=TEXT_2)
        st.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 10))
        st.configure("Step.TLabel", background=CARD, foreground=FAINT, font=(FONT, 10))
        st.configure("H.TLabel", background=CARD, foreground=TEXT, font=(FONT_MED, 12))
        # checkboxes and radios drawn as images: rounded box with a tick, ring with a dot
        st.element_create("Fsz.Check.indicator", "image", self.img["check_off"],
                          ("disabled", self.img["check_dis"]), ("selected", self.img["check_on"]),
                          border=0, sticky="w", padding=(0, 0, 8, 0))
        st.element_create("Fsz.Radio.indicator", "image", self.img["radio_off"],
                          ("selected", self.img["radio_on"]), border=0, sticky="w", padding=(0, 0, 8, 0))
        for cls, ind in (("TCheckbutton", "Fsz.Check.indicator"), ("TRadiobutton", "Fsz.Radio.indicator")):
            st.layout(cls, [("Checkbutton.padding", {"sticky": "nswe", "children": [
                (ind, {"side": "left", "sticky": ""}),
                ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                    ("Checkbutton.label", {"sticky": "nswe"})]})]})])
            st.configure(cls, background=CARD, foreground=TEXT_2, padding=(0, 2))
            st.map(cls, background=[("active", CARD)], foreground=[("disabled", FAINT)])
        st.configure("TEntry", fieldbackground=CARD, padding=(8, 6), bordercolor=LINE_2,
                     lightcolor=LINE_2, darkcolor=LINE_2)
        st.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)],
               fieldbackground=[("disabled", BG)], foreground=[("disabled", FAINT)])
        st.configure("TCombobox", padding=(8, 4), arrowsize=14, fieldbackground=CARD, background=CARD)
        st.map("TCombobox", fieldbackground=[("readonly", CARD)], selectbackground=[("readonly", CARD)],
               selectforeground=[("readonly", TEXT)], bordercolor=[("focus", ACCENT)])
        st.configure("TNotebook", background=CARD, borderwidth=0, tabmargins=(0, 0, 0, 0))
        st.configure("TNotebook.Tab", padding=(16, 8), background=CARD, foreground=MUTED, borderwidth=0,
                     lightcolor=CARD, bordercolor=LINE)
        st.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", TEXT)],
               lightcolor=[("selected", ACCENT)], expand=[("selected", (0, 0, 0, 0))])
        st.configure("Accent.TButton", background=ACCENT, foreground="white", font=(FONT_MED, 11),
                     padding=(24, 10), borderwidth=0, focuscolor=ACCENT)
        st.map("Accent.TButton", background=[("disabled", "#B7C0D8"), ("active", ACCENT_DK)],
               foreground=[("disabled", "white")])
        st.configure("Ghost.TButton", background=CARD, foreground=TEXT, padding=(12, 6), borderwidth=1,
                     bordercolor=LINE_2, focuscolor=CARD)
        st.map("Ghost.TButton", background=[("active", BG)])
        st.configure("Link.TButton", background=CARD, foreground=ACCENT, padding=(6, 0), borderwidth=0,
                     font=(FONT, 10), focuscolor=CARD)
        st.map("Link.TButton", background=[("active", CARD)], foreground=[("active", ACCENT_DK)])
        st.configure("Treeview", rowheight=30, fieldbackground=CARD, background=CARD, foreground=TEXT,
                     borderwidth=0, font=(FONT, 10))
        st.map("Treeview", background=[("selected", ACCENT_LT)], foreground=[("selected", TEXT)])
        st.configure("Treeview.Heading", background=CARD, foreground=MUTED, font=(FONT, 10), relief="flat",
                     borderwidth=0, padding=(4, 6))
        st.map("Treeview.Heading", background=[("active", CARD)])
        st.configure("Horizontal.TProgressbar", troughcolor="#E9EBEF", background=ACCENT, thickness=4,
                     borderwidth=0, lightcolor=ACCENT, darkcolor=ACCENT)
        st.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])        # no arrows
        st.configure("Vertical.TScrollbar", background=LINE_2, troughcolor=BG, bordercolor=BG, arrowsize=10,
                     lightcolor=LINE_2, darkcolor=LINE_2, gripcount=0)
        st.map("Vertical.TScrollbar", background=[("active", FAINT)])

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
    def card(self, parent, step, title, icon=None, sub=None):
        outer = tk.Frame(parent, bg=LINE, padx=1, pady=1)
        f = ttk.Frame(outer, style="Card.TFrame", padding=(16, 12))
        f.pack(fill="both", expand=True)
        head = ttk.Frame(f, style="Card.TFrame"); head.pack(fill="x")
        if icon:
            tk.Label(head, image=self.img[icon], bg=CARD, width=20, anchor="w").pack(side="left", padx=(0, 8))
        ttk.Label(head, text=title, style="H.TLabel").pack(side="left")
        if step:
            ttk.Label(head, text=step, style="Step.TLabel").pack(side="left", padx=(8, 0), pady=(2, 0))
        if sub:
            ttk.Label(f, text=sub, style="Muted.TLabel").pack(anchor="w", padx=(28 if icon else 0, 0), pady=(2, 0))
        body = ttk.Frame(f, style="Card.TFrame"); body.pack(fill="both", expand=True, pady=(12, 0))
        return outer, body, head

    def _build(self):
        # header
        hdr = tk.Frame(self, bg=CARD); hdr.pack(fill="x")
        tk.Frame(self, bg=LINE, height=1).pack(fill="x")
        tk.Label(hdr, image=self.img["mark"], bg=CARD).pack(side="left", padx=(20, 10), pady=12)
        tk.Label(hdr, text=APP, bg=CARD, fg=TEXT, font=(FONT_MED, 14)).pack(side="left")
        tk.Label(hdr, text="Sort exported files into archives or folders, named and ready to send",
                 bg=CARD, fg=MUTED, font=(FONT, 10)).pack(side="left", padx=(16, 0), pady=(3, 0))

        self._footer()
        main = tk.Frame(self, bg=BG); main.pack(fill="both", expand=True, padx=20, pady=16)
        main.columnconfigure(0, weight=5, uniform="c"); main.columnconfigure(1, weight=4, uniform="c")
        main.rowconfigure(0, weight=1)
        left = self._scroll_column(main)
        right = tk.Frame(main, bg=BG); right.grid(row=0, column=1, sticky="nsew")

        # 1 source
        c, b, _ = self.card(left, "Step 1", "Choose a folder", "folder"); c.pack(fill="x")
        row = ttk.Frame(b, style="Card.TFrame"); row.pack(fill="x")
        e = ttk.Entry(row, textvariable=self.v["folder"]); e.pack(side="left", fill="x", expand=True)
        e.bind("<Return>", lambda _: self.scan())
        ttk.Button(row, text="Browse", style="Ghost.TButton", command=self.browse).pack(side="left", padx=(8, 0))
        opt = ttk.Frame(b, style="Card.TFrame"); opt.pack(fill="x", pady=(12, 0))
        ttk.Checkbutton(opt, text="Include subfolders", variable=self.v["recursive"]).pack(side="left")
        ttk.Checkbutton(opt, text="Include existing archives (.zip, .rar …)", variable=self.v["include_zips"]).pack(side="left", padx=24)

        # 2 types
        c, b, head = self.card(left, "Step 2", "File types", "files"); c.pack(fill="x", pady=(12, 0))
        ttk.Button(head, text="None", style="Link.TButton", command=lambda: self.tick_all(False)).pack(side="right")
        ttk.Button(head, text="All", style="Link.TButton", command=lambda: self.tick_all(True)).pack(side="right")
        self.types = ttk.Frame(b, style="Card.TFrame"); self.types.pack(fill="x")
        ttk.Label(self.types, text="Choose a folder to see its file types", style="Muted.TLabel").pack(anchor="w")

        # 4 mode
        c, b, _ = self.card(left, "Step 4", "How to pack them", "grid"); c.pack(fill="x", pady=(12, 0))
        mode_card = c
        grid = tk.Frame(b, bg=CARD); grid.pack(fill="x")
        self.mode_tiles = {}
        for i, (key, title, desc) in enumerate(MODES):
            t = tk.Frame(grid, bg=CARD, highlightthickness=1, highlightbackground=LINE_2, cursor="hand2")
            t.grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0 if i % 3 == 0 else 8, 0), pady=(0, 8))
            grid.columnconfigure(i % 3, weight=1, uniform="m")
            l1 = tk.Label(t, text=title, bg=CARD, fg=TEXT, font=(FONT_MED, 11), anchor="w")
            l2 = tk.Label(t, text=desc.replace(chr(10), " "), bg=CARD, fg=MUTED, font=(FONT, 10), justify="left",
                          anchor="nw", wraplength=190)
            l1.template, l2.template = title, desc.replace(chr(10), " ")
            l1.pack(fill="x", padx=12, pady=(12, 0)); l2.pack(fill="both", expand=True, padx=12, pady=(4, 12))
            t.bind("<Configure>", lambda e, lab=l2: lab.configure(wraplength=max(80, e.width - 26)))
            for w in (t, l1, l2):
                w.bind("<Button-1>", lambda _e, k=key: self.v["mode"].set(k))
            self.mode_tiles[key] = (t, l1, l2)
        self.mode_opts = tk.Frame(grid, bg=CARD)                 # options for the selected mode
        self.mode_opts.grid(row=1, column=2, sticky="nsew", padx=(8, 0), pady=(0, 8))
        self.v["mode"].trace_add("write", lambda *_: self.paint_modes())

        # 3 archive format (shown above the modes, whose names follow it)
        c, b, head = self.card(left, "Step 3", "Save as", "archive"); c.pack(fill="x", pady=(12, 0), before=mode_card)
        self.fmt_hint = ttk.Label(head, text="", style="Muted.TLabel")
        self.fmt_hint.pack(side="right")
        grid = tk.Frame(b, bg=CARD); grid.pack(fill="x")
        self.fmt_tiles = {}
        for i, fmt in enumerate(FORMATS):
            ok = format_ok(fmt)
            t = tk.Frame(grid, bg=CARD, highlightthickness=1, highlightbackground=LINE_2,
                         cursor="hand2" if ok else "arrow")
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            grid.columnconfigure(i, weight=1, uniform="f")
            l1 = tk.Label(t, text=fmt, bg=CARD, fg=TEXT if ok else FAINT, font=(FONT_MED, 11))
            l2 = tk.Label(t, text=FORMAT_INFO[fmt] if ok else MISSING_INFO[fmt], bg=CARD,
                          fg=MUTED if ok else FAINT, font=(FONT, 9))
            l1.pack(padx=4, pady=(8, 0)); l2.pack(padx=4, pady=(0, 8))
            if ok:
                for w in (t, l1, l2):
                    w.bind("<Button-1>", lambda _e, k=fmt: self.v["archive"].set(k))
            self.fmt_tiles[fmt] = (t, l1, l2, ok)
        self.v["archive"].trace_add("write", lambda *_: self.paint_formats())

        # 5 options (tabs)
        c, b, _ = self.card(right, "Step 5", "Options", "sliders"); c.pack(side="bottom", fill="x", pady=(12, 0))
        nb = ttk.Notebook(b); nb.pack(fill="both", expand=True)
        nb.add(self.tab_naming(nb), text="Naming")
        nb.add(self.tab_output(nb), text="Output")
        nb.add(self.tab_extras(nb), text="Extras")

        # preview
        c, b, head = self.card(right, None, "Preview", "list"); c.pack(fill="both", expand=True)
        ttk.Button(head, text="Expand all", style="Link.TButton", command=lambda: self.expand(True)).pack(side="right")
        ttk.Button(head, text="Collapse", style="Link.TButton", command=lambda: self.expand(False)).pack(side="right")
        tv = ttk.Frame(b, style="Card.TFrame"); tv.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tv, columns=("type", "n", "size"), show="tree headings", height=4)
        for c, t in (("#0", "Output"), ("type", "Type"), ("n", "Files"), ("size", "Size")):
            self.tree.heading(c, text=t, anchor="w" if c == "#0" else ("e" if c == "size" else "center"))
        self.tree.column("#0", width=280); self.tree.column("type", width=60, anchor="center", stretch=False)
        self.tree.column("n", width=50, anchor="center", stretch=False); self.tree.column("size", width=80, anchor="e", stretch=False)
        sb = ttk.Scrollbar(tv, orient="vertical", command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        self.tree.tag_configure("out", font=(FONT_MED, 10), foreground=TEXT)
        self.tree.tag_configure("file", foreground=MUTED)
        self.summary = ttk.Label(b, text="", style="Muted.TLabel")          # packed before the list so it never gets cut
        self.summary.pack(side="bottom", anchor="w", pady=(8, 0), before=tv)
        tk.Frame(b, bg=LINE, height=1).pack(side="bottom", fill="x", pady=(8, 0), before=tv)

        self.paint_modes()

    def _scroll_column(self, main):
        """Left column inside a canvas: scrolls only when the window is too short for it."""
        wrap = tk.Frame(main, bg=BG); wrap.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        cv = tk.Canvas(wrap, bg=BG, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview)
        inner = tk.Frame(cv, bg=BG)
        win = cv.create_window(0, 0, window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)

        def sync(_=None):
            cv.itemconfigure(win, width=cv.winfo_width())
            cv.configure(scrollregion=(0, 0, 0, inner.winfo_reqheight()))
            if inner.winfo_reqheight() > cv.winfo_height() + 1:
                if not sb.winfo_ismapped():
                    sb.pack(side="right", fill="y", padx=(8, 0))
            elif sb.winfo_ismapped():
                sb.pack_forget(); cv.yview_moveto(0)
        cv.bind("<Configure>", sync); inner.bind("<Configure>", sync)

        def wheel(e):
            if sb.winfo_ismapped():
                cv.yview_scroll(int(-e.delta / 120) or (-1 if e.num == 4 else 1), "units")
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            cv.bind_all(seq, lambda e: wheel(e) if str(e.widget).startswith(str(wrap)) else None, add="+")
        return inner

    def _footer(self):
        ft = tk.Frame(self, bg=CARD); ft.pack(fill="x", side="bottom")
        tk.Frame(ft, bg=LINE, height=1).pack(fill="x")
        inner = tk.Frame(ft, bg=CARD); inner.pack(fill="x", padx=20, pady=12)
        self.btn = ttk.Button(inner, text="Create package", style="Accent.TButton", command=self.run)
        self.btn.pack(side="right")
        ttk.Checkbutton(inner, text="Open output folder when done", variable=self.v["open_after"]).pack(side="right", padx=20)
        stat = tk.Frame(inner, bg=CARD); stat.pack(side="left", fill="x", expand=True)
        self.status = tk.Label(stat, text="Ready", bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w")
        self.status.pack(fill="x")
        self.prog = ttk.Progressbar(stat, style="Horizontal.TProgressbar", maximum=1.0)
        self.prog.pack(fill="x", pady=(4, 0), padx=(0, 20))

    def _row(self, parent, label, widget_fn, hint=None):
        r = ttk.Frame(parent, style="Card.TFrame"); r.pack(fill="x", pady=4)
        ttk.Label(r, text=label, style="Card.TLabel", width=15).pack(side="left")
        w = widget_fn(r); w.pack(side="left", fill="x", expand=True)
        if hint:
            ttk.Label(r, text=hint, style="Muted.TLabel").pack(side="left", padx=(10, 0))
        return w

    def tab_naming(self, nb):
        f = ttk.Frame(nb, style="Card.TFrame", padding=(4, 12, 4, 4))
        self.prefix_entry = self._row(f, "Name prefix", lambda r: ttk.Entry(r, textvariable=self.v["prefix"]),
                                      "e.g. FileSortZip")
        self.suffix_entry = self._row(f, "Suffix / version", lambda r: ttk.Entry(r, textvariable=self.v["suffix"]),
                                      "e.g. v2, Final")
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x", pady=5)
        ttk.Label(r, text="", style="Card.TLabel", width=15).pack(side="left")
        self.date_check = ttk.Checkbutton(r, text="Add today's date to names", variable=self.v["add_date"])
        self.date_check.pack(side="left")
        self.naming_note = ttk.Label(f, text="", style="Muted.TLabel"); self.naming_note.pack(anchor="w", pady=(6, 0))
        return f

    def tab_output(self, nb):
        f = ttk.Frame(nb, style="Card.TFrame", padding=(4, 12, 4, 4))
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x", pady=4)
        ttk.Label(r, text="Save to", style="Card.TLabel", width=15).pack(side="left")
        ttk.Radiobutton(r, text="_Packaged in the source folder", value="inside", variable=self.v["out_mode"]).pack(side="left")
        ttk.Radiobutton(r, text="Somewhere else", value="custom", variable=self.v["out_mode"]).pack(side="left", padx=12)
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x", pady=4)
        ttk.Label(r, text="", style="Card.TLabel", width=15).pack(side="left")
        ttk.Entry(r, textvariable=self.v["out_custom"]).pack(side="left", fill="x", expand=True)
        ttk.Button(r, text="Choose", style="Ghost.TButton", command=self.pick_out).pack(side="left", padx=(8, 0))
        self._row(f, "If it exists", lambda r: ttk.Combobox(r, textvariable=self.v["conflict"], state="readonly",
                  values=["Add number", "Overwrite", "Skip"], width=18))
        self._row(f, "Compression", lambda r: ttk.Combobox(r, textvariable=self.v["compression"], state="readonly",
                  values=["Maximum", "Normal", "None (fastest)"], width=18), "PNG/PDF barely shrink")
        return f

    def tab_extras(self, nb):
        f = ttk.Frame(nb, style="Card.TFrame", padding=(4, 12, 4, 4))
        r = ttk.Frame(f, style="Card.TFrame"); r.pack(fill="x", pady=4)
        ttk.Label(r, text="README", style="Card.TLabel", width=15).pack(side="left")
        ttk.Checkbutton(r, text="Add README.txt with file list inside each archive", variable=self.v["readme"]).pack(side="left")
        self._row(f, "README note", lambda r: ttk.Entry(r, textvariable=self.v["note"]), "colours, usage")
        e = self._row(f, "Exclude names", lambda r: ttk.Entry(r, textvariable=self.v["exclude"]), "*proof*, *.tmp")
        e.bind("<FocusOut>", lambda _: self.scan()); e.bind("<Return>", lambda _: self.scan())
        return f

    # ---------- behaviour
    def paint_modes(self):
        cur = self.v["mode"].get()
        for k, (t, l1, l2) in self.mode_tiles.items():
            on = k == cur
            bg = ACCENT_LT if on else CARD
            t.configure(bg=bg, highlightbackground=ACCENT if on else LINE_2, highlightthickness=2 if on else 1)
            l1.configure(bg=bg, fg=ACCENT if on else TEXT); l2.configure(bg=bg)
        # options that only matter for this mode live next to it
        for w in self.mode_opts.winfo_children():
            w.destroy()
        box = self.mode_opts

        def small(text):
            tk.Label(box, text=text, bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w", justify="left").pack(
                fill="x", padx=4, pady=(8, 4))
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
            self.naming_note.configure(text="The prefix starts “by type” and “package” names"
                                       if tag_ok else "Sorted files keep their own names")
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
            t.configure(bg=bg, highlightbackground=ACCENT if on else LINE_2, highlightthickness=2 if on else 1)
            l1.configure(bg=bg, fg=ACCENT if on else (TEXT if ok and used else FAINT)); l2.configure(bg=bg)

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
            ttk.Label(self.types, text="Choose a folder to see its file types", style="Muted.TLabel").pack(anchor="w")
            self.files = []; self.preview(); return
        self.files = self.pk.scan(d)
        counts = {}
        for p in self.files:
            counts[ext_of(p)] = counts.get(ext_of(p), 0) + 1
        prev = {k: v.get() for k, v in self.ext_vars.items()}
        self.ext_vars = {}
        if not counts:
            ttk.Label(self.types, text="No files in this folder", style="Muted.TLabel").pack(anchor="w")
        row = None
        for i, (k, n) in enumerate(sorted(counts.items())):
            if i % 6 == 0:
                row = ttk.Frame(self.types, style="Card.TFrame"); row.pack(fill="x", pady=(0, 4))
            v = tk.BooleanVar(value=prev.get(k, k not in self.s.get("unticked", [])))
            v.trace_add("write", lambda *_: (self.preview(), self._save_soon()))
            self.ext_vars[k] = v
            ttk.Checkbutton(row, text=f"{k}  {n}", variable=v).pack(side="left", padx=(0, 20))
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
                                       else f"{fmt} {FORMATS[fmt][2]} – not installed"),
                                 foreground=MUTED if ok or folders else ERR)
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
            self.summary.config(text="Nothing selected")
        else:
            where = self.pk.out_dir(folder)
            self.summary.config(text=f"{len(files)} files, {human(tot)}  →  {len(items)} "
                                     f"{'folder' if folders else 'archive'}{'s' * (len(items) != 1)}\nSaved to  {where}")
        needs_archive = any(k == "zip" for k, _, _ in items)
        if needs_archive and not ok:
            self.summary.config(text=f"{fmt} is not installed – pick another format in step 3")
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
            self.summary.config(text="No subfolders with matching files")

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
            self.status.config(text=f"Error: {err}", fg=ERR)
            messagebox.showerror(APP, f"Something went wrong:\n\n{err}")
        else:
            out, made, skipped = res
            self.prog["value"] = 1.0
            msg = f"Done – {len(made)} created in {out}"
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
