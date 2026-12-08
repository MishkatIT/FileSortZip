"""
FileSortZip  -  organize & zip files by extension, ready for delivery.

Double-click to open, drag a folder onto the shortcut, or right-click a folder
("Open in FileSortZip") after running install.ps1.
Settings are remembered between sessions (%APPDATA%/FileSortZip/settings.json,
~/.config/FileSortZip on macOS/Linux).
Originals are never deleted unless you choose "Move" when sorting into folders.
"""
import os, sys, io, queue, json, shutil, zipfile, tarfile, tempfile, fnmatch, threading, subprocess, datetime
import re, platform, webbrowser
from collections import Counter
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP = "FileSortZip"
VERSION = "1.0.0"
DEVELOPER = "Mishkatul Islam"
DEV_LINKS = {"GitHub": "https://github.com/MishkatIT", "LinkedIn": "https://www.linkedin.com/in/miskat141/"}      # shown under the developer's name in About when filled in
REPO_URL = "https://github.com/MishkatIT/FileSortZip"            # project page, shown in Help once the repository is public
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
ACCENT, ACCENT_DK, ACCENT_LT = "#2F4B9A", "#243B7A", "#EEF1FA"      # indigo: packing, selection, main action
TEAL, TEAL_LT = "#0E7C74", "#E2F3F1"                                 # teal: input steps, progress, done
AMBER, AMBER_LT = "#A86812", "#FBF1E0"                               # amber: output, settings, notes
OK, ERR = TEAL, "#B42318"


def rounded(w, h, r, fill, outer, border=None, bw=1.0):
    """Anti-aliased rounded rectangle as a PhotoImage (tkinter has no rounded corners of its own)."""
    def inside(x, y, inset):
        rr = max(r - inset, 0.5)
        cx = min(max(x, inset + rr), w - inset - rr); cy = min(max(y, inset + rr), h - inset - rr)
        return (x - cx) ** 2 + (y - cy) ** 2 <= rr * rr and inset <= x <= w - inset and inset <= y <= h - inset
    hexrgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    F, O = hexrgb(fill), hexrgb(outer); Bc = hexrgb(border) if border else F
    ss = (0.17, 0.5, 0.83)
    img = tk.PhotoImage(width=w, height=h)
    rows = []
    for y in range(h):
        row = []
        for x in range(w):
            co = ci = 0
            for dy in ss:
                for dx in ss:
                    px, py = x + dx, y + dy
                    if inside(px, py, 0):
                        co += 1
                        if not border or inside(px, py, bw):
                            ci += 1
            co /= 9; ci /= 9
            c = [O[k] * (1 - co) + Bc[k] * (co - ci) + F[k] * ci for k in range(3)]
            row.append("#%02x%02x%02x" % tuple(int(round(v)) for v in c))
        rows.append("{" + " ".join(row) + "}")
    img.put(" ".join(rows))
    return img
FONT = "Segoe UI" if sys.platform.startswith("win") else ("SF Pro Text" if sys.platform == "darwin" else "DejaVu Sans")
FONT_MED = "Segoe UI Semibold" if sys.platform.startswith("win") else FONT   # weight 600 for titles only

ICONS = {   # 28px section badges + 16px check/radio marks, PNG base64 (drawn for FileSortZip)
    "folder": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAIAAAD9b0jDAAADHElEQVR42rWWy4tcRRTGzzn1uN232+k4QRBREkREXImRIIp54MJFFm6F8S8QUfwLZiMu3LsRdy4VEhA1GsgiIiKMZEZRgogwMzFEhJn0+956fS6u097p7pm0TlLc1aXqV1XnfN85xQBob/gUB94XMYSUaLGhRRpKt40xoiY/eQLtubLrygQwM9OiA0QAhLljsyWb7YPulOOec+o/0KZHBJasXc6aRCTVGY9IJCLF3HOu50oiEp9S15VHJE64XVf6lPTAuwTIfmgCADAziIjAxLLYrgkYeKeLEKbmx5SaxlqtqhQyEYiGrgTRXcHMVISgAxLXJoPowTz/5c/bWzs7FRcEYX7usRNClGr626Ps24iJA5KeOnxDm4/Xvl+9/PnucMjMFTGG8ObZl9+78Gq3GE9F36c0e/x/oQCMUnfGo3evfNkvioc7HSsqEYR4dzz68Ltvnj9x8oWTj+86N4kvCMt5q0rAfCgzhxiX89Yzjzx65aeNlTPn3z57/q/B4Hje+uDba+9//cU7lz7NrU1AhRTmblGsnDq9+sqFoSvrmdRT9lDMIpJSahpzPG+lBKv1Wy+dW9vavPrrDREBgYgA0koJ8yfrP7zx4pljzaaPcRJfPdd2VXx9jAFACEapj157/frNbRCYOAItY9dv3Vy9/FlD69ns6UP1wUwkzCFGo9S5J56cOLKTNZgppIS5VWYRSTNzAvplAQIRR4AIQ+cOkq1e0IL8jyR5z5FyiMf03GpWKSztfbNenJXRYVBh1iIEWK3b2o5tMCJTcwLQzrKGMSCae149RRx5tzMaNlrtiz+ur21v+phmVwGkRe4U47bNRt5PlDvfUUpk7P3tXq8oi43tzY3ff6ODAgcipYjw7FNPH2s2fUr1IsBb/W49WLmx1//Y/urGz01jq7UHpaMK+sqp0w+1HyiCr8eBbw36HnFSqAA0jMmtPSQPdVH0yyLUvASCYaUbWjsXJ9sw89j7oXOLV/v6xQFqGK3bxg68m0qX/N/uIsxtY8WIdGwWF7rs3Rtqx2ZGRIhoyWZL1h6RW7XoqvXfz8fEvX32/A2STsyZKW4dqwAAAABJRU5ErkJggg==",
    "files": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAIAAAD9b0jDAAADN0lEQVR42rWWS49UVRDHq+o8bl9susmgghNhYhQYEhMTw9KN4mvrgo1x49ovIMb4FdiQ6BcwukFJ1LCAxISlMZk4bEDiSmkg0YG+3X3veVa5aKdpe7qvY9DKWVXO+aUep/7noIjArkXO4xhdTokZ9meaqKN01xhDaubEGbQKfhg8iyAiwn5NAESEEPu26Nnib9Ad31QhqH9BW7Qs0rN2rSgBgKYxPiYRABRiFUIVPADoyDwMvp04X/dHhdtzRCEOgy+10eMYWIRWQAUARIxSC04ESMwisoBmkXEM2qW0KkoBUIhKqd8nYwKURzFCZjlUllbrkNI8FxFcSjoJI6zMXRF9cuWbr7a3DhYd3i0CIjYhbh458tm5d/udMgnPziNgEtYru8msiO6PqkvbWxMfHtQN5wwIAIhET1h7/fat7cGdN0+dHnq30BK9qjOlMf2yRMB+pxw2zYV3zp05tlEHDwCDavjRt5ddilYpWToRe10sUhqz9duv136+CQAuxkLrm/fv5Zx36snLx46/cXLzY6LMLKvGbG+Mmmjk3AeXvvzl7l1AQGMU0qffX4XMYI229vP33i+NkZXMZZESYh2ji7Hb7b60/my3KBJno1RivjEYPHR15ZxGahOEpV5C1ETj4M+//tbZk5vDpulo/Uc9efXihcxMiO16o1uUAgFcjGPvJ8EnzpMQpgkfLIr2CaT2iUZEmlsAoJC+vvHTOHit1NLxbYt0Xtn+MhAB0Up98eMPqEhyWjXc/wDVSEap6dKkECBzfuWFE4bUi+vrZ45vTJaJkW5JHAFG3u3U9cg1VuuHTQMAIefzZ99+7cSpUfAhRV5WgSVQBGCRJoYDtvjwu8sKaVetoImRRYaungRf+caS2lf6iBiZD5Xl5tNHr9++5WLMwjOxEJFn+r3n1p5MzC1XFQfjUZQ8L1QiYrV+UNfbgzu7SipTUQ4pbawdfv7wU3UMS7skIAYV7rimCn5hh4hoUqU1CxWbcl1a2XcW6dkCQ8736vFSoWIRmBdggKnUU+vNP3qgS4aob4u8p4mIqIgU4mwRoiJqIWaRvi0MEQFAzxY9a7PI47ym0yd6+vT/n5+J//bb8yfk8drMwMkNtAAAAABJRU5ErkJggg==",
    "archive": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAIAAAD9b0jDAAAC5ElEQVR42rWWPW8dRRSG33NmZnfvrn1tR1Eglm8QFICgIBYBQgFNaEGICkSBKKDnPyDlD0SioIrSUNGidOCCAiELiCgSIiGkJNIFhBRf79fszDkUJv64Xq8NCaecnXn2PZ8zpKp4YCFq3UrXaZS9xWEzTM7RKGVraHeRdqFVI2UdVQEC4aSmABREKEYmz/gAdFbGqhFm/GcTQZ7xYmEA8I7GhyQCYP6HA4Bj1LKOD0nc5ZZ1jFFt3YoqiOZ80f0JPNrImAMnVVG3Yn3Xc3ihSJzFMViCCrarMPd736mNovtlqqpz5vrG7Vu//pkmdkBvjLI8Hr156RlreXcXEaKonRNvjNmatZc/25j+MXPODIglgu/iU+dWLq5PtkvPvCfNHt4qoqPMnlrOnWUi0h6/IapEVFVe+trE9tSzIkQRkdZL3UbqK/jEcZa6LsrxUCKEIMvjdHJ2afPGvbWzS09OVkKQOWbizN3p1m93759eyc+tLvtO6GD12EMyNUnceCHd2vZvvfHsJx9eqFskCVQAgBjeY5TiyrXNT698c3F9bbI6Lqtuf0CPcl/lQUl0Ub/dvHP1yx+sYQAhygfvnH/95TXfRQBE1JtJO9jO6gx9/sX3X339y0KRANguvffh0quT4QoegjJRFHz83kvFKHn+6TMAfr71+/tvvxAFPDjIhqBECBHrzz3+yvk1Y3YKHt6HEOfb+l9AVSGiVd01Pu7EjggSJUvNcAfbIzSSKpzjUUpFnhjD+7tzlJJzPMC1vcO89WFpMb2+cfvGzWkX5OBwgLN8bzpbWkxFTgZVhTW0emZ8f9b8dHP63Y936FD8VDXLbNvEEKU3uNYwhbg3qJip9fGjd1987HRBADGht/mBpg2vXXgixnk/rCGalaFqej4UhcVgNojQtNq0Ye5snjGFIH9thb68y/Fzn4kP+X9qbElVq0Zm5SO4pkSwWJg8YwaQZ5xnfAJlx1/RO1f///mYeLTPnr8BKLCiMav7xfoAAAAASUVORK5CYII=",
    "grid": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAIAAAD9b0jDAAADt0lEQVR42rVWz2tcVRQ+59773n1vXmaSJpo0RUnATAilVBfBTSRaaCCYhSIoiLi0f0DEncsWcSPSldCNij9oF4EKDRWEVsV2Y6CBaqEDWipCbNqZaaZv7vtx7zldTDKdzIwaTD281Xn3fHz3nO+cc5GZYcesY5NSnrOjR85/NinQ8zDUQklsO7EN2kwoNo4ZAAFhr8YAwIAIUSgLgdgF2ohdMyEh4D8bERQCUYwkAIgWx30iAoAQ2zgAIJzj2Lh9IrZxY+OcY2VSYgbcnUVmbiUXuB2AAEA9BWz5OwLBpKSyvPscM2itlBC0U0MhMEksMUcFr10GRARgk9iu8Cxn5Yg7aTKz1mr9140zZ3/2lJQC42Z2uDx64s3ZQKuVizdWL98ciHwAeBBnS8emX1mYSVKLOxCI4IhVL00p8MzZtUtXfvc80TT5UCn4ae323OzEkfLo6c+u1uomySwABL767Y/q/POTxQFtLXUyU32kx+Ap4Xli4YWpozNjX55fr9YNMxNzoJXW6u3XngOAcxeuB1pRvzbpX3UpsWnyozMH33r1WYFIBC15CMAktYvz5cX5cpJa8Td9ovqCxs18qBh8cf7a19+sZ5aIKcuJGUyaFyN/+dQqABQj36Q5ub0xFQiHp540ma3VzZ17cbXeHB2JxkeLgZZTkyP1reRuzdytmfpW8szESKmonaMuReKdatYDio7ol8omMwvE3Lrx0eJTB0vEvNVIK7eqnhIAkFsqTw4PloI8d7gbtQ8oAGhfppkjYkBg4kB7xOQca192CjMMVJY75n/LKRFHBW/l2xunP70aaIWAJs3LkyMfvLcwPBR++MmPq5crnTp99525PO++vugrqdVLN2t1U62bP//aynN3Ze125VbVJHb1+0qW2Y3NxsZmI8vsxR8qtXqilOgi219SA5GfZPaNpSNfffx6FPraV0ohABRDP7Pu5PLxk8vHM+ui0Md+AI9jOu1Rpw/iLPDVuQvXP1+5Voz8NLPWMgA0TOYr+f5H3wGAr2RsMqY9M106Nj0yXHhiuPD0+GCg1dzsRHlyOAzUyy9Nh4F3aKx0aKwUBt7ii+UDQ0FX4wMA3qvn1nGXV/uydj9pDTAiLg1opYRzLCXW7puWKpn5wGBIxJ3tzwxKIjZi20yod0grKVqjGwGs2x7kzKDUo8v1cmSGQiBUqIVJuxODiNZxe+4jbq8GRLCWOo5BTyCEWggpMQolUZ/f7W8v/tZCjUIpJQoAKASiEAiifcmotaJbq///fEw83mfPQ9vSCS0WPdrbAAAAAElFTkSuQmCC",
    "sliders": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAIAAAD9b0jDAAADrUlEQVR42rVWXWtcVRRd+3zcO7lJZiZNLDSptmlritT6mfjSILQPPlalIqX+BMF/YCn+BME/oFgEEc2jD0aUCNYgrdAiJpFMxQw2nSQzk+ncufees7cPk8SZpG0So/vxsu+666y179qHRASbJT6TrC6uJeywtyJlyOTI5knbfx5ugXJS46QKYRABhL2WQASkVFhUYaELlOMVTmsgjX9d4lVQUD2DANQGx7QGMjhIkeG0xkkNgBLOOKmCNCAHAoWANCdV4UxJWofwXt9jz+wg8pgOSetGXGubLSIMAdD5JWq7YaMCtOXWuktb1PaTQKQ6O8W1jLADdYHasBdKQdkuQYjAXLrxRbX829OTV3qPjMFnYAdml8adbcLOdHMUHeTmZ66X73w7NPoS+2xLLmVsc6089/0nWRyXb08fH78owpXSreEz50+eu+w3iG8iZ7XSFiQp45LGV1cnH1RWoDsEIECgNKKBJ7QJWo3VZD0mDfHoHRp844MZE/Z1nth0Mmd2Niq+fOn9xZ++tLl+Yae0AcAuI21d0lievxG34sLwqaNnnxHhrNUYfeVNGxV99iimm3xNTx42RBbD9vjGKgDddwhZC0R/zE5Vy3Onzl2ODo/CpQh6kCUurm9zpRtURNmwVa/U7y0Unzx7f/7Hnz+/BmD87WtDJyY4a9kor7TNWg2fJUqb+l8L/YdP5PJDnCV4lKYgJeKnP3ynUrrZO/hU2ljxWQJA2zCIiiIszIAQKRCR0s3VpcHjL1x471MivRka2zTdNBqkOEsalbsQ0TYHII3Xk2ZNmImISG2MNSlxKUhBtufPzuMHSWNtpXRLB1GjUrrz9UcAzrz2bmF4zNiQvU/j9h9IILB3g8eeD/sGOEuxm1H9CHoBDRiJ70GEoiPJytzCzPXi8OmRiUuAwgY9h/SBi9e3GbVz+Hvmv/t46fb00OiL7DNlAoiA6O7s1PLvv9hcMPbqN9HACLtUGVtZvDny7IWTk1d8Gu9/+AVhf0+u75B3aXPtPnugneP7GP63rpZmp0wYgbntnNKmuvRrtTxvc9HR586bXK8wk1IuaR6feH0Pww+YINqcgw1NyNjG8uLCD58Vh08fG79InekFuLS5Pa/d+p/is06lZWe8imgbqlwfvHPxunTHeVf0iZC25OMKJ3V0ZeJD01dYPIFI6cfHuArzioL87ohtPsrsggiAFAV5RcqqsAjx+1nLD8eDeBUWSVkFQIUFFRQg7mB7z6mg0F79/+dl4r+99vwNKgglsQ6trlgAAAAASUVORK5CYII=",
    "list": "iVBORw0KGgoAAAANSUhEUgAAABwAAAAcCAIAAAD9b0jDAAAC8klEQVR42rWWz29UVRTHv+fc+96bTtuZISVINClVlpAACychupGF0ZUpK0Ki/gPG6Mo/wSUbtiRA4gqBFRtIDAtMIybCRhJCTGtigyjUmWmZH/fde78uCnTem7ZObTnLm7xvzvmez/3eJyTxshhy5h36PqPHeCVqxVYkqYlJNg5ficZBOw5aYIQIIBi3CBKimjU0qxdEY+9ZdG2Iwf8uBk3rOjEDQF/06NoQi92U2OjacdAGoIx5HLQgBuCuREGIiYMWY650HTBir4qRrmPp+6NrYQwARA1IkgC3mEMhENFhF+j7ltFDSqJMqnUAvreqNlWbQhVqwJKuIOaI0bve0Jkw+tHlUGy6+NNVkLPN+e7K8v3r307U38hqMwwFeNUkTxd/efPIB4ffOxNcX4Y6K4qSotb31xYufc3gDzXnl+5e+/XmlWwSMWwyOgL+fPjj7PGPbDY1PHFRVIT0tjJ98rNzQCQw15xvLT903bZay+L4Ipr3195uzifVRsgLnUreXhoxgLZaA+C7bTGJmdyHkCMGiGxsSwASSQX5wPc6pa1s6mni1v4BoEkmav56cDurNtLJBqMf4oQipvPkt+kD71Rq+2M+wDaeQjX6/IfznyL6D7+58fvP1+9c+KLaOGhsyiLOoqa7sjwzd/zUl9+JmJehsXmnI9dPpN/5mwyjAUXvIAqWQR/1lGKS4Prr46uaZ0v3XbclajCKafAzh45lU/ti7rDjRUmyHj0j5eGe+97qGItKssWF74E42zzdW1m+d/GrifqBbHo/g3/1LQk19univbeOnjr8/tngev8J/+rC5XX4Ty/dvfbg1tVt4H/yaGH2xMfjwD918vNzIF/A//hR/rwlxpbvvqofdOfe/WQ8+EFbmS4EypbZKAC865ZP/eofDHnJ6XL0yfbMacFAk1ixFQZXIk3UbFAqsqOUFltRSWsQ3bPkF5W0pqKJZg0w7ORZ3sJfBs0aookC0KyuaR30u3udvKb19af/df5M7O1vz78hI6NNuhpiFAAAAABJRU5ErkJggg==",
    "check_off": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAABlElEQVR42s2Ty2pTURiF19qXs9OqvaAoCCIiiBWrYBFpOuqoDyCF4iuIz3AewoeoBqFPIAXBIMaBFygO6tQqKJqkR2OS8y8HKbY5CqU6ccGe/PB9a7MvlESSAoDnL7eumnC2t1uIJHEgklM6VoMTdm8tXHkGQHmeO+Z57lZWVmfk7H6I/nYMIQkCMMYDezMzMzM1rT+8u7h47TVJ4vGT1vrc5UtrJyaDshgAVuF9h8nULfpu6+32u9nj/mbYfNqaTyGtzk7VhimL/g/V1TBl2fDM6VMX3+/s3HEwnUu15J2jlw6FIY0kWYyScMFBGEg2mh6Kj+9EwMCNTvto5C8DQYd/zH8gcN7pb2EJcpL83jM7Mu9IHyR2yrIkwRKAlzS6z6qSYzUyMwrouJPT2Yui+Nb62u15AAOSJYGSrKz92fBLuwgfPn4qJiYnHhAAms1X8z4LD6dnpuayGA5U/v4ZzIR2u/u5UxT3lpdurIc8z129fv3NxsZmvRTWTHa+3/sOsWIwIKYoz9julz8eLS8tbDcaDf8Tj5qwle5Yjh4AAAAASUVORK5CYII=",
    "check_on": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAACc0lEQVR42n2TTYiNcRTGf+f833fu3BnmXoMUI4QFZkKxkO8NkZQkLGSFfBYrZXKTsrChLISysPFZSCg7GxQZnxuxUD4GwzRz587ce9/3/z8WI66heerszu8snuc5AghgAPPWXWg1C+N9JTFzQaiReDUihzjX13Fj66NBpqACBZ25oiUfZ/SUIOuBDMMriOiDxJLdr25teyEAbavPXqxvaN5UHfhuw5GCEMwszjRpUu17ZyTzpW3VmTZV7UAwLDgQ+S8skKSBOHKE4NMoboy8L+1Rp2GiqHPDw4L3xuh8lnI5QUQFzAg6RVGSocu1iiOlq7uflUumcv30BmbPGMdAOUFVBbFEzVRq4ST1v49ETukpVlgwdwKFfYtJfeBbdz9xpJgZBqK18EA5oTmXpVpNiSKlt1RlckuOc8fWYAa7Dt/l/Yce6mKH/bJbAVSFgXLKnJnjuHVuI5vXtvLpS5HR+XpOtK8gNzLDjvbbPH3dSb6pHh/+hBUBmEEUCd9+9NPZ1Uf77kVUKimrl09j1vSxFE7e51HHR5rzWdI0/OWRiqiZGXWx48PnIlsO3OTVm68cPbCMBXNbOH72IeevPac59y8siEUB7xRnIRgjGmOKpQo7Dt3h4M6FdPeUOX/1GWNGNZD6MDRdM8xF6qUXZwJ4781l62N6S1X2H72HqNCYjTGzoZW0Qd+lV6uNo54E7x9HmSZnZon3wTsV3zSizo9siD1m3moHS53LRN5XSipyafAXVp1pc3HmsoqbMfiY/y0khiEIZvY9Tct7X97ZflGgoHAkzF56Iq+5/CZMJoVQxbB/rjiNzcT1SLl4rePenrdsuOJ+Aj65Jd7HgM/rAAAAAElFTkSuQmCC",
    "radio_off": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAACf0lEQVR42oVTTU9TURScc99HbV9LK6JgNbowho1JxTRBUMGoCxMXbgx/wo0xIXGjf8AFib/AjYnp0p1xoREIhVQCDbQExBQEKUGxtH3t633v3eOCFpuIcJY3M5O5c84Q2iaVYm1khHwAWFz8dvFnZa83ZFpsCLGVSFzKEZFiZgIAImIAoBaZmYmIeDI9dwdCjBJowDSNqCBCoyEdX3EexK9u9idet+NBREilUhoAfJ6aHZvNLvNmcZfLFZsbUioppapUa7y9U+L8yneenJ5/v7Cw3nkgwswaEfmfJr6Mxc/Fn/SciviRiAUAos0hA2ApXX9rZ88oFNanu2KBoVwu5wMAJtLzt2azK1y1a5KZlVKKlVLcGrX/yMzMnuc3Vte2+eN45hkACGYW0nVfnO3ughUKiubfQHQQD2g/NDAzNE0YndGQEoKeTk1lu0U6PXfB0LSBsBXgpu3/TlOUwtYJxGKx0w2Wd4VUfm8wFAyZpt7E0FEaYAZ0XeewFWLfVwnBSgkhxLHEw9wwkRCmFthw6k7Ddb3WPRxDBJRSVKs7ZBAVhGm6S05DLts1CQDqaPsMAFy1HSqVSg7p+geRTCZd0ujl7u8KuZ7nt9I+nEwA4O1V6uRK781Q/9VlLZVKaQ/u38vmlr7e0PTA5YgVkEKIgyPiv2tkInibxV/G2vrmjhmJPjp/5mSdWuWYyec7ZVm+i/f0DEY7gugIB5VhGAwAnu+TbddFuepg40ex6Lrew+HBvhlmFtRejEwmYzieMSoEPbasUDxsWSACanUH5bJte77/lqX7fHg4ucXMgojUP20EgGx2tdtxndt2vdFn6BrrhlYAYfz6tSu5JlYQkQKAP769azcMcbmKAAAAAElFTkSuQmCC",
    "radio_on": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAADMElEQVR42o2TX0xTdxzFz/d3y73XVpl0MIcTNbJZAkbBLVkgaxyCzgyVxKXgzHggZDxsiTExRl7MDVm2V5NlCzJc3CA417IHqE6HTjNhkWhl7sUuDTGolcuA8e+W0t62v+8eGIrby05y3s45T59DWCGfz68EAnUZADj00cVN0T+nPCRUztY0s7/r0H0ikgDTUpoYAOhZnQkgLvd17p6eSZxI2qlyTXO8ABBSqVSCSAm7s7XPQ72N3/CK/NKAz68gUJcp3d9x2orjWFlJPirffBnbPS+xQyFERmfo1+Fx3AyZEJzs37Bh7fv9X9dNA0zw+fwKAGx/t/30jtrv+MuuUDqdTqeZWfIzSWbOXP5lxPYe6eHivW1DPsOv4p8uKuq7vIW7O7j9/LC9XAz8GObGk33ceLKPA5fDT5fu/P4kua2mm0v3d7QAgGIYhhgKK2fLSgq2fHr8LUjJ4pMvBvBZ2yDMiRgejc0jeD2CWDyFitcLUJCfLaamLR66Fy31Vn/QKe6NFm1Mpbh8T8V6dihC9F6LoOP735CftxprXCrWuFTk563GVxeGEfw5AmZQza7N0PVVeeNTC1VizFr06LrmLHktFwDo0o0ROHUVGcnP2amruHRjBERA4UY357ldbC2mdgiWLIiI1CwF/1cOh4CiCEiGEGudWjSRtJMjD2fAAGoqCxFP2FAEPed4wkZN5atgZjw252h6Nk6rNMeo8O0q+kMgE7kZMkGAPFjtQfPhnTAnY7AWbFgLNszJGJoP78TB6q0gIh4IRWl+PpbIzdGuAgDeqD3XULTvW742+MBmZpZScs+VMDe1BLmpJcg/XAmzlEtYjE9adnm9n4vfOXMWyxQazKJ4b9tV75EevjX8OPkviJ7C9Ghs1q4/dpG3Vp2ZONB0fh1gCFo+R1VDp9ucTPYJh7PivT2bsM+7WXq2vMhCEB4+maPBu1HRHXyAqb9mx905VDsU+PA2DBa08kjNze1ZITPrxKyV/FjT1PW5bheEIMzMLcKy4gsuZ9aFV9z6qZ+6G0wYhkBrq/zPGwHgwNHedRNR6+15yyqDUFjX1dEctzJw/VzDfQCAwQKtJAHgbzpxtShDY1yPAAAAAElFTkSuQmCC",
    "check_dis": "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAABgklEQVR42s2TwU5TQRSG///MXC+lC4JuiKG3aSpxg0s3vgYb9sYVvsPtO/gQmsZ3YGdMJCHBBYkpCxqxCylSoLTce2d+F6ipQCLKxi85mdX3n8mZOZREkgKAwWC4Gk0Px2djgSBmkVe9nkLg2fLSg/cAlOe5+U6nw36/vxiZvipjWDNYWqvNX7EBAYhRkGL8PDh8d1FNNtqNxg5B4FNv/3Wrla2fjk7lnP0SZvkZKElprW4HB1/2EgtPubvXfzLn/fb9xQU5Rydda/57EIkQQlUG+MOjo5dmCo17SeIE/VH+cQOYGc1MIFtGWin8E6RU2rVp/2WI4Y78DwGC7uDLaHQ3/JtbyQSdgfEkxkgCkbz1gwgSRZ3Yo2Zzazqdfkjn5l2MsSQRgJuLl2clmD8eHY9rHm+MZOHI51+H33aLSklRyZVBrgy4UnJFkCsq+fH5ZFiW4UWWZT2f57m129nHzc3tZyuPl9djVHNyMZ3dn0uikKSpEudGo/PJ29WVrNftdt13GETFKMzpq04AAAAASUVORK5CYII=",
}
WINDOW_ICONS = {   # exact-size window/taskbar icons on a 4px grid, PNG base64
    16: "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAABYklEQVR42pWTMWtUQRRGzzczb30KVmqlxUJiE6ysUmkIpLJMI5jOIl1IaRGwsbISSaGdpfgDbBZCREuxElJokSKdYpPwdt03c69VhKwvcd+BaS7fwJnvMgK4vrlzO6b6BW4rmF0GRDdOCGMU9kuebP98/eybbj1+ulhCHGkwGPrvCc7FCNClGp9OD6OVtWTGbkyDoZ00rYIqMQcnTRvrK0PL492k1lc9Ny5UYfDleP9M9u7VlS6PypvG5aymYFQ4oG75++ubAHx892q2DSGqpOzzSHOw8QGApTf3zsxTyPRiNp9U/N+aL9rCTF4LD3Yc4OvbrV4mdx6+PMdgTk7vpZD9/97nduEkFcD7Wyg7CJKyt4LUVyMUd4cc1Ppeou79hkQttb6npeUni8HCKMTBsJTJ3016xyc6ncVYY2V6aMHW4o+jT7+u3Vh+H9GCjJsykgzJoOO4XGOZj3LbPjr4/Pz7H34rkin/g0VLAAAAAElFTkSuQmCC",
    24: "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAABwUlEQVR42rVWPWtUQRQ9584skfyAxY/OdhVUNggGNoWtf8BOxcJtBEmjIbCxiTZpbJLGOuC/2JUIslsIupU/QFn7RfLe3GMRd3liHtnkvT0wcGHmnjvn3BlmiBMQgC53X6+J2AW0ASkCJBaCBDIH2Kew9XO/N5xxEr2eNSe4EcKlfeXZXQIm9wWJ/wXNJMAZG59T+t2dNPGNAHDl2ZsjZdM2YY3Fd12uRvCMjdXRj4NX67z6ZPs2EEeQCKIi+awGBFJA3o7IsMdIwlUP+aynRijHXjRZB1mqk/wEKZGwTqQQoP/nR9P+qXkvHh3O448fDs7SESJTBR/87DWRSRcvsEBuhF9cwfjxYB633ndOL2BeT0/LeMotsnrs4vUH2/OZ8eHzWtS0Hr6r36IyuyIqnKLyS6ZCD5agoMgZbQkKipyV7kEpigqYI8EQlmKRIxnlg+BUnVZZEoJTlA8Mrk3kLiTUVyFByF1wbRIAbt7bOfJ82gat8fexrvieeWZxdfT10856QK9nze/Hw8CVO0x+jTDSRQo494CJDjdbGUrH3cnT+79Y/La0br1cC8Zdd2yQiudQI4m5GfrJtTX+8nb+bfkDdSHLyxk+kT0AAAAASUVORK5CYII=",
    32: "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAChklEQVR42s2XO2gUYRSFz7n/zEbjphPZCFqkzAoqKmIjQirBQpAUdj6CIAHFQkkhuHZRqwg+ilhKQBCsxRRqJSpYmMXaFAbSaRJ1Zv57LDZI4mtZnF29MAw/M9zHuWcGPqIVXL2rdvbqPtHGAB8BsB1SsuZ5pyGQBYD3gM1SPr1w58rLtfUIgJCARoO1BZtECOdpoaJYQB5RRtACGBLIY4YYpxZqPoFGQyBBjI4GDA+r9sEe2sZNR31lCYAiQPuLyX9WAnKAwfqr8M/LjxYG/RiaTQY0m6oNHboW+quntfwxo2AUjQIpoKSLrZwSsq952DhQ37SY9S/dv/2YW09d3g2kr0AJLgNLm/p3WghGh0gg35ug4Lj1pebZlwiSELodROGwygbzr8V4AnFEeSGK1oPi322pvBDEkcSEbSgKordBeAEC2xIK4U+Tv1p5+sdMF07MrDs/f3C3kzZCAi/dZB29m7DkBjrNl9BVcgOd5St9BXMnn6071+8dbKdAl+3u7Vag7n787fK3V8C6qwCHjlxe1+LczLmuKlI/frO3HminSNc90M4T5f8J24Xjf1uB93gFP9T79wpAPfaAflxBRAQR/okCQjS65k0UXeqFH+gCXVqtOW+UZg0JEeG98AMdQIQbElKaNUm3VOROEfAeOMIhilCRu6RbBIDh/RPX07R6scg+ZSDTEonoF1SgPKkMVPJ86UbzxeSlgNHRsHhg8Mnmd593pmm1rpgTrkiAFEuiIwkOJ2hpWg1FtvyoebjvDLZssRacQgAa3LEnmzRaC049QioJThlAC5DHzOVTb19XJoCGsAbDvuNyfdfEvhDCmHwVz/GXeI4WntNsNsY4Pfdmch2efwPopllCRBT3lAAAAABJRU5ErkJggg==",
}


ABOUT_ICON = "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"


MODES = [   # {A} = chosen format (Zip, RAR, 7Z …), {ext} = its extension
    ("by_format",  "{A} by type",          "One {A} per file type,\nlike NAME_PNG{ext}"),
    ("by_name",    "{A} by name",          "logo.ai + logo.png\n→ logo{ext}"),
    ("package",    "One {A} with folders", "One {A} that extracts into\nfolders by type or name"),
    ("folders",    "Sort into folders",    "No archive, files copied\nor moved into folders"),
    ("subfolders", "{A} each subfolder",   "Each subfolder becomes\nits own {A}"),
]
USES_PREFIX = {"by_format", "package"}
JUNK_DIRS = {"node_modules", "__pycache__", "$recycle.bin", "system volume information", "venv", ".venv"}
MAX_FILES = 50000          # stop scanning past this many files (a whole drive is not a delivery folder)
MAX_ROWS = 200             # preview rows shown per archive / folder          # modes whose output names start with the prefix
ARCHIVE_EXTS = {"ZIP", "7Z", "RAR", "TAR", "GZ", "TGZ", "XZ", "BZ2"}


def mode_text(text, fmt):
    word = "Zip" if fmt == "ZIP" else fmt
    return text.replace("{A}", word).replace("{ext}", FORMATS.get(fmt, FORMATS["ZIP"])[0])

DEFAULTS = dict(folder="", mode="by_name", prefix="", suffix="", add_date=False,
                package_layout="By type", folder_layout="By type", move=False,
                readme=True, note="", out_mode="inside", out_custom="", conflict="Add number",
                compression="Maximum", archive="ZIP", recursive=False, include_zips=False, exclude="",
                open_after=True, unticked=[], recent=[])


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

    def scan(self, folder, cancelled=lambda: False):
        """Matching files in folder. Fills self.sizes; sets self.truncated past MAX_FILES."""
        s, out = self.s, []
        self.sizes, self.truncated = {}, False
        skip = {os.path.normcase(os.path.abspath(self.out_dir(folder)))}
        deep = s["recursive"] or s["mode"] == "subfolders"      # subfolder mode always needs subfolders
        stack = [folder]
        while stack and not cancelled():
            here = stack.pop()
            try:
                entries = list(os.scandir(here))
            except OSError:
                continue
            for e in entries:
                try:
                    if e.is_dir(follow_symlinks=False):
                        n = e.name
                        if deep and not n.startswith((".", "_Packaged")) and n.lower() not in JUNK_DIRS \
                                and os.path.normcase(os.path.abspath(e.path)) not in skip:
                            stack.append(e.path)
                    elif e.is_file():
                        out.append(e.path); self.sizes[e.path] = e.stat().st_size
                except OSError:
                    continue
            if len(out) > MAX_FILES:
                self.truncated = True
                break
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
            members = sorted(((p, inner(p)) for p in files), key=lambda m: m[1].lower())
            return [("zip", f"{pre}_Package{tag}.zip", members)] if files else []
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
def set_app_id():
    """Windows: show FileSortZip (and its icon) in the taskbar instead of grouping it under Python."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FileSortZip.App")
        except Exception:
            pass


class App(tk.Tk):
    def __init__(self, start=None):
        set_app_id()
        super().__init__()
        self.s = dict(DEFAULTS); self.s.update(self._load())
        if start:
            self.s["folder"] = start; self.s["prefix"] = ""
        self.pk = Packager(self.s)
        self.files, self.ext_vars, self.busy = [], {}, False
        self.sizes, self.scanning, self._scan_token, self._preview_job = {}, False, 0, None
        self._type_counts, self._tree_sig, self._opts_mode, self._folder_job = None, None, None, None
        self._inbox = queue.Queue()            # worker threads post here; only the window thread touches widgets
        self.title(APP)
        try:
            self.iconbitmap(default=os.path.join(HERE, "filesortzip.ico"))     # this and every dialog
        except Exception:
            pass
        try:   # exact-size pixel-drawn icons, so the taskbar never shows a scaled, blurry one
            self._win_icons = [tk.PhotoImage(data=v) for v in WINDOW_ICONS.values()]
            self.iconphoto(True, *self._win_icons)
        except Exception:
            pass
        W = min(1240, self.winfo_screenwidth() - 40); H = min(900, self.winfo_screenheight() - 80)
        x = max(0, (self.winfo_screenwidth() - W) // 2); y = max(0, (self.winfo_screenheight() - H) // 2 - 20)
        self.geometry(f"{W}x{H}+{x}+{y}"); self.minsize(1000, 600); self.configure(bg=BG)
        self.withdraw()                                  # build off-screen, show once fully laid out
        self._style(); self._vars(); self._menu(); self._build(); self.paint_formats()
        self.update_idletasks(); self.deiconify()
        if self.s["folder"] and os.path.isdir(self.s["folder"]):
            self.scanning = True                       # until the first scan reports back
            self.after(50, self.scan)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._poll_job = self.after(50, self._poll)

    def destroy(self):
        try:
            self.after_cancel(self._poll_job)
        except Exception:
            pass
        super().destroy()

    def _poll(self):
        """Run what background threads asked for (Tk must only be used from this thread)."""
        try:
            for _ in range(200):
                self._inbox.get_nowait()()
        except queue.Empty:
            pass
        self._poll_job = self.after(50, self._poll)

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
        self.img["mark"] = tk.PhotoImage(data=WINDOW_ICONS[24])         # crisp 24px logo in the header
        for k in ("check_off", "check_on", "check_dis", "radio_off", "radio_on"):     # 16px mark + 8px gap
            wide = tk.PhotoImage(width=24, height=16)
            wide.tk.call(wide, "copy", self.img[k], "-to", 0, 0)
            self.img[k] = wide
        st = ttk.Style(self); st.theme_use("clam")
        R = self.round = {   # name: image   (built once at start-up)
            "card":      rounded(40, 40, 14, CARD, BG, LINE),
            "tile":      rounded(32, 32, 10, CARD, CARD, LINE_2),
            "tile_on":   rounded(32, 32, 10, ACCENT_LT, CARD, ACCENT, 2),
            "tile_dim":  rounded(32, 32, 10, CARD, CARD, LINE),
            "panel":     rounded(32, 32, 10, CARD, CARD, LINE),
            "btn":       rounded(32, 32, 10, ACCENT, CARD),
            "btn_hover": rounded(32, 32, 10, ACCENT_DK, CARD),
            "btn_off":   rounded(32, 32, 10, "#B7C0D8", CARD),
            "ghost":     rounded(32, 32, 8, CARD, CARD, LINE_2),
            "ghost_hov": rounded(32, 32, 8, BG, CARD, LINE_2),
            "field":     rounded(32, 32, 8, CARD, CARD, LINE_2),
            "field_on":  rounded(32, 32, 8, CARD, CARD, ACCENT, 1.5),
            "field_off": rounded(32, 32, 8, BG, CARD, LINE),
            "tab":       rounded(24, 24, 8, CARD, CARD),
            "tab_hover": rounded(24, 24, 8, BG, CARD),
            "tab_on":    rounded(24, 24, 8, ACCENT_LT, CARD),
            "trough":    rounded(12, 8, 4, "#E9EBEF", CARD),
            "bar":       rounded(12, 8, 4, TEAL, "#E9EBEF"),
            "thumb":     rounded(10, 24, 5, LINE_2, CARD),
            "thumb_bg":  rounded(10, 24, 5, LINE_2, BG),
            "thumb_on":  rounded(10, 24, 5, FAINT, CARD),
        }
        el = lambda name, img, *states, border=10, **kw: st.element_create(
            name, "image", R[img], *[(st_, R[i]) for st_, i in states], border=border, sticky="nsew", **kw)
        el("Fsz.card", "card", border=16)
        el("Fsz.tile", "tile"); el("Fsz.tile_on", "tile_on"); el("Fsz.tile_dim", "tile_dim"); el("Fsz.panel", "panel")
        for name in ("Round.TFrame", "Tile.TFrame", "TileOn.TFrame", "TileDim.TFrame", "Panel.TFrame"):
            elem = {"Round": "Fsz.card", "Tile": "Fsz.tile", "TileOn": "Fsz.tile_on",
                    "TileDim": "Fsz.tile_dim", "Panel": "Fsz.panel"}[name.split(".")[0]]
            st.layout(name, [(elem, {"sticky": "nsew"})])
        el("Fsz.btn", "btn", ("disabled", "btn_off"), ("active", "btn_hover"))
        el("Fsz.ghost", "ghost", ("active", "ghost_hov"), border=8)
        for name, elem in (("Accent.TButton", "Fsz.btn"), ("Ghost.TButton", "Fsz.ghost")):
            st.layout(name, [(elem, {"sticky": "nsew", "children": [("Button.padding", {"sticky": "nsew", "children": [
                ("Button.label", {"sticky": "nsew"})]})]})])
        el("Fsz.field", "field", ("disabled", "field_off"), ("focus", "field_on"), border=8)
        st.layout("TEntry", [("Fsz.field", {"sticky": "nsew", "children": [("Entry.padding", {"sticky": "nsew", "children": [
            ("Entry.textarea", {"sticky": "nsew"})]})]})])
        st.layout("TCombobox", [("Fsz.field", {"sticky": "nsew", "children": [
            ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
            ("Combobox.padding", {"sticky": "nsew", "children": [("Combobox.textarea", {"sticky": "nsew"})]})]})])
        el("Fsz.tab", "tab", ("selected", "tab_on"), ("active", "tab_hover"), border=8)
        st.layout("TNotebook.Tab", [("Fsz.tab", {"sticky": "nsew", "children": [("Notebook.padding", {"sticky": "nsew",
            "children": [("Notebook.label", {"sticky": ""})]})]})])
        st.layout("TNotebook", [("Notebook.client", {"sticky": "nsew"})])
        el("Fsz.trough", "trough", border=4); el("Fsz.pbar", "bar", border=4)     # Tk sizes the element named *pbar
        st.layout("Horizontal.TProgressbar", [("Fsz.trough", {"sticky": "nsew", "children": [
            ("Fsz.pbar", {"side": "left", "sticky": "ns"})]})])
        el("Fsz.thumb", "thumb", ("active", "thumb_on"), border=5)
        el("Fsz.thumb_bg", "thumb_bg", border=5)
        for name, thumb, tc in (("Vertical.TScrollbar", "Fsz.thumb", CARD), ("Page.Vertical.TScrollbar", "Fsz.thumb_bg", BG)):
            st.layout(name, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
                (thumb, {"expand": "1", "sticky": "nsew"})]})])
            st.configure(name, troughcolor=tc, bordercolor=tc, lightcolor=tc, darkcolor=tc, arrowsize=10)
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
        st.configure("TEntry", fieldbackground=CARD, padding=(4, 0), foreground=TEXT)      # + 8px from the rounded field
        st.map("TEntry", fieldbackground=[("disabled", BG)], foreground=[("disabled", FAINT)])
        st.configure("TCombobox", padding=(4, 0), arrowsize=14, fieldbackground=CARD, background=CARD,
                     bordercolor=CARD, lightcolor=CARD, darkcolor=CARD, arrowcolor=MUTED)
        st.map("TCombobox", fieldbackground=[("readonly", CARD)], selectbackground=[("readonly", CARD)],
               selectforeground=[("readonly", TEXT)], background=[("active", CARD), ("readonly", CARD)])
        st.configure("TNotebook", background=CARD, borderwidth=0, tabmargins=(0, 0, 0, 8),
                     bordercolor=CARD, lightcolor=CARD, darkcolor=CARD)
        st.configure("TNotebook.Tab", padding=(16, 7), foreground=MUTED, font=(FONT, 10))
        st.map("TNotebook.Tab", foreground=[("selected", ACCENT)], font=[("selected", (FONT_MED, 10))])
        st.configure("Accent.TButton", foreground="white", font=(FONT_MED, 11), padding=(28, 10), focuscolor=ACCENT)
        st.map("Accent.TButton", foreground=[("disabled", "white")])
        st.configure("Ghost.TButton", foreground=TEXT, padding=(12, 0), focuscolor=CARD)
        st.configure("Link.TButton", background=CARD, foreground=ACCENT, padding=(6, 0), borderwidth=0,
                     font=(FONT, 10), focuscolor=CARD)
        st.map("Link.TButton", background=[("active", CARD)], foreground=[("active", ACCENT_DK)])
        st.configure("Treeview", rowheight=30, fieldbackground=CARD, background=CARD, foreground=TEXT,
                     borderwidth=0, font=(FONT, 10))
        st.map("Treeview", background=[("selected", ACCENT_LT)], foreground=[("selected", TEXT)])
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nsew"})])           # the rounded panel is the frame
        st.configure("Treeview.Heading", background=CARD, foreground=MUTED, font=(FONT, 10), relief="flat",
                     borderwidth=0, padding=(4, 6))
        st.map("Treeview.Heading", background=[("active", CARD)])


    def _vars(self):
        S = self.s
        self.v = {k: (tk.BooleanVar if isinstance(S[k], bool) else tk.StringVar)(value=S[k])
                  for k in DEFAULTS if k not in ("unticked", "recent")}
        for k in ("prefix", "suffix", "add_date", "package_layout", "folder_layout", "archive", "readme"):
            self.v[k].trace_add("write", lambda *_: self.preview())
        self._deep = self.s["recursive"] or self.s["mode"] == "subfolders"
        self.v["mode"].trace_add("write", lambda *_: self._mode_changed())
        for var in self.v.values():
            var.trace_add("write", lambda *_: self._save_soon())
        for k in ("recursive", "include_zips"):
            self.v[k].trace_add("write", lambda *_: self.scan())
        self.v["folder"].trace_add("write", lambda *_: self._folder_typed())

    def _pull(self):
        for k, var in self.v.items():
            self.s[k] = var.get()
        if self.ext_vars:
            self.s["unticked"] = [k for k, v in self.ext_vars.items() if not v.get()]

    # ---------- menu bar
    def _menu(self):
        bar = tk.Menu(self, tearoff=0)
        m = tk.Menu(bar, tearoff=0)
        m.add_command(label="Open folder…", accelerator="Ctrl+O", command=self.browse)
        self.recent_menu = tk.Menu(m, tearoff=0, postcommand=self._fill_recent)
        m.add_cascade(label="Recent folders", menu=self.recent_menu)
        m.add_command(label="Open output folder", accelerator="Ctrl+Shift+O", command=self.open_output)
        m.add_command(label="Rescan folder", accelerator="F5", command=self.scan)
        m.add_separator()
        m.add_command(label="Create", accelerator="Ctrl+Enter", command=self.run)
        m.add_separator()
        m.add_command(label="Exit", accelerator="Alt+F4", command=self.close)
        bar.add_cascade(label="File", menu=m, underline=0)

        m = tk.Menu(bar, tearoff=0)
        m.add_command(label="Select all file types", command=lambda: self.tick_all(True))
        m.add_command(label="Select no file types", command=lambda: self.tick_all(False))
        m.add_separator()
        m.add_command(label="Reset all options…", command=self.reset_options)
        bar.add_cascade(label="Edit", menu=m, underline=0)

        m = tk.Menu(bar, tearoff=0)
        m.add_command(label="Expand preview", command=lambda: self.expand(True))
        m.add_command(label="Collapse preview", command=lambda: self.expand(False))
        bar.add_cascade(label="View", menu=m, underline=0)

        m = tk.Menu(bar, tearoff=0)
        m.add_command(label="How to use", accelerator="F1", command=self.show_help)
        m.add_command(label="Open settings folder", command=lambda: (os.makedirs(CONFIG_DIR, exist_ok=True), open_folder(CONFIG_DIR)))
        if REPO_URL:
            m.add_command(label="Project page on GitHub", command=lambda: webbrowser.open(REPO_URL))
            m.add_command(label="Report a problem", command=lambda: webbrowser.open(REPO_URL + "/issues"))
        m.add_separator()
        m.add_command(label=f"About {APP}", command=self.show_about)
        bar.add_cascade(label="Help", menu=m, underline=0)
        self.config(menu=bar); self.menubar = bar

        self.bind_all("<Control-o>", lambda e: self.browse())
        self.bind_all("<Control-O>", lambda e: self.open_output())          # Ctrl+Shift+O
        self.bind_all("<F5>", lambda e: self.scan())
        self.bind_all("<Control-Return>", lambda e: self.run())
        self.bind_all("<F1>", lambda e: self.show_help())

    def _remember(self, folder):
        folder = os.path.normpath(folder)
        rec = [f for f in self.s.get("recent", []) if os.path.normcase(f) != os.path.normcase(folder)]
        self.s["recent"] = [folder] + rec[:7]

    def _fill_recent(self):
        self.recent_menu.delete(0, "end")
        rec = [f for f in self.s.get("recent", []) if os.path.isdir(f)]
        for f in rec:
            self.recent_menu.add_command(label=f, command=lambda f=f: (self.v["folder"].set(f), self.v["prefix"].set(""), self.scan()))
        if rec:
            self.recent_menu.add_separator()
            self.recent_menu.add_command(label="Clear list", command=lambda: self.s.update(recent=[]) or self._save_soon())
        else:
            self.recent_menu.add_command(label="No recent folders", state="disabled")

    def open_output(self):
        self._pull()
        folder = self.s["folder"].strip().strip('"')
        if not os.path.isdir(folder):
            messagebox.showinfo(APP, "Choose a folder first."); return
        out = self.pk.out_dir(folder)
        if os.path.isdir(out):
            open_folder(out)
        else:
            messagebox.showinfo(APP, f"Nothing has been created yet.\n\nFiles will be saved to:\n{out}")

    def reset_options(self):
        if not messagebox.askyesno(APP, "Reset every option to its default?\nThe chosen folder stays."):
            return
        for k, var in self.v.items():
            if k != "folder":
                var.set(DEFAULTS[k])
        self.tick_all(True)
        self.status.config(text="Options reset to defaults", fg=MUTED)

    def _dialog(self, title, width):
        d = tk.Toplevel(self); d.withdraw()
        d.title(title); d.configure(bg=CARD); d.resizable(False, False); d.transient(self)
        body = tk.Frame(d, bg=CARD); body.pack(fill="both", expand=True, padx=28, pady=(24, 20))
        def show():
            d.update_idletasks()
            w, h = max(width, d.winfo_reqwidth()), d.winfo_reqheight()
            x = self.winfo_rootx() + (self.winfo_width() - w) // 2; y = self.winfo_rooty() + (self.winfo_height() - h) // 3
            d.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}"); d.deiconify(); d.grab_set(); d.focus_set()
        d.bind("<Escape>", lambda e: d.destroy())
        return d, body, show

    def show_about(self):
        d, b, show = self._dialog(f"About {APP}", 460)
        self._about_img = tk.PhotoImage(data=ABOUT_ICON)
        top = tk.Frame(b, bg=CARD); top.pack(fill="x")
        tk.Label(top, image=self._about_img, bg=CARD).pack(side="left", padx=(0, 16))
        t = tk.Frame(top, bg=CARD); t.pack(side="left", fill="y")
        tk.Label(t, text=APP, bg=CARD, fg=TEXT, font=(FONT_MED, 17)).pack(anchor="w", pady=(4, 0))
        tk.Label(t, text=f"Version {VERSION}", bg=CARD, fg=MUTED, font=(FONT, 10)).pack(anchor="w")
        tk.Label(b, text="Sort exported files into zips or folders, named and ready to send.",
                 bg=CARD, fg=TEXT_2, font=(FONT, 11), anchor="w", justify="left", wraplength=400).pack(fill="x", pady=(16, 14))
        tk.Frame(b, bg=LINE, height=1).pack(fill="x")
        g = tk.Frame(b, bg=CARD); g.pack(fill="x", pady=(12, 4))
        rows = [("Developer", DEVELOPER, None)]
        rows += [(k, u.split("://")[-1].replace("www.", "").rstrip("/"), lambda u=u: webbrowser.open(u))
                 for k, u in DEV_LINKS.items() if u]
        rows += [("License", "MIT – free and open source", None),
                ("Built with", f"Python {platform.python_version()}  ·  Tk {self.tk.call('info', 'patchlevel')}", None),
                ("Settings", CONFIG_DIR, lambda: (os.makedirs(CONFIG_DIR, exist_ok=True), open_folder(CONFIG_DIR)))]
        if REPO_URL:
            rows.append(("Project page", REPO_URL.replace("https://", ""), lambda: webbrowser.open(REPO_URL)))
        for r, (k, v, act) in enumerate(rows):
            tk.Label(g, text=k, bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w").grid(row=r, column=0, sticky="nw", pady=3, padx=(0, 16))
            lab = tk.Label(g, text=v, bg=CARD, fg=ACCENT if act else TEXT, font=(FONT, 10), anchor="w",
                           justify="left", wraplength=300, cursor="hand2" if act else "")
            lab.grid(row=r, column=1, sticky="w", pady=3)
            if act:
                lab.bind("<Button-1>", lambda e, a=act: a())
        info = "\n".join(f"{k}: {v}" for k, v, _ in [("App", f"{APP} {VERSION}", 0)] + rows + [("System", platform.platform(), 0)])
        btns = tk.Frame(b, bg=CARD); btns.pack(fill="x", pady=(18, 0))
        ttk.Button(btns, text="Close", command=d.destroy, width=10).pack(side="right")
        def copy():
            self.clipboard_clear(); self.clipboard_append(info); cp.configure(text="Copied")
        cp = ttk.Button(btns, text="Copy details", command=copy, width=13); cp.pack(side="right", padx=(0, 10))
        self.about_win = d
        show()

    def show_help(self):
        d, b, show = self._dialog(f"How to use {APP}", 520)
        tk.Label(b, text="How to use", bg=CARD, fg=TEXT, font=(FONT_MED, 15), anchor="w").pack(fill="x")
        steps = [("Choose a folder", "Browse, paste a path, or right-click a folder → Open in FileSortZip."),
                 ("Tick the file types", "Only ticked types are packed."),
                 ("Pick the format", "ZIP, 7Z, RAR, TAR.GZ … in Save as."),
                 ("Pick how to pack", "By type, by name, one zip with folders, sort into folders, or each subfolder."),
                 ("Check the preview", "Adjust Naming, Output and Extras if needed."),
                 ("Click Create", "Your originals are never changed unless you choose Move.")]
        for i, (h, t) in enumerate(steps, 1):
            r = tk.Frame(b, bg=CARD); r.pack(fill="x", pady=(10 if i == 1 else 6, 0))
            tk.Label(r, text=str(i), bg=ACCENT_LT, fg=ACCENT, font=(FONT_MED, 10), width=2).pack(side="left", anchor="n", padx=(0, 12), pady=(1, 0))
            c = tk.Frame(r, bg=CARD); c.pack(side="left", fill="x", expand=True)
            tk.Label(c, text=h, bg=CARD, fg=TEXT, font=(FONT_MED, 11), anchor="w").pack(fill="x")
            tk.Label(c, text=t, bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w", justify="left", wraplength=420).pack(fill="x")
        tk.Frame(b, bg=LINE, height=1).pack(fill="x", pady=(16, 10))
        tk.Label(b, text="Shortcuts", bg=CARD, fg=TEXT, font=(FONT_MED, 11), anchor="w").pack(fill="x")
        g = tk.Frame(b, bg=CARD); g.pack(fill="x", pady=(4, 0))
        for r, (k, v) in enumerate((("Ctrl+O", "Open folder"), ("F5", "Rescan folder"), ("Ctrl+Enter", "Create"),
                                    ("Ctrl+Shift+O", "Open output folder"), ("F1", "This help"))):
            tk.Label(g, text=k, bg=BG, fg=TEXT_2, font=(FONT, 9), padx=6).grid(row=r, column=0, sticky="w", pady=2)
            tk.Label(g, text=v, bg=CARD, fg=MUTED, font=(FONT, 10)).grid(row=r, column=1, sticky="w", padx=(12, 0), pady=2)
        ttk.Button(b, text="Close", command=d.destroy, width=10).pack(anchor="e", pady=(18, 0))
        self.help_win = d
        show()

    # ---------- layout helpers
    def card(self, parent, step, title, icon=None, sub=None):
        outer = ttk.Frame(parent, style="Round.TFrame", padding=(18, 12))
        f = ttk.Frame(outer, style="Card.TFrame")
        f.pack(fill="both", expand=True)
        head = ttk.Frame(f, style="Card.TFrame"); head.pack(fill="x")
        if icon:
            tk.Label(head, image=self.img[icon], bg=CARD).pack(side="left", padx=(0, 10))
        ttk.Label(head, text=title, style="H.TLabel").pack(side="left")
        if step:
            ttk.Label(head, text=step, style="Step.TLabel").pack(side="left", padx=(8, 0), pady=(2, 0))
        if sub:
            ttk.Label(f, text=sub, style="Muted.TLabel").pack(anchor="w", padx=(38 if icon else 0, 0), pady=(2, 0))
        body = ttk.Frame(f, style="Card.TFrame"); body.pack(fill="both", expand=True, pady=(10, 0))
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
        opt = ttk.Frame(b, style="Card.TFrame"); opt.pack(fill="x", pady=(10, 0))
        ttk.Checkbutton(opt, text="Include subfolders", variable=self.v["recursive"]).pack(side="left")
        ttk.Checkbutton(opt, text="Include existing archives (.zip, .rar …)", variable=self.v["include_zips"]).pack(side="left", padx=24)

        # 2 types
        c, b, head = self.card(left, "Step 2", "File types", "files"); c.pack(fill="x", pady=(10, 0))
        ttk.Button(head, text="None", style="Link.TButton", command=lambda: self.tick_all(False)).pack(side="right")
        ttk.Button(head, text="All", style="Link.TButton", command=lambda: self.tick_all(True)).pack(side="right")
        self.types = ttk.Frame(b, style="Card.TFrame"); self.types.pack(fill="x")
        ttk.Label(self.types, text="Choose a folder to see its file types", style="Muted.TLabel").pack(anchor="w")

        # 4 mode
        c, b, _ = self.card(left, "Step 4", "How to pack them", "grid"); c.pack(fill="x", pady=(10, 0))
        mode_card = c
        grid = tk.Frame(b, bg=CARD); grid.pack(fill="x")
        self.mode_tiles = {}
        for i, (key, title, desc) in enumerate(MODES):
            t = ttk.Frame(grid, style="Tile.TFrame", padding=2, cursor="hand2")
            t.grid(row=i // 3, column=i % 3, sticky="nsew", padx=(0 if i % 3 == 0 else 8, 0), pady=(0, 8))
            grid.columnconfigure(i % 3, weight=1, uniform="m")
            l1 = tk.Label(t, text=title, bg=CARD, fg=TEXT, font=(FONT_MED, 11), anchor="w")
            l2 = tk.Label(t, text=desc.replace(chr(10), " "), bg=CARD, fg=MUTED, font=(FONT, 10), justify="left",
                          anchor="nw", wraplength=190)
            l1.template, l2.template = title, desc.replace(chr(10), " ")
            l1.pack(fill="x", padx=12, pady=(10, 0)); l2.pack(fill="both", expand=True, padx=12, pady=(2, 10))
            t.bind("<Configure>", lambda e, lab=l2: abs(int(str(lab.cget("wraplength"))) - (e.width - 26)) > 3
                   and lab.configure(wraplength=max(80, e.width - 26)))
            for w in (t, l1, l2):
                w.bind("<Button-1>", lambda _e, k=key: self.v["mode"].set(k))
            self.mode_tiles[key] = (t, l1, l2)
        self.mode_opts = tk.Frame(grid, bg=CARD)                 # options for the selected mode
        self.mode_opts.grid(row=1, column=2, sticky="nsew", padx=(8, 0), pady=(0, 8))
        self.v["mode"].trace_add("write", lambda *_: self.paint_modes())

        # 3 archive format (shown above the modes, whose names follow it)
        c, b, head = self.card(left, "Step 3", "Save as", "archive"); c.pack(fill="x", pady=(10, 0), before=mode_card)
        self.fmt_hint = ttk.Label(head, text="", style="Muted.TLabel")
        self.fmt_hint.pack(side="right")
        grid = tk.Frame(b, bg=CARD); grid.pack(fill="x")
        self.fmt_tiles = {}
        for i, fmt in enumerate(FORMATS):
            ok = format_ok(fmt)
            t = ttk.Frame(grid, style="Tile.TFrame" if ok else "TileDim.TFrame", padding=2,
                          cursor="hand2" if ok else "arrow")
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            grid.columnconfigure(i, weight=1, uniform="f")
            l1 = tk.Label(t, text=fmt, bg=CARD, fg=TEXT if ok else FAINT, font=(FONT_MED, 11))
            l2 = tk.Label(t, text=FORMAT_INFO[fmt] if ok else MISSING_INFO[fmt], bg=CARD,
                          fg=MUTED if ok else AMBER, font=(FONT, 9))
            l1.pack(padx=4, pady=(8, 0)); l2.pack(padx=4, pady=(0, 8))
            if ok:
                for w in (t, l1, l2):
                    w.bind("<Button-1>", lambda _e, k=fmt: self.v["archive"].set(k))
            self.fmt_tiles[fmt] = (t, l1, l2, ok)
        self.v["archive"].trace_add("write", lambda *_: self.paint_formats())

        # 5 options (tabs)
        c, b, _ = self.card(right, "Step 5", "Options", "sliders"); c.pack(side="bottom", fill="x", pady=(10, 0))
        nb = ttk.Notebook(b); nb.pack(fill="both", expand=True)
        nb.add(self.tab_naming(nb), text="Naming")
        nb.add(self.tab_output(nb), text="Output")
        nb.add(self.tab_extras(nb), text="Extras")

        # preview
        c, b, head = self.card(right, None, "Preview", "list"); c.pack(fill="both", expand=True)
        ttk.Button(head, text="Expand all", style="Link.TButton", command=lambda: self.expand(True)).pack(side="right")
        ttk.Button(head, text="Collapse", style="Link.TButton", command=lambda: self.expand(False)).pack(side="right")
        tv = ttk.Frame(b, style="Panel.TFrame", padding=(6, 4, 4, 4)); tv.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tv, columns=("type", "n", "size"), show="tree headings", height=4)
        for c, t in (("#0", "Output"), ("type", "Type"), ("n", "Files"), ("size", "Size")):
            self.tree.heading(c, text=t, anchor="w" if c == "#0" else ("e" if c == "size" else "center"))
        self.tree.column("#0", width=280); self.tree.column("type", width=60, anchor="center", stretch=False)
        self.tree.column("n", width=50, anchor="center", stretch=False); self.tree.column("size", width=80, anchor="e", stretch=False)
        sb = ttk.Scrollbar(tv, orient="vertical", command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        self.tree.tag_configure("out", font=(FONT_MED, 10), foreground=TEXT)
        self.tree.tag_configure("file", foreground=MUTED)
        self.tree.tag_configure("dir", foreground=TEXT_2)
        self.summary = ttk.Label(b, text="", style="Muted.TLabel")          # packed before the list so it never gets cut
        self.summary.pack(side="bottom", anchor="w", pady=(8, 0), before=tv)
        tk.Frame(b, bg=LINE, height=1).pack(side="bottom", fill="x", pady=(8, 0), before=tv)

        self.paint_modes()

    def _scroll_column(self, main):
        """Left column inside a canvas: scrolls only when the window is too short for it."""
        wrap = tk.Frame(main, bg=BG); wrap.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        cv = tk.Canvas(wrap, bg=BG, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=cv.yview, style="Page.Vertical.TScrollbar")
        inner = tk.Frame(cv, bg=BG)
        win = cv.create_window(0, 0, window=inner, anchor="nw")
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)

        state = {"w": 0}

        def sync(_=None):
            w, need, have = cv.winfo_width(), inner.winfo_reqheight(), cv.winfo_height()
            if have <= 1:
                return                                   # not laid out yet
            if w != state["w"]:
                state["w"] = w; cv.itemconfigure(win, width=w)
            cv.configure(scrollregion=(0, 0, 0, need))
            shown = bool(sb.winfo_manager())
            if not shown and need > have + 1:
                sb.pack(side="right", fill="y", padx=(8, 0))
            elif shown and need < have - 24:             # hysteresis: no flapping at the edge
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
        self.btn = ttk.Button(inner, text="Create", style="Accent.TButton", command=self.run, width=20)
        self.btn.pack(side="right")
        ttk.Checkbutton(inner, text="Open output folder when done", variable=self.v["open_after"]).pack(side="right", padx=20)
        stat = tk.Frame(inner, bg=CARD); stat.pack(side="left", fill="x", expand=True)
        self.status = tk.Label(stat, text="Ready", bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w")
        self.status.pack(fill="x")
        self.prog = ttk.Progressbar(stat, style="Horizontal.TProgressbar", maximum=1.0)
        self._prog_pack = dict(fill="x", pady=(6, 0), padx=(0, 24))           # shown once a run starts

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
        ttk.Radiobutton(r, text="_Packaged folder", value="inside", variable=self.v["out_mode"]).pack(side="left")
        ttk.Radiobutton(r, text="Other folder", value="custom", variable=self.v["out_mode"]).pack(side="left", padx=12)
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
            t.configure(style="TileOn.TFrame" if on else "Tile.TFrame")
            l1.configure(bg=bg, fg=ACCENT if on else TEXT); l2.configure(bg=bg)
        # options that only matter for this mode live next to it
        same = cur == self._opts_mode
        self._opts_mode = cur
        for w in ([] if same else self.mode_opts.winfo_children()):
            w.destroy()
        box = self.mode_opts if not same else tk.Frame(self)      # throw-away parent when nothing changes

        def small(text):
            tk.Label(box, text=text, bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w", justify="left").pack(
                fill="x", padx=4, pady=(8, 4))
        if cur == "package":
            small("Folders inside")
            for val, text in (("By type", "By type    AI/  PNG/"), ("By name", "By name   logo/"), ("Flat", "No folders")):
                ttk.Radiobutton(box, text=text, value=val, variable=self.v["package_layout"]).pack(anchor="w", padx=2)
        elif cur == "folders":
            small("Group folders")
            ttk.Combobox(box, textvariable=self.v["folder_layout"], state="readonly",
                         values=["By type", "By name"], width=14).pack(anchor="w", padx=4)
            ttk.Checkbutton(box, text="Move instead of copy", variable=self.v["move"]).pack(anchor="w", padx=2, pady=(4, 0))
        elif cur == "subfolders":
            small("Subfolders are always\nincluded in this mode")
        if same:
            box.destroy()
        # naming fields only where they are used
        if hasattr(self, "prefix_entry"):
            self.prefix_entry.configure(state="normal" if cur in USES_PREFIX else "disabled")
            tag_ok = cur != "folders"
            self.suffix_entry.configure(state="normal" if tag_ok else "disabled")
            self.date_check.configure(state="normal" if tag_ok else "disabled")
            self.naming_note.configure(text="The prefix starts “by type” and “with folders” names"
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
            t.configure(style="TileOn.TFrame" if on else ("Tile.TFrame" if ok and used else "TileDim.TFrame"))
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

    def _nodes(self, parent=""):
        for i in self.tree.get_children(parent):
            yield i
            yield from self._nodes(i)

    def expand(self, val):
        for i in self._nodes():
            if self.tree.get_children(i):
                self.tree.item(i, open=val)

    def _folder_typed(self):
        if self._folder_job:
            self.after_cancel(self._folder_job)

        def go():
            self._folder_job = None
            d = self.v["folder"].get().strip().strip('"')
            if os.path.isdir(d) and os.path.normcase(os.path.abspath(d)) != getattr(self, "_scanned", None):
                self.v["prefix"].set(""); self.scan()
        self._folder_job = self.after(400, go)

    def _mode_changed(self):
        """Rescan only when the mode changes whether subfolders are read; otherwise just re-plan."""
        deep = self.v["recursive"].get() or self.v["mode"].get() == "subfolders"
        if deep != self._deep:
            self.scan()
        else:
            self.preview()

    def size_of(self, p):
        if p not in self.sizes:
            try:
                self.sizes[p] = os.path.getsize(p)
            except OSError:
                self.sizes[p] = 0
        return self.sizes[p]

    def scan(self):
        """Read the folder in the background so the window never freezes, even on big folders."""
        self._pull()
        self._deep = self.s["recursive"] or self.s["mode"] == "subfolders"
        d = self.s["folder"].strip().strip('"')
        self._scan_token += 1; token = self._scan_token
        if not os.path.isdir(d):
            self._show_types({}, note="Choose a folder to see its file types")
            self.files, self.scanning = [], False; self.preview_now(); return
        self._remember(d)
        self.scanning = True
        self.status.config(text="Scanning…", fg=MUTED)
        self.btn.configure(state="disabled")
        job = Packager(json.loads(json.dumps(self.s)))
        self._scanned = os.path.normcase(os.path.abspath(d))

        def work():
            try:
                files = job.scan(d, cancelled=lambda: token != self._scan_token)
                res = (files, job.sizes, job.truncated, None)
            except Exception as ex:
                res = ([], {}, False, ex)
            self._inbox.put(lambda: self._scan_done(token, d, *res))
        threading.Thread(target=work, daemon=True).start()

    def _scan_done(self, token, d, files, sizes, truncated, err):
        if token != self._scan_token:      # a newer scan started; ignore this one
            return
        self.scanning = False
        self.files, self.sizes = files, sizes
        if self.status.cget("text") == "Scanning…":
            self.status.config(text="Ready")
        counts = {}
        for p in self.files:
            counts[ext_of(p)] = counts.get(ext_of(p), 0) + 1
        note = (f"Could not read this folder: {err}" if err else
                f"Stopped at {MAX_FILES:,} files – choose a smaller folder" if truncated else
                "" if counts else "No files in this folder")
        self._show_types(counts, note)
        if not self.v["prefix"].get().strip() and self.files:
            self.v["prefix"].set(common_prefix([p for p in self.files if self.ext_vars[ext_of(p)].get()] or self.files))
        self.preview_now()

    def _show_types(self, counts, note=""):
        """Redraw the file-type checkboxes only when the types or counts actually changed."""
        key = (tuple(sorted(counts.items())), note)
        if key == self._type_counts:
            return
        self._type_counts = key
        prev = {k: v.get() for k, v in self.ext_vars.items()}
        for w in self.types.winfo_children():
            w.destroy()
        self.ext_vars = {}
        row = None
        for i, (k, n) in enumerate(sorted(counts.items())):
            if i % 6 == 0:
                row = ttk.Frame(self.types, style="Card.TFrame"); row.pack(fill="x", pady=(0, 4))
            v = tk.BooleanVar(value=prev.get(k, k not in self.s.get("unticked", [])))
            v.trace_add("write", lambda *_: (self.preview(), self._save_soon()))
            self.ext_vars[k] = v
            ttk.Checkbutton(row, text=f"{k}  {n}", variable=v).pack(side="left", padx=(0, 20))
        if note:
            ttk.Label(self.types, text=note, style="Muted.TLabel",
                      foreground=AMBER if counts else MUTED).pack(anchor="w")

    def selected(self):
        return [p for p in self.files if self.ext_vars.get(ext_of(p)) is not None and self.ext_vars[ext_of(p)].get()]

    def preview(self):
        """Redraw shortly after the last change, so typing a prefix never stalls the window."""
        if not hasattr(self, "tree"):
            return
        if self._preview_job:
            self.after_cancel(self._preview_job)
        self._preview_job = self.after(120, self.preview_now)

    def preview_now(self):
        self._preview_job = None
        if not hasattr(self, "tree"):
            return
        self._pull()
        files = self.selected()
        folder = self.s["folder"].strip().strip('"')
        items = self.pk.plan(folder, files) if files else []
        fmt = self.s.get("archive", "ZIP")
        sig = (fmt, self.s["readme"], tuple((k, n, tuple(i for _, i in mm)) for k, n, mm in items[:MAX_ROWS]), len(items))
        rebuild = sig != self._tree_sig
        if rebuild:
            self._tree_sig = sig
            was_open = {i for i in self._nodes() if self.tree.item(i, "open")}
            first = self._tree_sig is not None and bool(was_open or self.tree.get_children())
            top = self.tree.yview()[0]
            self.tree.delete(*self.tree.get_children())
        ok = format_ok(fmt)
        folders = self.s["mode"] == "folders"
        if hasattr(self, "fmt_hint"):
            self.fmt_hint.config(text=("Not used – sorting into folders" if folders
                                       else f"Saved as {FORMATS[fmt][0]}" if ok
                                       else f"{fmt} {FORMATS[fmt][2]} – not installed"),
                                 foreground=MUTED if ok or folders else ERR)
        tot = 0
        for i, (kind, name, members) in enumerate(items):
            size = sum(self.size_of(src) for src, _ in members); tot += size
            if i >= MAX_ROWS or not rebuild:
                continue                       # counted in the total, not drawn
            oid = f"o|{name}"
            node = self.tree.insert("", "end", iid=oid, text=name, values=(fmt if kind == "zip" else "Folder", len(members), human(size)),
                                    open=(oid in was_open) if first else len(items) <= 2, tags=("out",))
            shown = sorted(((src, inner.replace(os.sep, "/")) for src, inner in members[:MAX_ROWS]), key=lambda m: m[1].lower())
            dcount, dsize, dirs = {}, {}, {}
            for src, inner in shown:                 # files and bytes held by each inner folder
                parts = inner.split("/")[:-1]
                for n in range(1, len(parts) + 1):
                    d = "/".join(parts[:n])
                    dcount[d] = dcount.get(d, 0) + 1; dsize[d] = dsize.get(d, 0) + self.size_of(src)
            def folder_node(d):
                if not d:
                    return node
                if d not in dirs:
                    par, _, leaf = d.rpartition("/")
                    did = f"d|{name}|{d}"
                    dirs[d] = self.tree.insert(folder_node(par), "end", iid=did, text=f"{leaf}/",
                                               values=("Folder", dcount[d], human(dsize[d])),
                                               open=did in was_open, tags=("dir",))
                return dirs[d]
            for src, inner in shown:
                d, _, base = inner.rpartition("/")
                self.tree.insert(folder_node(d), "end", text=base, values=(ext_of(src), "", human(self.size_of(src))), tags=("file",))
            if len(members) > MAX_ROWS:
                self.tree.insert(node, "end", text=f"… and {len(members) - MAX_ROWS:,} more", values=("", "", ""), tags=("file",))
            if kind == "zip" and self.s["readme"]:
                self.tree.insert(node, "end", text="README.txt", values=("TXT", "", "auto"), tags=("file",))
        if rebuild and len(items) > MAX_ROWS:
            self.tree.insert("", "end", text=f"… and {len(items) - MAX_ROWS:,} more", values=("", "", ""), tags=("file",))
        if rebuild:
            self.tree.yview_moveto(top)
        if not files:
            self.summary.config(text="Nothing selected")
        else:
            where = self.pk.out_dir(folder)
            self.summary.config(text=f"{len(files):,} files, {human(tot)}  →  {len(items)} "
                                     f"{'folder' if folders else 'archive'}{'s' * (len(items) != 1)}\nSaved to  {where}")
        needs_archive = any(k == "zip" for k, _, _ in items)
        if needs_archive and not ok:
            self.summary.config(text=f"{fmt} is not installed – pick another format in step 3")
        if self.busy or self.scanning:
            return
        n = len(items)
        if folders:
            label = f"Sort {len(files):,} file{'s' * (len(files) != 1)}" if files else "Sort files"
        else:
            label = f"Create {n:,} {fmt} file{'s' * (n != 1)}" if n else "Create"
        self.btn.configure(text=label,
                           state="normal" if items and (ok or not needs_archive) else "disabled")
        if not items and files and self.s["mode"] == "subfolders":
            self.summary.config(text="No subfolders with matching files")

    def run(self):
        files = self.selected()
        if not files or self.busy or self.scanning:
            return
        self._pull()
        folder = self.s["folder"].strip().strip('"')
        if self.s["mode"] == "folders" and self.s["move"]:
            if not messagebox.askyesno(APP, f"Move {len(files)} files into new folders?\nThey will no longer be in their current place."):
                return
        self.busy = True; self.btn.configure(state="disabled", text="Working…")
        self.prog["value"] = 0
        if not self.prog.winfo_ismapped():
            self.prog.pack(**self._prog_pack)

        def progress(frac, name):
            self._inbox.put(lambda: (self.prog.configure(value=frac), self.status.config(text=f"Adding  {name}", fg=MUTED)))

        job = Packager(json.loads(json.dumps(self.s)))     # snapshot: later clicks don't change this run

        def work():
            try:
                res = job.run(folder, files, progress); err = None
            except Exception as ex:
                res, err = None, ex
            self._inbox.put(lambda: self.finish(res, err))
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
