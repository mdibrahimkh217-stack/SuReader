#!/usr/bin/env python3
"""
SuReader - lightweight SumatraPDF-style PDF reader for Linux (native, no Wine).

Dependencies:  pip install pymupdf PyQt5     (PyQt6 also works)
Run:           python3 sureader.py [a.pdf b.pdf ...]

* Right mouse button held + wheel  -> zoom at the pointer position
  (press and release right button without zooming -> context menu)
* Tabs            Ctrl+O open (new tab)  Ctrl+W close  Ctrl+Tab / Ctrl+Shift+Tab switch
* Page layouts    Ctrl+6 single   Ctrl+7 facing (two pages)   Ctrl+8 book (cover alone)
* Tools           H hand  T select text  L highlight  U underline  K strikeout
                  P pen  N note  X text box   (Ctrl+C copies selection)
* Colours         Edit > Highlight / Underline / Strikeout / Pen > colour = the colour those tools use;
                  right-click on selected text > Highlight / Underline / Strikeout > colour marks it at once
* File > Open Recent  the last 10 opened documents
* Start page      empty tab shows your most-read documents (click to open, right-click to remove)
* Zoom speed      View > Zoom speed... (how much one wheel notch zooms)
* Panels          Outline (F6), Thumbnails (F7), Bookmarks (F8): each has its own close (X)
                  button and can be re-opened from the View menu
                  Ctrl+D add bookmark (right-click a bookmark to rename/delete)
* Search          Ctrl+F find, Enter / F3 next, Shift+F3 previous, Esc close
* Links           click internal / http(s) links;  Alt+Left goes back
* Save            Ctrl+S asks "save to this same file?" (Yes = replace, No = choose another file);
                  Ctrl+Shift+S save as;  closing a tab/app with unsaved annotations asks too
* Menu button     left end of the ribbon: File, View, Edit, Settings
* Tabs button     right end of the ribbon: list of all open tabs, 60 per page, close buttons, Close all
* Settings > Opening PDFs: tab mode (default) or window mode (each PDF in its own window, no tab bar)
* Settings > Colors: 7 CMYK colours for each of highlight / underline / strikeout / pen
* Settings > Session: start new / restore the previous session / ask every time
* View            Ctrl+1 actual size  Ctrl+2 fit page  Ctrl+3 fit width  Ctrl+= / Ctrl+-
                  Ctrl+G go to page   Ctrl+R refresh    F11 fullscreen
"""
import sys
import os
import shutil
import tempfile
import platform
import re
import gc
import ctypes
import json
import bisect
import math
import contextlib
import time
import weakref
import hashlib
import traceback
from bisect import bisect_right
from collections import OrderedDict

try:
    import pymupdf
except ImportError:                      # older PyMuPDF
    import fitz as pymupdf

try:
    from PyQt6.QtCore import (Qt, QTimer, QRectF, QPointF, QSize, QPoint, QRect, QObject, QUrl,
                              pyqtSignal, QEvent)
    from PyQt6.QtGui import (QImage, QPainter, QColor, QCursor, QAction, QActionGroup,
                             QKeySequence, QPen, QPixmap, QIcon, QDesktopServices, QPalette, QFont,
                             QFontMetrics, QIntValidator, QTextDocument, QTextCursor, QTextCharFormat,
                             QTextFormat, QTextBlockFormat, QFontMetricsF)
    from PyQt6.QtWidgets import (
        QAbstractScrollArea, QApplication, QComboBox, QFileDialog, QInputDialog,
        QLineEdit, QMainWindow, QMenu, QMessageBox, QTabWidget, QToolBar,
        QDockWidget, QListView, QListWidget, QListWidgetItem, QTreeWidget,
        QTreeWidgetItem, QLabel, QFrame, QGridLayout, QVBoxLayout, QScrollArea, QWidget,
        QToolButton, QSizePolicy, QDialog, QTextBrowser, QDialogButtonBox, QSlider, QHBoxLayout,
        QAbstractItemView, QTextEdit, QSpinBox, QPushButton, QWidgetAction, QPlainTextEdit)
except ImportError:                      # Qt5 (older distros, e.g. glibc < 2.33)
    from PyQt5.QtCore import (Qt, QTimer, QRectF, QPointF, QSize, QPoint, QRect, QObject, QUrl,
                              pyqtSignal, QEvent)
    from PyQt5.QtGui import (QImage, QPainter, QColor, QCursor, QKeySequence, QPen,
                             QPixmap, QIcon, QDesktopServices, QPalette, QFont,
                             QFontMetrics, QIntValidator, QTextDocument, QTextCursor, QTextCharFormat,
                             QTextFormat, QTextBlockFormat, QFontMetricsF)
    from PyQt5.QtWidgets import (
        QAbstractScrollArea, QApplication, QComboBox, QFileDialog, QInputDialog,
        QLineEdit, QMainWindow, QMenu, QMessageBox, QTabWidget, QToolBar,
        QAction, QActionGroup, QDockWidget, QListView, QListWidget,
        QListWidgetItem, QTreeWidget, QTreeWidgetItem, QLabel, QFrame, QGridLayout,
        QVBoxLayout, QScrollArea, QWidget, QToolButton, QSizePolicy, QDialog, QTextBrowser,
        QDialogButtonBox, QSlider, QHBoxLayout, QAbstractItemView, QTextEdit, QSpinBox, QPushButton, QWidgetAction, QPlainTextEdit)


try:                                      # one running SuReader: a second start hands its files over
    try:
        from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    except ImportError:
        from PyQt5.QtNetwork import QLocalServer, QLocalSocket
except Exception:                         # pragma: no cover
    QLocalServer = QLocalSocket = None


try:                                      # printing is optional
    try:
        from PyQt6.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog
    except ImportError:
        from PyQt5.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog
except ImportError:
    QPrinter = QPrintDialog = QAbstractPrintDialog = None


def ev_pos(ev):
    """Event position in widget coordinates (QPoint), Qt5 and Qt6."""
    return ev.position().toPoint() if hasattr(ev, "position") else ev.pos()


def ev_global(ev):
    return ev.globalPosition().toPoint() if hasattr(ev, "globalPosition") else ev.globalPos()


def run_exec(obj, *a):
    return (obj.exec if hasattr(obj, "exec") else obj.exec_)(*a)


APP_NAME = "SuReader"
APP_VERSION = "2.7.0"
APP_URL = "https://github.com/mdibrahimkh217-stack/SuReader"
BASE = 96.0 / 72.0          # 100% zoom == 96 dpi, like SumatraPDF
MIN_Z, MAX_Z = 0.05 * BASE, 64 * BASE
MARGIN, GAP = 10, 10
FULL_RENDER_LIMIT = 16_000_000   # pixels; bigger pages are rendered clipped

# Memory budget of the whole app (all tabs together): never less than MEM_FLOOR and never more than
# MEM_SHARE of the memory that is free for it. "Free for it" = what the system still has available
# plus what the app already holds in its caches, so the limit does not shrink just because the app
# itself is using memory, but it does shrink when another program takes memory.
MEM_SHARE = 0.25        # hard upper limit of the page caches of ALL tabs together
MEM_FLOOR = 0.05        # background tabs together keep at most this much; the open tab gets the rest
MEM_GROW_FILL = 0.9     # grow only while the caches are below this part of the limit
MEM_TICK_MS = 1000      # how often memory is checked
MEM_ZOOM_STABLE = 3.0   # seconds the zoom must stay unchanged before growing
MEM_IDLE = 1.0          # seconds scrolling must have stopped before growing
PEAK_SHARE = 0.25       # drawing ONE page may use at most this share of the memory free at that moment
PEAK_FACTOR = 3.3       # measured: drawing a page needs ~3x the size of its finished picture for a moment
LOW_KEEP = 160          # low-resolution previews kept per tab (fewer under memory pressure)
LOW_KEEP_TIGHT = 30

def _mem_available():
    """MemAvailable from /proc/meminfo in bytes, or None when it cannot be read."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024
    except Exception:
        pass
    return None


def _release_memory():
    """Give freed memory back to the system."""
    try:
        gc.collect()
        with contextlib.suppress(Exception):
            pymupdf.TOOLS.store_shrink(100)       # MuPDF's own cache of decoded images / glyphs
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


class MemoryGovernor(QObject):
    """One memory budget for the whole app. Every PdfView registers here; once a second the governor
    measures what all the page caches hold and tells each tab how many pages around the view it may
    keep. Background tabs are cut back first, the open tab gets the rest, and the total never goes
    above MEM_SHARE. Only the pages that are on screen are always kept."""

    def __init__(self):
        super().__init__()
        self.views = weakref.WeakSet()
        self.extras = weakref.WeakSet()      # other caches (thumbnails): need _mem_bytes() / _mem_shrink()
        self.mem_fn = _mem_available
        self.stats = {}
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.tick)
        self._timer.start(MEM_TICK_MS)

    def register(self, view):
        self.views.add(view)

    def register_extra(self, obj):
        self.extras.add(obj)

    def poke(self):
        QTimer.singleShot(0, self.tick)

    def tick(self):
        """A failure here must never reach the user: fall back to the smallest safe state."""
        try:
            self._tick()
        except Exception:
            with contextlib.suppress(Exception):
                for v in list(self.views):
                    v._apply_half(0, hidden=not v.isVisible(), tight=True)

    def _tick(self):
        views = [v for v in list(self.views) if v.doc is not None and v.sizes]
        if not views:
            return
        now = time.monotonic()
        avail = self.mem_fn()
        act = [v for v in views if v.isVisible()]
        hid = [v for v in views if not v.isVisible()]
        if avail is None:                                    # cannot measure: small and fixed
            for v in hid:
                v._apply_half(0, hidden=True, tight=True)
            for v in act:
                v._apply_half(min(v._half, 2), hidden=False, tight=True)
            return
        extra = list(self.extras)
        used = sum(v._cache_bytes() for v in views) + sum(e._mem_bytes() for e in extra)
        base = avail + used
        cap, floor = MEM_SHARE * base, MEM_FLOOR * base
        before = used
        over = used > cap
        if over:
            for e in extra:
                e._mem_shrink()
        # 1) background tabs: together at most MEM_FLOOR
        for v in hid:
            allow = floor / len(hid)
            pb, nv = v._page_bytes(), v._nvis()
            pages = int(allow // pb)
            if pages < nv:
                v._apply_half(0, hidden=True, tight=True, drop_all=True)
            else:
                v._apply_half(min(v._half, (pages - nv) // 2), hidden=True, tight=True)
        # 2) open tab(s): everything that is left of the limit
        left = cap - sum(v._cache_bytes() for v in hid) - sum(e._mem_bytes() for e in extra)
        for v in act:
            mine = v._cache_bytes()
            allow = max(0.0, left / len(act))
            pb, nv = v._page_bytes(), v._nvis()
            hmax = max(0, (int(allow // pb) - nv) // 2)
            tight = mine > allow
            if v._half > hmax or tight:
                v._apply_half(min(v._half, hmax), hidden=False, tight=True)
            elif (mine < MEM_GROW_FILL * allow and v._zoom_age(now) > MEM_ZOOM_STABLE
                  and now - v._last_scroll > MEM_IDLE):
                top = min(int((MEM_GROW_FILL * allow) // pb - nv) // 2, len(v.sizes))
                if top > v._half:
                    v._apply_half(v._half + max(1, (top - v._half) // 6), hidden=False, tight=False)
        after = sum(v._cache_bytes() for v in views) + sum(e._mem_bytes() for e in extra)
        self.stats = dict(avail=avail, used=after, cap=cap, floor=floor, tabs=len(views))
        if before - after > 64 * 1024 * 1024:
            _release_memory()


_GOV = None


def _governor():
    global _GOV
    if _GOV is None:
        _GOV = MemoryGovernor()
    return _GOV

TOOLS = [("hand", "Hand", "H"), ("select", "Select", "T"),
         ("highlight", "Highlight", "L"), ("underline", "Underline", "U"),
         ("strike", "Strikeout", "K"), ("pen", "Pen", "P"),
         ("note", "Note", "N"), ("textbox", "Textbox", "X")]
MARKUP = ("highlight", "underline", "strike")
COLOR_KINDS = ("highlight", "underline", "strike", "pen")      # tools that have their own colour
KIND_LABELS = {"highlight": "Highlight", "underline": "Underline", "strike": "Strikeout", "pen": "Pen"}
SLOTS = 7                                  # colours per tool
OLD_COLOR_NAMES = ["Yellow", "Red", "Green", "Pink", "Blue", "Orange", "Black"]    # older settings used names
# every colour is CMYK, in percent (c, m, y, k): the PDF gets exactly these inks
DEFAULT_PALETTE = {k: [(0, 0, 100, 0), (0, 100, 100, 0), (100, 0, 100, 0), (0, 50, 0, 0),
                       (100, 100, 0, 0), (0, 50, 100, 0), (0, 0, 0, 100)] for k in COLOR_KINDS}
NOTE_COLOR = (0.0, 0.0, 1.0, 0.0)          # notes are yellow
TB_BASE_PT = 12.0                          # text box text size at 100 %
TB_BLACK, TB_WHITE = (0, 0, 0, 100), (0, 0, 0, 0)
_FH = getattr(QTextBlockFormat, "FixedHeight", None)          # Qt5 / Qt6 enum spelling
if _FH is None:
    _FH = QTextBlockFormat.LineHeightTypes.FixedHeight
_FHV = getattr(_FH, "value", _FH)
# How the smooth scrolling feels (lines are in tenths: 40 = 4.0 lines; times in ms)
SMOOTH_DEFAULTS = {"sm_wheel_lines": 34, "sm_wheel_ms": 400,
                   "sm_arrow_lines": 25, "sm_arrow_ms": 170, "sm_arrow_run": 100,
                   "sm_page_ms": 445, "sm_page_pct": 90, "sm_jump_screens": 4,
                   # wheel: the more notches per second the hand turns (remembered for sm_rate_tau ms), the further
                   # each notch goes, from sm_wheel_scale of a plain notch up to a whole one, and the less it glides.
                   # sm_rate_lo..sm_rate_hi (notches/s) is the ramp; sm_rate_hi follows the user's own fast turns.
                   "sm_wheel_scale": 0.5, "sm_rate_tau": 1000, "sm_rate_lo": 8.0, "sm_rate_hi": 32.0,
                   "sm_rate_hi_min": 20.0, "sm_rate_hi_max": 48.0, "sm_rate_learn": 0.2}
MARKUP_TYPES = {"highlight": "Highlight", "underline": "Underline", "strike": "StrikeOut"}
MARKUP_LABELS = {"highlight": "highlight", "underline": "underline", "strike": "strikeout"}
HANDLE_CURSORS = {"n": Qt.CursorShape.SizeVerCursor, "s": Qt.CursorShape.SizeVerCursor,
                  "e": Qt.CursorShape.SizeHorCursor, "w": Qt.CursorShape.SizeHorCursor,
                  "nw": Qt.CursorShape.SizeFDiagCursor, "se": Qt.CursorShape.SizeFDiagCursor,
                  "ne": Qt.CursorShape.SizeBDiagCursor, "sw": Qt.CursorShape.SizeBDiagCursor}
CURSORS = {"hand": Qt.CursorShape.OpenHandCursor, "select": Qt.CursorShape.IBeamCursor,
           "highlight": Qt.CursorShape.IBeamCursor, "underline": Qt.CursorShape.IBeamCursor,
           "strike": Qt.CursorShape.IBeamCursor, "pen": Qt.CursorShape.CrossCursor,
           "note": Qt.CursorShape.CrossCursor, "textbox": Qt.CursorShape.CrossCursor,
           "erase": Qt.CursorShape.PointingHandCursor}


def make_dark_palette():
    p = QPalette()
    R, G = QPalette.ColorRole, QPalette.ColorGroup
    for role, col in ((R.Window, (45, 45, 48)), (R.WindowText, (225, 225, 225)),
                      (R.Base, (30, 30, 32)), (R.AlternateBase, (45, 45, 48)),
                      (R.ToolTipBase, (60, 60, 64)), (R.ToolTipText, (225, 225, 225)),
                      (R.Text, (225, 225, 225)), (R.Button, (58, 58, 62)),
                      (R.ButtonText, (225, 225, 225)), (R.BrightText, (255, 90, 90)),
                      (R.Link, (110, 170, 255)), (R.Highlight, (60, 110, 200)),
                      (R.HighlightedText, (255, 255, 255))):
        p.setColor(role, QColor(*col))
    for role in (R.Text, R.ButtonText, R.WindowText):
        p.setColor(G.Disabled, role, QColor(125, 125, 125))
    return p


_cmyk_cache = {}


def cmyk_rgb(c):
    """Screen colour (r, g, b in 0-1) of a CMYK colour given in percent. It is MuPDF's own conversion,
    so a swatch looks exactly like the annotation on the page."""
    c = tuple(int(v) for v in c)
    r = _cmyk_cache.get(c)
    if r is None:
        try:
            px = pymupdf.Pixmap(pymupdf.csCMYK, pymupdf.IRect(0, 0, 1, 1), False)
            px.set_pixel(0, 0, tuple(int(round(v * 255 / 100.0)) for v in c))
            r = tuple(v / 255.0 for v in pymupdf.Pixmap(pymupdf.csRGB, px).pixel(0, 0)[:3])
        except Exception:
            k = 1 - c[3] / 100.0
            r = tuple((1 - c[i] / 100.0) * k for i in range(3))
        _cmyk_cache[c] = r
    return r


def pdf_cmyk(c):
    """CMYK in percent -> the 0-1 tuple PyMuPDF wants."""
    return tuple(v / 100.0 for v in c)


def swatch_pixmap(cmyk, w, h, tick=False, round_=False):
    """A colour swatch. cmyk None = no colour (white with a red slash). `tick` draws a check mark."""
    pm = QPixmap(w, h)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r = QRectF(0.5, 0.5, w - 1, h - 1)
    rgb = None
    if cmyk is None:
        fill = QColor(255, 255, 255)
    else:
        rgb = cmyk_rgb(cmyk)
        fill = qcolor(rgb)
    p.setPen(QPen(QColor(110, 110, 110), 1))
    p.setBrush(fill)
    if round_:
        p.drawEllipse(r)
    else:
        p.drawRect(r)
    if cmyk is None:
        p.setPen(QPen(QColor(210, 40, 40), 1.5))
        p.drawLine(QPointF(3, h - 3), QPointF(w - 3, 3))
    if tick:
        lum = 1.0 if rgb is None else 0.3 * rgb[0] + 0.59 * rgb[1] + 0.11 * rgb[2]
        p.setPen(QPen(QColor(255, 255, 255) if lum < 0.5 else QColor(0, 0, 0), 2.2))
        cx, cy = w / 2.0, h / 2.0
        p.drawLine(QPointF(cx - 7, cy), QPointF(cx - 2.5, cy + 4))
        p.drawLine(QPointF(cx - 2.5, cy + 4), QPointF(cx + 6, cy - 4.5))
    p.end()
    return pm


def close_popups():
    w = QApplication.activePopupWidget()
    while w is not None:
        w.close()
        w = QApplication.activePopupWidget()


class SwatchItem(QWidget):
    """A narrow menu row: only a round colour (no name); the selected one has a check mark beside it."""

    def __init__(self, cmyk, callback, tick=False):
        super().__init__()
        self.cmyk, self.cb, self.tick, self._hover = cmyk, callback, tick, False
        self.setFixedSize(66, 28)
        self.setMouseTracking(True)

    def set_state(self, cmyk, tick):
        self.cmyk, self.tick = cmyk, tick
        self.update()

    def enterEvent(self, ev):
        self._hover = True
        self.update()

    def leaveEvent(self, ev):
        self._hover = False
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        pal = self.palette()
        if self._hover:
            c = pal.color(QPalette.ColorRole.Highlight)
            c.setAlpha(110)
            p.fillRect(self.rect(), c)
        p.drawPixmap(10, 4, swatch_pixmap(self.cmyk, 20, 20, round_=True))
        if self.tick:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(pal.color(QPalette.ColorRole.Text), 2))
            p.drawLine(QPointF(40, 14), QPointF(44.5, 18.5))
            p.drawLine(QPointF(44.5, 18.5), QPointF(53, 9.5))
        p.end()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            close_popups()
            self.cb()


def swatch_action(menu, cmyk, callback, tick=False):
    act = QWidgetAction(menu)
    item = SwatchItem(cmyk, callback, tick)
    act.setDefaultWidget(item)
    menu.addAction(act)
    return item


def qcolor(rgb, alpha=255):
    return QColor(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255), alpha)


def trash_icon(size=20, light=False):
    pm = QPixmap(size, size)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 20.0
    p.setPen(QPen(QColor(245, 245, 245) if light else QColor(60, 60, 70), 1.5 * s))     # white in dark mode
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(4 * s, 5.5 * s), QPointF(16 * s, 5.5 * s))                  # lid
    p.drawLine(QPointF(8 * s, 5.5 * s), QPointF(8 * s, 3.5 * s))
    p.drawLine(QPointF(8 * s, 3.5 * s), QPointF(12 * s, 3.5 * s))
    p.drawLine(QPointF(12 * s, 3.5 * s), QPointF(12 * s, 5.5 * s))
    p.drawRect(QRectF(5.5 * s, 5.5 * s, 9 * s, 11 * s))                              # bin
    p.drawLine(QPointF(8.5 * s, 8 * s), QPointF(8.5 * s, 14 * s))
    p.drawLine(QPointF(11.5 * s, 8 * s), QPointF(11.5 * s, 14 * s))
    p.end()
    return QIcon(pm)


class TbEditor(QTextEdit):
    """Types a text box right on the page: plain text, no wrapping, transparent.
    Esc keeps the text. The page code makes it exactly as big as its text."""
    finished = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self._closing = False
        self.hold = False                 # a click on the frame / handle: keep typing
        self.busy = False                 # the colour window is open
        self.setAcceptRichText(False)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setContentsMargins(0, 0, 0, 0)
        self.viewport().setAutoFillBackground(False)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Escape:
            self.finished.emit()
            return
        super().keyPressEvent(ev)

    def focusOutEvent(self, ev):
        super().focusOutEvent(ev)
        if self._closing:
            return
        if ev.reason() in (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason):
            return                                   # another window / the colour dialog: keep editing
        QTimer.singleShot(0, self._focus_lost)       # (a click on the frame arrives a moment later)

    def _focus_lost(self):
        if self._closing or self.busy:
            return
        if self.hold:
            self.hold = False
            self.setFocus()
            return
        if not self.hasFocus():
            self.finished.emit()


class TbPill(QFrame):
    """The small bar above a text box being typed: text colour and delete."""
    color_clicked = pyqtSignal()
    delete_clicked = pyqtSignal()
    grabbed = pyqtSignal()                # the mouse went down on the bar: the box keeps being edited
    rotate_clicked = pyqtSignal(int)      # -90 / +90: turn the box

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("tbpill")
        self.setStyleSheet("#tbpill { background: palette(window); border: 1px solid palette(mid); border-radius: 13px; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 3, 8, 3)
        lay.setSpacing(8)
        self._cmyk = None
        self.color_btn = QToolButton()
        self.color_btn.setFixedSize(26, 26)
        self.color_btn.setIconSize(QSize(22, 22))
        self.color_btn.setAutoRaise(True)
        self.color_btn.setToolTip("Text colour")
        self.color_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.color_btn.clicked.connect(lambda checked=False: self.color_clicked.emit())
        self.del_btn = QToolButton()
        self.del_btn.setFixedSize(26, 26)
        self.del_btn.setIconSize(QSize(20, 20))
        self.del_btn.setAutoRaise(True)
        self.del_btn.setIcon(trash_icon(20))
        self.del_btn.setToolTip("Delete the text box")
        self.del_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.del_btn.clicked.connect(lambda checked=False: self.delete_clicked.emit())
        self.rotl_btn, self.rotr_btn = QToolButton(), QToolButton()
        for b_, txt, tip, d_ in ((self.rotl_btn, "\u21ba", "Turn the text box left (90\u00b0)", -90),
                                 (self.rotr_btn, "\u21bb", "Turn the text box right (90\u00b0)", 90)):
            b_.setText(txt)
            b_.setFixedSize(26, 26)
            b_.setAutoRaise(True)
            b_.setToolTip(tip)
            b_.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            f_ = b_.font()
            f_.setPointSize(f_.pointSize() + 4)
            b_.setFont(f_)
            b_.clicked.connect(lambda checked=False, d=d_: self.rotate_clicked.emit(d))
        for w_ in (self.color_btn, self.rotl_btn, self.rotr_btn, self.del_btn):
            w_.pressed.connect(self.grabbed.emit)
            lay.addWidget(w_)
        self.hide()

    def mousePressEvent(self, ev):
        self.grabbed.emit()
        super().mousePressEvent(ev)

    def set_dark(self, dark):
        dark = bool(dark)
        if dark != getattr(self, "_dark", None):
            self._dark = dark
            self.del_btn.setIcon(trash_icon(20, dark))

    def set_values(self, cmyk):
        cmyk = tuple(cmyk)
        if cmyk != self._cmyk:
            self._cmyk = cmyk
            self.color_btn.setIcon(QIcon(swatch_pixmap(cmyk, 22, 22, round_=True)))


class PdfView(QAbstractScrollArea):
    changed = pyqtSignal()
    modified_changed = pyqtSignal()
    loaded = pyqtSignal()
    content_changed = pyqtSignal(int)
    search_changed = pyqtSignal()
    undo_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = None
        self.path = None
        self.modified = False
        self.sizes = []        # (w, h) of each page in PDF points, NOT rotated: the space of text and annotations
        self.rots = []         # rotation of each page (0, 90, 180, 270): saved in the PDF itself
        self.dsizes = []       # (w, h) of each page as it is shown (width and height swap at 90 / 270)
        self.rows = []         # list of rows; each row is a list of page indexes (-1 = blank)
        self.row_tops, self.row_hs = [], []
        self.page_pos, self.page_row = {}, {}
        self.mode = "single"   # single | facing | book
        self.zoom = BASE
        self.cw = self.ch = 0
        self.fit = "width"     # "width" | "page" | None
        self.cache = OrderedDict()
        self.last = {}
        self.words_cache = {}
        self._ft_cache = {}
        self._fast = False
        self._right_zoomed = False
        self._render_ms = 0.0              # how long a page takes to draw (scans: 150+ ms), moving average
        self._rpan = None                  # right button held: the page moves like with the hand
        self._rstart = None
        self._rmoved = False
        self._pan = None
        self._press = None
        self._moved = False
        self._selecting = False
        self.sel = None        # ((page, word), (page, word))
        self._stroke = None
        self._stroke_page = None
        self._cur_shape = None
        self.rect_sel = None        # adjustable rectangle: {"page": i, "rect": Rect}
        self._rect_drag = None
        self.tool = "hand"
        self.colors = {k: DEFAULT_PALETTE[k][0] for k in COLOR_KINDS}     # CMYK % of each tool
        self.tb_defaults = {"c": TB_BLACK, "fs": 14.0}          # colour / size a new text box starts with
        self.on_tb_defaults = None
        self._tb_drag = None               # move / scale of the box being edited
        self._tb_new = None                # Textbox tool pressed: where the new box starts
        self._tb_cur = False               # a text box cursor is showing
        self._tb_busy = False
        self.smooth_scroll = True          # the mouse wheel glides instead of jumping
        self.sm = SMOOTH_DEFAULTS          # how it feels (fixed)
        self._sm_target = None
        self._sm_last = None
        self._sm_prev = None
        self._wh_t = 0.0                   # wheel: time of the last notch, its direction, how fast the hand is turning
        self._wh_up = True
        self._wh_rate = 0.0                # notches per second, with a fading memory
        self._wh_peak = 0.0                # the fastest it got in this run of turning
        self._wh_n = 0
        self._wh_t0 = 0.0                  # when this run of turning began
        self._wh_hi = float(SMOOTH_DEFAULTS["sm_rate_hi"])   # learned: the rate that counts as "fast" for this hand
        self._sm_timer = QTimer(self)
        self._sm_timer.setInterval(15)
        self._sm_timer.setSingleShot(True)             # re-armed after every step: no ticks pile up when drawing is slow
        self._sm_timer.timeout.connect(self._smooth_step)
        self._tb_edit = None               # text being typed right on the page
        self._tb_editor = None
        self._tb_clean = None              # page picture without the box while it is edited
        self._tb_pill = None
        self._over_box = False
        self._ft_cache = {}
        self.render_pct = 5                # % of the book kept rendered around the view (fixed: 5 % for every PDF)
        self.menu_factory = None
        self.zoom_pct = 10        # % zoom change per wheel notch
        self.wheel_down_in = False  # fixed: wheel up = zoom in, wheel down = zoom out (+/-)
        self.hl_mode = "auto"      # highlight tool: "rect" | "text" | "auto"
        self.dark = False
        self.invert = False       # pages drawn with inverted colours (night reading)
        self._pw = None
        self.repaired = False     # opened from an in-memory repaired copy of a damaged file
        self.links_cache = {}
        self.nav_stack = []
        self._over_link = False
        self.home = None
        self._journal = False     # PyMuPDF journal = undo/redo history of every change
        self._saved_pos = 0       # journal position that matches the file on disk
        self.touched = set()      # pages changed in this session (re-read after undo/redo)
        self.search_text = ""
        self.hits = []          # [(page, Rect)]
        self.hit_map = {}       # page -> [(hit index, Rect)]
        self.hit_idx = -1
        self.searching = False
        self._s_page = 0
        self._s_from = 0
        self._s_pending = False
        self.search_timer = QTimer(self)
        self.search_timer.setInterval(1)
        self.search_timer.timeout.connect(self._search_step)

        self.settle = QTimer(self)
        self.settle.setSingleShot(True)
        self.settle.setInterval(140)
        self.settle.timeout.connect(self._settled)
        self.low = OrderedDict()           # cheap low-resolution previews (shown while scrolling fast)
        self._need = False                 # a visible page is still waiting for its sharp rendering
        self._last_scroll = 0.0
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render_step)
        self._half = 1                     # pages kept on each side of the view; set by the MemoryGovernor
        self._soft = set()                 # cache keys drawn at reduced sharpness (too little free memory)
        self._lowmem = False               # a page on screen is shown reduced / not drawn: tell the user
        self._low_max = LOW_KEEP
        self._zoom_seen, self._zoom_t = self.zoom, 0.0
        _governor().register(self)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.horizontalScrollBar().valueChanged.connect(self._scrolled)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.verticalScrollBar().setSingleStep(48)
        self.horizontalScrollBar().setSingleStep(48)
        self.viewport().setMouseTracking(True)
        self.set_tool("hand")

    # ------------------------------------------------------------ document
    @staticmethod
    def _try_repair(path):
        """For a PDF that opens with 0 pages because its cross-reference chain is damaged
        (e.g. an incremental update whose /Prev points at itself): return a repaired in-memory
        Document, or None. The file on disk is not touched."""
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            return None
        cands = []
        sx = [(m.start(), int(m.group(1))) for m in re.finditer(rb"startxref\s+(\d+)", data)]
        if len(sx) >= 2:                       # 1) /Prev that points to its own xref section
            last_off, prev_off = sx[-1][1], sx[-2][1]
            m = None
            for m in re.finditer(rb"/Prev\s+%d\b" % last_off, data):
                pass
            if m is not None and m.start() > last_off and len(str(prev_off)) == len(str(last_off)):
                num = m.group(0)[:len(m.group(0)) - len(str(last_off))] + str(prev_off).encode()
                cands.append(data[:m.start()] + num + data[m.end():])
        i = data.rfind(b"startxref")           # 2) make MuPDF rebuild the xref by scanning
        if i >= 0:
            cands.append(data[:i] + b"startxxxx" + data[i + 9:])
        pymupdf.TOOLS.mupdf_display_errors(False)
        try:
            for c in cands:
                try:
                    d = pymupdf.open(stream=c, filetype="pdf")
                    if d.page_count > 0:
                        return d
                    d.close()
                except Exception:
                    pass
        finally:
            pymupdf.TOOLS.mupdf_display_errors(True)
        return None

    def load(self, path, keep=False):
        doc = pymupdf.open(path)
        repaired = False
        if doc.page_count == 0 and doc.is_pdf and not doc.needs_pass:
            fixed = self._try_repair(path)
            if fixed is not None:
                doc.close()
                doc, repaired = fixed, True
        pw = None
        if doc.needs_pass:
            pw = self._pw if keep else None        # reload of the same file: reuse the password
            if not (pw and doc.authenticate(pw)):
                pw, ok = QInputDialog.getText(self, "Password", "Document is encrypted:",
                                              QLineEdit.EchoMode.Password)
                if not ok or not doc.authenticate(pw):
                    raise ValueError("Wrong password")
        if doc.page_count == 0:
            doc.close()
            raise ValueError("This document has no readable pages (the file may be damaged).")
        self._pw = pw
        self.repaired = repaired
        prev = self.current_page() if (keep and self.doc is not None and not self.doc.is_closed) else 0
        old, self.doc = self.doc, doc
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        self.path = path
        self._journal, self._saved_pos, self.touched = False, 0, set()
        if doc.is_pdf:
            try:
                doc.journal_enable()
                self._journal = True
            except Exception:
                pass
        if self.home is not None:
            self.home.hide()
        self._sync_scrollbars()
        self._read_geometry(doc)
        self.cache.clear()
        self.last.clear()
        self.words_cache.clear()
        self.links_cache.clear()
        self.nav_stack = []
        self.clear_search()
        self.sel = None
        if not keep:
            self.fit = "width"
        self._build_rows()
        self._relayout()
        if self.fit:
            self._apply_fit(prev)
        else:
            self.goto_page(prev)
        if self.modified:
            self.modified = False
            self.modified_changed.emit()
        self.viewport().update()
        self.changed.emit()
        self.loaded.emit()

    def set_dark(self, dark):
        """Dark user interface. The pages themselves are never recoloured."""
        self.dark = dark
        if self.home is not None:
            self.home.set_dark(dark)
        self.viewport().update()

    def set_invert(self, on):
        """Invert the colours of the pages (the interface keeps its own colours)."""
        self.invert = bool(on)
        self.viewport().update()

    def _sync_scrollbars(self):
        """No scroll bars while the start page is shown (they would be dead)."""
        off = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        self.setVerticalScrollBarPolicy(off if self.doc is None else Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(off if self.doc is None else Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def attach_home(self, home):
        self.home = home
        self._sync_scrollbars()
        home.setGeometry(self.viewport().rect())
        home.show()

    @property
    def page_count(self):
        return len(self.sizes)

    # ----------------------------------------------------------- save/dirty
    def _set_modified(self, v=True):
        if self.modified != v:
            self.modified = v
            self.modified_changed.emit()

    def write_to(self, path):
        """Safely write the in-memory document (including annotations) to `path`.
        Written to a temporary file next to the target, verified, and only then moved over
        the target, so a failed or corrupt write can never damage an existing file."""
        self._tb_end_edit(True)                                  # a text box still being typed
        folder = os.path.dirname(os.path.abspath(path))
        tmp = os.path.join(folder, ".%s.sureader-tmp" % os.path.basename(path))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            kw = {"garbage": 0, "deflate": False}
            if self._pw:
                # password-protected document: MuPDF forgets the encryption once authenticated,
                # so encrypt the saved file again with the password the user entered
                kw.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=self._pw,
                          owner_pw=self._pw, permissions=self.doc.permissions)
            else:
                kw["encryption"] = pymupdf.PDF_ENCRYPT_KEEP     # keeps owner-only protection
            # garbage=0 keeps the file layout untouched, but MuPDF must then parse EVERY object,
            # so one damaged / unused object (which viewers like Firefox never touch) makes the
            # save fail with "invalid key in dict". Retry with garbage=1, which skips unused objects.
            err = None
            for level in (0, 1, 2):
                kw["garbage"] = level
                try:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    self.doc.save(tmp, **kw)
                    err = None
                    break
                except Exception as e:
                    err = err or e
            if err is not None:
                raise err
            chk = pymupdf.open(tmp)
            try:
                if self._pw and not chk.needs_pass:
                    raise ValueError("verification failed: the password protection was not preserved")
                if chk.needs_pass and self._pw:
                    chk.authenticate(self._pw)
                if not chk.needs_pass and (not chk.is_pdf or chk.page_count != self.page_count):
                    raise ValueError("verification failed: the written file has %d pages instead of %d"
                                     % (chk.page_count, self.page_count))
            finally:
                chk.close()
            _release_handles(path)
            os.replace(tmp, path)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise
        finally:
            QApplication.restoreOverrideCursor()

    def _mark_saved(self):
        self._saved_pos = self.doc.journal_position()[0] if self._journal else 0
        self._set_modified(False)
        self.repaired = False
        self.undo_changed.emit()

    def save(self, reload=False):
        """Replace the original file with the annotated document (raises on failure).
        The open document stays loaded, so undo/redo keeps working after saving."""
        self.write_to(self.path)
        self._mark_saved()
        if reload:
            self.load(self.path, keep=True)

    def save_as(self, path, reload=False):
        """Save a copy under a new name (raises on failure); this tab continues with the new file."""
        self.write_to(path)
        self._mark_saved()
        if os.path.abspath(path) != os.path.abspath(self.path or ""):
            self.path = path
            self.changed.emit()
            self.loaded.emit()
        if reload:
            self.load(path, keep=True)

    # ---------------------------------------------------------- undo / redo
    @contextlib.contextmanager
    def op(self, name):
        """Group every change made inside the block into ONE undoable step."""
        started = False
        if self._journal:
            try:
                if self.doc.journal_position()[0] < self._saved_pos:
                    self._saved_pos = -1          # history branched away from the saved file
                self.doc.journal_start_op(name)
                started = True
            except Exception:
                started = False
        try:
            yield
        finally:
            if started:
                try:
                    self.doc.journal_stop_op()
                except Exception:
                    pass
        self._changed()

    def _changed(self):
        if self._journal:
            try:
                self._set_modified(self.doc.journal_position()[0] != self._saved_pos)
            except Exception:
                self._set_modified(True)
        else:
            self._set_modified(True)
        self.undo_changed.emit()

    def _touch(self, pages):
        self.touched.update(pages)
        for i in pages:
            self.invalidate(i)

    def can_undo(self):
        try:
            return self._journal and bool(self.doc.journal_can_do()["undo"])
        except Exception:
            return False

    def can_redo(self):
        try:
            return self._journal and bool(self.doc.journal_can_do()["redo"])
        except Exception:
            return False

    def undo_name(self):
        try:
            return self.doc.journal_op_name(self.doc.journal_position()[0] - 1)
        except Exception:
            return ""

    def redo_name(self):
        try:
            return self.doc.journal_op_name(self.doc.journal_position()[0])
        except Exception:
            return ""

    def _journal_step(self, direction):
        self._tb_end_edit(True)
        if direction < 0 and not self.can_undo():
            return False
        if direction > 0 and not self.can_redo():
            return False
        self.sel = None
        self.rect_sel = None
        self._rect_drag = None
        gc.collect()                       # no stray Page objects may survive an undo/redo
        (self.doc.journal_undo if direction < 0 else self.doc.journal_redo)()
        for i in sorted(self.touched):
            try:
                pg = self.doc.load_page(i)
                self.doc.reload_page(pg)
                del pg
            except Exception:
                pass
            self.invalidate(i)
        self._refresh_geometry(sorted(self.touched))          # a rotation may have come or gone
        self._changed()
        return True

    def undo(self):
        return self._journal_step(-1)

    def redo(self):
        return self._journal_step(1)

    # -------------------------------------------------------------- layout
    def _build_rows(self):
        n = len(self.sizes)
        if n == 0:
            self.rows = []
        elif self.mode == "single":
            self.rows = [[i] for i in range(n)]
        elif self.mode == "facing":
            self.rows = [[i, i + 1] if i + 1 < n else [i] for i in range(0, n, 2)]
        else:  # book: cover page alone on the right
            self.rows = [[-1, 0]] + [[i, i + 1] if i + 1 < n else [i] for i in range(1, n, 2)]

    @staticmethod
    def _page_geometry(p):
        r = p.rect                                   # as shown (rotation applied)
        rot = p.rotation % 360
        if rot in (90, 270):
            return (r.height, r.width), rot, (r.width, r.height)
        return (r.width, r.height), rot, (r.width, r.height)

    def _read_geometry(self, doc):
        self.sizes, self.rots, self.dsizes = [], [], []
        for p in doc:
            nat, rot, dis = self._page_geometry(p)
            self.sizes.append(nat)
            self.rots.append(rot)
            self.dsizes.append(dis)

    def _n2d(self, i, x, y):
        """Point of the page's own space (text, annotations) -> point of the page as it is shown."""
        r = self.rots[i] if i < len(self.rots) else 0
        if r == 0:
            return x, y
        W, H = self.sizes[i]
        if r == 90:
            return H - y, x
        if r == 180:
            return W - x, H - y
        return y, W - x

    def _d2n(self, i, X, Y):
        r = self.rots[i] if i < len(self.rots) else 0
        if r == 0:
            return X, Y
        W, H = self.sizes[i]
        if r == 90:
            return Y, H - X
        if r == 180:
            return W - X, H - Y
        return W - Y, X

    def _n2d_rect(self, i, r):
        a, b = self._n2d(i, r.x0, r.y0), self._n2d(i, r.x1, r.y1)
        return pymupdf.Rect(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))

    def _d2n_rect(self, i, r):
        a, b = self._d2n(i, r.x0, r.y0), self._d2n(i, r.x1, r.y1)
        return pymupdf.Rect(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))

    def _refresh_geometry(self, pages):
        """Read size and rotation of `pages` again (after a rotation, undo or redo) and lay out again.
        Returns the pages whose shape changed."""
        changed = []
        for i in pages:
            if not 0 <= i < len(self.sizes):
                continue
            try:
                pg = self.doc.load_page(i)
                g = self._page_geometry(pg)
                del pg
            except Exception:
                continue
            if g != (self.sizes[i], self.rots[i], self.dsizes[i]):
                self.sizes[i], self.rots[i], self.dsizes[i] = g
                changed.append(i)
        if changed:
            for i in changed:
                self.last.pop(i, None)
                self.invalidate(i)
            self._apply_fit(changed[0])              # the changed page is shown, whatever the zoom setting
        return changed

    def rotate_page(self, i, delta):
        """Turn page i by `delta` degrees (90 = clockwise). It is written into the PDF, so it is saved
        with the file, and it is one undoable step like an annotation."""
        if self.doc is None or not self.sizes:
            return False
        if not self.doc.is_pdf:
            QMessageBox.information(self, "Rotate", "Pages can be rotated in PDF files only.")
            return False
        i = max(0, min(len(self.sizes) - 1, i))
        self._tb_end_edit(True)
        self.sel = None
        self.rect_sel = None
        self._rect_drag = None
        new = (self.rots[i] + delta) % 360
        with self.op("Rotate right" if delta > 0 else "Rotate left"):
            self.doc[i].set_rotation(new)
        self._touch([i])
        self._refresh_geometry([i])
        return True

    def _psize(self, row, i):
        return self.dsizes[i if i >= 0 else row[1]]

    def _relayout(self):
        if not self.sizes:
            return
        if getattr(self, "_sm_timer", None) is not None:
            self._smooth_stop()
        z = self.zoom
        widths, heights = [], []
        for row in self.rows:
            ws = [self._psize(row, i)[0] * z for i in row]
            widths.append(sum(ws) + GAP * (len(row) - 1))
            heights.append(max(self.dsizes[i][1] for i in row if i >= 0) * z)
        maxw = max(widths)
        self.cw = int(maxw + 2 * MARGIN)
        self.row_tops, self.page_pos, self.page_row = [], {}, {}
        y = MARGIN
        for r, row in enumerate(self.rows):
            self.row_tops.append(y)
            x = (self.cw - (widths[r] if self.mode == "single" else maxw)) / 2.0
            for i in row:
                if i >= 0:
                    self.page_pos[i] = (x, y)
                    self.page_row[i] = r
                x += self._psize(row, i)[0] * z + GAP
            y += heights[r] + GAP
        self.row_hs = heights
        self.ch = int(y - GAP + MARGIN)
        vp = self.viewport().size()
        hs, vs = self.horizontalScrollBar(), self.verticalScrollBar()
        hs.setRange(0, max(0, self.cw - vp.width()))
        hs.setPageStep(vp.width())
        vs.setRange(0, max(0, self.ch - vp.height()))
        vs.setPageStep(vp.height())

    def _x_off(self):
        return max(0, (self.viewport().width() - self.cw) // 2)

    def _locate(self, mx, my):
        """Viewport point -> (page, x_pt, y_pt) in PDF points."""
        if not self.row_tops:
            return 0, 0.0, 0.0
        xc = self.horizontalScrollBar().value() + mx - self._x_off()
        yc = self.verticalScrollBar().value() + my
        r = max(0, min(len(self.row_tops) - 1, bisect_right(self.row_tops, yc) - 1))
        z = self.zoom
        best = None
        for i in self.rows[r]:
            if i < 0:
                continue
            x, _ = self.page_pos[i]
            w = self.dsizes[i][0] * z
            d = 0 if x <= xc <= x + w else min(abs(xc - x), abs(xc - x - w))
            if best is None or d < best[0]:
                best = (d, i)
        i = best[1]
        x, y = self.page_pos[i]
        nx, ny = self._d2n(i, (xc - x) / z, (yc - y) / z)
        return i, nx, ny

    # ---------------------------------------------------------------- zoom
    def set_zoom(self, new_zoom, anchor=None, keep_fit=False):
        """Zoom so the document point under `anchor` (viewport coords)
        stays exactly under that same viewport position."""
        if not self.sizes:
            return
        new_zoom = max(MIN_Z, min(MAX_Z, new_zoom))
        self._smooth_stop()                           # a glide aims at pixels of the old zoom: let go of it
        if anchor is None:
            anchor = (self.viewport().width() // 2, self.viewport().height() // 2)
        mx, my = anchor
        i, px, py = self._locate(mx, my)
        self.zoom = new_zoom
        if not keep_fit:
            self.fit = None
        self._relayout()
        x, y = self.page_pos[i]
        px, py = self._n2d(i, px, py)
        self.horizontalScrollBar().setValue(round(x + px * new_zoom + self._x_off() - mx))
        self.verticalScrollBar().setValue(round(y + py * new_zoom - my))
        self.viewport().update()
        self.changed.emit()

    def zoom_by(self, factor, anchor=None):
        self._fast = True
        self.settle.start(int(self._quiet() * 1000) + 20)
        self.set_zoom(self.zoom * factor, anchor)

    def _fit_zoom(self, cur):
        vp = self.viewport().size()
        if self.mode == "single":
            wpt, hpt = self.dsizes[cur]
            cols = 1
        else:
            wpt = max(sum(self._psize(r, i)[0] for i in r) for r in self.rows)
            row = self.rows[self.page_row.get(cur, 0)]
            hpt = max(self.dsizes[i][1] for i in row if i >= 0)
            cols = max(len(r) for r in self.rows)
        zw = (vp.width() - 2 * MARGIN - GAP * (cols - 1)) / max(wpt, 1)
        if self.fit == "page":
            return min(zw, (vp.height() - 2 * MARGIN) / max(hpt, 1))
        return zw

    def _apply_fit(self, cur=None):
        if not self.sizes:
            return
        if not self.row_tops:
            self._relayout()
        if cur is None:
            cur = self.current_page()
        if self.fit:
            self.zoom = max(MIN_Z, min(MAX_Z, self._fit_zoom(cur)))
        self._relayout()
        self.goto_page(cur)
        self.viewport().update()
        self.changed.emit()

    def fit_width(self):
        self.fit = "width"
        self._apply_fit()

    def fit_page(self):
        self.fit = "page"
        self._apply_fit()

    def actual_size(self):
        self.set_zoom(BASE)

    def set_view_mode(self, mode):
        if mode == self.mode or not self.sizes:
            self.mode = mode
            return
        cur = self.current_page()
        self.mode = mode
        self._build_rows()
        self._relayout()
        if self.fit:
            self._apply_fit(cur)
        else:
            self.goto_page(cur)
        self.viewport().update()
        self.changed.emit()

    def _settled(self):
        self._fast = False
        self.viewport().update()
        self._schedule_render()

    # ---------------------------------------------- background page rendering
    def _schedule_render(self, delay=0):
        if not self._render_timer.isActive():
            self._render_timer.start(delay)

    def _visible_pages(self):
        if not self.row_tops:
            return []
        vs, vh = self.verticalScrollBar().value(), self.viewport().height()
        out = []
        for r in range(max(0, bisect_right(self.row_tops, vs) - 1), len(self.rows)):
            top = self.row_tops[r] - vs
            if top > vh:
                break
            if top + self.row_hs[r] >= 0:
                out += [i for i in self.rows[r] if i >= 0]
        return out

    def _note_render(self, t0):
        ms = (time.perf_counter() - t0) * 1000.0
        self._render_ms = ms if self._render_ms == 0.0 else 0.6 * self._render_ms + 0.4 * ms

    def _quiet(self):
        """How long the user must have stopped scrolling / zooming before sharp pages are drawn. Heavy
        (scanned) pages take 150+ ms each and block the window while they draw, so they wait longer."""
        return 0.12 if self._render_ms < 70 else 0.40

    def _prefetch_half(self):
        """Pages drawn ahead on each side while idle: fewer when every page is slow to draw."""
        h = self.render_half()
        if self._render_ms > 60:
            h = min(h, max(1, int(400 / self._render_ms)))
        return h

    def _peak_budget(self):
        """Most memory one page may need while it is being drawn (None = cannot be measured)."""
        avail = _governor().mem_fn()
        return None if avail is None else PEAK_SHARE * avail

    def _draw_need(self, i, z, dpr):
        w, h = self.dsizes[i]
        return w * z * dpr * h * z * dpr * 3 * PEAK_FACTOR

    def _fits(self, i, z, dpr):
        budget = self._peak_budget()
        return budget is None or self._draw_need(i, z, dpr) <= budget

    def _render_exact(self, i, key, z, dpr):
        t0 = time.perf_counter()
        ze, soft = z, False
        budget = self._peak_budget()
        if budget is not None:
            need = self._draw_need(i, z, dpr)
            if need > budget:                      # not enough free memory for a sharp page: draw it smaller
                ze, soft = z * math.sqrt(budget / need) * 0.95, True
        try:
            if soft and ze * dpr * min(self.dsizes[i]) < 16:
                raise MemoryError("no memory")
            pix = self.doc[i].get_pixmap(matrix=pymupdf.Matrix(ze * dpr, ze * dpr), alpha=False)
            img = self._qimage(pix)
            del pix
        except Exception:
            img = QImage(8, 8, QImage.Format.Format_RGB32)       # unreadable page: don't retry forever
            img.fill(QColor("white"))
        self.cache[key] = img
        (self._soft.add if soft else self._soft.discard)(key)
        self._note_render(t0)
        self._trim_cache()
        self._soft &= set(self.cache)
        self.last[i] = (z, img)

    def render_half(self):
        """Pages kept rendered on each side of the visible pages. The MemoryGovernor sets it from the
        memory budget of the whole app (it can be 0: then only the pages on screen are kept)."""
        return max(0, self._half)

    def _trim_cache(self):
        """Forget rendered pages that are further than render_half() from the visible pages (or that
        were made for another zoom)."""
        vis = self._visible_pages()
        if not vis:
            return
        h = self.render_half()
        lo, hi = min(vis) - h, max(vis) + h
        z, dpr = round(self.zoom, 4), self.devicePixelRatioF()
        for k in [k for k in self.cache if not (lo <= k[0] <= hi) or k[1] != z or k[2] != dpr]:
            del self.cache[k]
        for i in [i for i in self.last if not (lo <= i <= hi)]:
            del self.last[i]            # the old picture would otherwise stay in RAM

    def _nvis(self):
        return max(1, len(self._visible_pages()))

    def _page_bytes(self):
        """Bytes of one rendered page at the current zoom (average of the visible pages)."""
        vis = self._visible_pages() or [0]
        z, dpr = self.zoom, self.devicePixelRatioF()
        tot = sum(self.dsizes[i][0] * z * dpr * self.dsizes[i][1] * z * dpr * 4 for i in vis if i < len(self.sizes))
        return max(1.0, tot / len(vis))

    def _cache_bytes(self):
        """Memory held by this tab's page pictures (sharp pages, their old copies and the previews)."""
        seen, tot = set(), 0
        for img in list(self.cache.values()) + [v[1] for v in self.last.values()] + list(self.low.values()):
            k = img.cacheKey()
            if k not in seen:
                seen.add(k)
                tot += img.bytesPerLine() * img.height()
        return tot

    def _zoom_age(self, now):
        if round(self.zoom, 4) != round(self._zoom_seen, 4):
            self._zoom_seen, self._zoom_t = self.zoom, now
        return now - self._zoom_t

    def _apply_half(self, h, hidden=False, tight=False, drop_all=False):
        """Used by the MemoryGovernor: set how many pages are kept around the view."""
        grew = h > self._half
        self._half = max(0, int(h))
        self._low_max = 0 if hidden else (LOW_KEEP_TIGHT if tight else LOW_KEEP)
        if drop_all:
            self.cache.clear()
            self.last.clear()
        else:
            self._trim_cache()
        while len(self.low) > self._low_max:
            self.low.popitem(last=False)
        if grew and not hidden:
            self._schedule_render()

    def _render_low(self, i, z, dpr):
        t0 = time.perf_counter()
        s_ = max(0.12, min(z * 0.3, 0.6))
        try:
            pix = self.doc[i].get_pixmap(matrix=pymupdf.Matrix(s_, s_), alpha=False)
            img = self._qimage(pix)
        except Exception:
            img = QImage(8, 8, QImage.Format.Format_RGB32)
            img.fill(QColor("white"))
        self.low[i] = img
        self._note_render(t0)
        while len(self.low) > self._low_max:
            self.low.popitem(last=False)

    def _render_step(self):
        """Render ONE page (the one nearest the middle of the window), then yield to the event loop.
        While the user is scrolling only quick low-resolution previews are made; the sharp rendering
        follows when scrolling pauses. The window therefore never freezes on slow (scanned) pages."""
        if self.doc is None or not self.sizes:
            return
        scrolling = self._fast or (time.monotonic() - self._last_scroll) < self._quiet()
        dpr, z = self.devicePixelRatioF(), self.zoom
        vh, vs = self.viewport().height(), self.verticalScrollBar().value()
        vis = self._visible_pages()
        vis.sort(key=lambda i: abs(self.page_pos[i][1] - vs + self.dsizes[i][1] * z / 2 - vh / 2))
        cands = list(vis)
        vis_set = set(vis)
        if not scrolling and vis:                         # idle: also prepare the pages around, nearest first
            lo, hi = min(vis), max(vis)
            for d in range(1, self._prefetch_half() + 1):
                cands += [i for i in (hi + d, lo - d) if 0 <= i < len(self.sizes)]
        for i in cands:
            if self.dsizes[i][0] * z * dpr * self.dsizes[i][1] * z * dpr > FULL_RENDER_LIMIT:
                continue
            key = (i, round(z, 4), dpr)
            if key in self.cache and key not in self._soft:
                continue
            if (key in self._soft or i not in vis_set) and not self._fits(i, z, dpr):
                continue                       # no memory for a sharp page: keep the reduced one, don't prefetch
            if scrolling:
                if i not in self.last and i not in self.low:
                    self._render_low(i, z, dpr)
                    self.viewport().update()
                    self._schedule_render(30)
                    return
                continue
            self._render_exact(i, key, z, dpr)
            self.viewport().update()
            self._schedule_render(0)
            return

    # ---------------------------------------------------------- navigation
    def current_page(self):
        if not self.row_tops:
            return 0
        y = self.verticalScrollBar().value() + self.viewport().height() // 3
        r = max(0, min(len(self.row_tops) - 1, bisect_right(self.row_tops, y) - 1))
        return next(i for i in self.rows[r] if i >= 0)

    def goto_page(self, i, smooth=False):
        if not self.row_tops:
            return
        i = max(0, min(len(self.sizes) - 1, i))
        y = int(self.row_tops[self.page_row[i]] - MARGIN)
        if smooth:
            self._smooth_to(y)
        else:
            self._smooth_stop()
            self.verticalScrollBar().setValue(y)

    def goto_row_offset(self, d, smooth=False):
        if not self.row_tops:
            return
        r = max(0, min(len(self.rows) - 1, self.page_row[self.current_page()] + d))
        self.goto_page(next(i for i in self.rows[r] if i >= 0), smooth)

    def _scrolled(self):
        self._last_scroll = time.monotonic()
        self.settle.start(int(self._quiet() * 1000) + 20)
        self.viewport().update()
        self.changed.emit()

    # --------------------------------------------------------------- tools
    def set_tool(self, tool):
        self.tool = tool
        self._pan = None
        self._over_link = False
        self.rect_sel = None
        self._rect_drag = None
        self._cur_shape = None
        self.sel = None
        self.viewport().setCursor(CURSORS.get(tool, Qt.CursorShape.ArrowCursor))

    def _need_pdf(self):
        if self.doc is not None and self.doc.is_pdf:
            return True
        QMessageBox.information(self, "Annotations", "Annotations are supported for PDF files only.")
        return False

    def invalidate(self, i):
        for k in [k for k in self.cache if k[0] == i]:
            del self.cache[k]
        self._ft_cache.pop(i, None)
        self.words_cache.pop(i, None)
        self.low.pop(i, None)                 # the old image stays on screen until the new one is ready
        self.viewport().update()
        self._schedule_render()
        self.content_changed.emit(i)

    # ------------------------------------------------------- text selection
    def words(self, i):
        w = self.words_cache.get(i)
        if w is None:
            try:
                w = list(native_words(self.doc[i])) + self._tb_words(i)
            except Exception:
                w = []
            self.words_cache[i] = w
        return w

    def word_at(self, i, x, y):
        best = None
        for k, w in enumerate(self.words(i)):
            dx = max(w[0] - x, 0, x - w[2])
            dy = max(w[1] - y, 0, y - w[3])
            d = dx * dx + 4 * dy * dy
            if best is None or d < best[0]:
                best = (d, k)
        return None if best is None else best[1]

    def _sel_norm(self):
        if not self.sel:
            return None
        a, b = self.sel
        return (a, b) if a <= b else (b, a)

    def _sel_span(self, i):
        (pa, ia), (pb, ib) = self._sel_norm()
        ws = self.words(i)
        return (ia if i == pa else 0), (ib if i == pb else len(ws) - 1)

    def sel_rects(self, i):
        n = self._sel_norm()
        if not n or i < n[0][0] or i > n[1][0]:
            return []
        ws = self.words(i)
        lo, hi = self._sel_span(i)
        rects, cur, key = [], None, None
        for k in range(lo, hi + 1):
            w = ws[k]
            kk = (w[5], w[6])
            if kk == key:
                cur = [min(cur[0], w[0]), min(cur[1], w[1]), max(cur[2], w[2]), max(cur[3], w[3])]
            else:
                if cur:
                    rects.append(pymupdf.Rect(*cur))
                cur, key = [w[0], w[1], w[2], w[3]], kk
        if cur:
            rects.append(pymupdf.Rect(*cur))
        return rects

    def sel_text(self):
        n = self._sel_norm()
        if not n:
            return ""
        out = []
        for i in range(n[0][0], n[1][0] + 1):
            ws = self.words(i)
            lo, hi = self._sel_span(i)
            key = None
            for k in range(lo, hi + 1):
                w = ws[k]
                kk = (w[5], w[6])
                if key is not None:
                    out.append(" " if kk == key else "\n")
                out.append(w[4])
                key = kk
            if i != n[1][0]:
                out.append("\n")
        return "".join(out).strip()

    def copy_selection(self):
        t = self.sel_text()
        if t:
            QApplication.clipboard().setText(t)

    # ---------------------------------------------------------- annotations
    def markup_selection(self, kind):
        """Apply highlight / underline / strikeout to the current selection."""
        n = self._sel_norm()
        if not n or not self._need_pdf():
            return False
        pages = [i for i in range(n[0][0], n[1][0] + 1) if self.sel_rects(i)]
        if not pages:
            self.sel = None
            self.viewport().update()
            return False
        label = {"highlight": "Highlight", "underline": "Underline", "strike": "Strikeout"}[kind]
        done = []
        with self.op(label):
            for i in pages:
                page = self.doc[i]
                fn = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
                      "strike": page.add_strikeout_annot}[kind]
                a = fn(quads=self.sel_rects(i))
                if a is None:
                    continue
                a.set_colors(stroke=self.pdf_color(kind))
                a.update()
                done.append(i)
        self._touch(done)
        self.sel = None
        self.viewport().update()
        return bool(done)

    def _finish_stroke(self):
        pts, i = self._stroke, self._stroke_page
        self._stroke = self._stroke_page = None
        if len(pts) >= 2 and self._need_pdf():
            with self.op("Pen stroke"):
                page = self.doc[i]
                a = page.add_ink_annot([[(float(x), float(y)) for x, y in pts]])
                a.set_border(width=1.8)
                a.set_colors(stroke=self.pdf_color("pen"))
                a.update()
            self._touch([i])
        self.viewport().update()

    def pdf_color(self, kind):
        return pdf_cmyk(self.colors[kind])

    def add_note(self, i, x, y, text):
        with self.op("Note"):
            page = self.doc[i]
            a = page.add_text_annot(pymupdf.Point(x, y), text, icon="Note")
            a.set_colors(stroke=NOTE_COLOR)
            a.update()
        self._touch([i])

    def note_at(self, pos):
        """Add a note where the mouse was (right-click menu); the Note tool is not switched on."""
        if self.doc is None or not self.sizes or not self._need_pdf():
            return
        i, x, y = self._locate(pos.x(), pos.y())
        text, ok = QInputDialog.getMultiLineText(self, "Note", "Note text:")
        if ok and text.strip():
            self.add_note(i, x, y, text)

    def textbox_at(self, pos):
        """Start a text box where the mouse was (right-click menu)."""
        if self.doc is None or not self.sizes or not self._need_pdf():
            return
        i, x, y = self._locate(pos.x(), pos.y())
        self.begin_tb_edit(i, None, x, y)

    def annot_under(self, pos):
        """Smallest annotation under viewport point `pos` -> (page, annot) or (None, None)."""
        if self.doc is None or not self.doc.is_pdf or not self.sizes:
            return None, None
        i, x, y = self._locate(pos.x(), pos.y())
        page = self.doc[i]
        pt = pymupdf.Point(x, y)
        best = None
        for a in page.annots():
            if a.type[1] in ("Popup", "Widget", "Link"):
                continue
            r = a.rect
            if pt in pymupdf.Rect(r.x0 - 2, r.y0 - 2, r.x1 + 2, r.y1 + 2):
                area = r.width * r.height
                if best is None or area <= best[0]:
                    best = (area, a)
        return (page, best[1]) if best else (None, None)

    def delete_annot(self, page, annot):
        idx = page.number
        with self.op("Delete annotation"):
            page.delete_annot(annot)
        self._touch([idx])

    # --------------------------------------------------- rectangle selection
    def _vp_to_pt(self, i, pos):
        px, py = self.page_pos[i]
        z = self.zoom
        return self._d2n(i, (pos.x() - self._x_off() - px + self.horizontalScrollBar().value()) / z,
                         (pos.y() - py + self.verticalScrollBar().value()) / z)

    def _rect_vp(self, i, r):
        px, py = self.page_pos[i]
        z = self.zoom
        ox = self._x_off() - self.horizontalScrollBar().value()
        oy = -self.verticalScrollBar().value()
        r = self._n2d_rect(i, r)
        return QRectF(ox + px + r.x0 * z, oy + py + r.y0 * z, r.width * z, r.height * z)

    @staticmethod
    def _handle_points(qr):
        cx, cy = qr.center().x(), qr.center().y()
        return {"nw": QPointF(qr.left(), qr.top()), "n": QPointF(cx, qr.top()),
                "ne": QPointF(qr.right(), qr.top()), "e": QPointF(qr.right(), cy),
                "se": QPointF(qr.right(), qr.bottom()), "s": QPointF(cx, qr.bottom()),
                "sw": QPointF(qr.left(), qr.bottom()), "w": QPointF(qr.left(), cy)}

    @staticmethod
    def _rect_buttons(qr):
        w, h = 28, 24
        y = qr.top() - h - 6
        if y < 2:
            y = qr.bottom() + 6
        cancel = QRectF(qr.right() - w, y, w, h)
        ok = QRectF(qr.right() - 2 * w - 6, y, w, h)
        return ok, cancel

    def _rect_hit(self, pos):
        """What is under `pos` for the adjustable rectangle: 'ok' | 'cancel' | handle | 'inside' | None."""
        rs = self.rect_sel
        if not rs:
            return None
        qr = self._rect_vp(rs["page"], rs["rect"])
        pt = QPointF(pos)
        ok, cancel = self._rect_buttons(qr)
        if ok.contains(pt):
            return "ok"
        if cancel.contains(pt):
            return "cancel"
        for name, c in self._handle_points(qr).items():
            if abs(pt.x() - c.x()) <= 7 and abs(pt.y() - c.y()) <= 7:
                return name
        return "inside" if qr.contains(pt) else None

    def _has_text_at(self, i, x, y, tol=2.0):
        for w in self.words(i):
            if w[0] - tol <= x <= w[2] + tol and w[1] - tol <= y <= w[3] + tol:
                return True
        return False

    def _highlight_mode_at(self, i, x, y, mods=None):
        """'text' or 'rect' for a highlight drag starting at (x, y) of page i."""
        m = self.hl_mode
        if m in ("rect", "text"):
            return m
        if mods is not None and mods & Qt.KeyboardModifier.AltModifier:
            return "rect"                      # Alt forces the rectangle even over text
        return "text" if self._has_text_at(i, x, y) else "rect"

    def _press_highlight(self, pos, mods):
        i, x, y = self._locate(pos.x(), pos.y())
        if self.rect_sel is not None:
            hit = self._rect_hit(pos)
            if hit == "ok":
                self.apply_rect_highlight()
                return
            if hit == "cancel":
                self.rect_sel = None
                self.viewport().update()
                return
            if hit is not None:
                self._rect_drag = {"kind": "move" if hit == "inside" else "handle", "handle": hit,
                                   "page": self.rect_sel["page"], "p0": (x, y),
                                   "orig": pymupdf.Rect(self.rect_sel["rect"])}
                return
            self.rect_sel = None               # clicked elsewhere: start a new one
        if self._highlight_mode_at(i, x, y, mods) == "rect":
            self._rect_drag = {"kind": "new", "page": i, "p0": (x, y), "rect": pymupdf.Rect(x, y, x, y)}
            self.viewport().update()
        else:
            k = self.word_at(i, x, y)
            self.sel = None if k is None else ((i, k), (i, k))
            self._selecting = k is not None
            self.viewport().update()

    def _drag_rect(self, pos):
        d = self._rect_drag
        i = d["page"]
        px, py = self.page_pos[i]
        x = (self.horizontalScrollBar().value() + pos.x() - self._x_off() - px) / self.zoom   # as the page is shown
        y = (self.verticalScrollBar().value() + pos.y() - py) / self.zoom
        W, H = self.dsizes[i]
        x, y = min(max(x, 0.0), W), min(max(y, 0.0), H)
        kind = d["kind"]
        if kind in ("new", "newtext"):
            x0, y0 = self._n2d(i, *d["p0"])
            d["rect"] = self._d2n_rect(i, pymupdf.Rect(min(x0, x), min(y0, y), max(x0, x), max(y0, y)))
            return
        o = self._n2d_rect(i, d["orig"])
        if kind == "move":
            sx, sy = self._n2d(i, *d["p0"])
            dx, dy = x - sx, y - sy
            dx = min(max(dx, -o.x0), W - o.x1)
            dy = min(max(dy, -o.y0), H - o.y1)
            r = pymupdf.Rect(o.x0 + dx, o.y0 + dy, o.x1 + dx, o.y1 + dy)
        else:
            name = d["handle"]
            x0, y0, x1, y1 = o.x0, o.y0, o.x1, o.y1
            if "w" in name:
                x0 = x
            if "e" in name:
                x1 = x
            if "n" in name:
                y0 = y
            if "s" in name:
                y1 = y
            r = pymupdf.Rect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        self.rect_sel["rect"] = self._d2n_rect(i, r)

    def _finish_rect_drag(self):
        d, self._rect_drag = self._rect_drag, None
        if d is None:
            return
        if d["kind"] == "new":
            r = d["rect"]
            self.rect_sel = {"page": d["page"], "rect": r} if (r.width >= 6 and r.height >= 6) else None

    def apply_rect_highlight(self):
        """Turn the adjustable rectangle into a highlight annotation."""
        rs = self.rect_sel
        if not rs or not self._need_pdf():
            return False
        i, r = rs["page"], pymupdf.Rect(rs["rect"])
        with self.op("Highlight (area)"):
            page = self.doc[i]                  # keep the page alive while the annotation is edited
            # a translucent rectangle (a real Highlight annotation would bulge past the chosen area)
            a = page.add_rect_annot(r)
            a.set_colors(stroke=self.pdf_color("highlight"), fill=self.pdf_color("highlight"))
            a.set_border(width=0)
            a.set_opacity(0.4)
            a.update()
        self.rect_sel = None
        self._touch([i])
        self.viewport().update()
        return True

    def cancel_rect(self):
        self.rect_sel = None
        self._rect_drag = None
        self.viewport().update()

    # ------------------------------------------------------------- text boxes
    # ================================================================ text boxes
    # A text box is a standard PDF FreeText annotation: one colour, one size, no background, so
    # every PDF reader understands it. Latin text is real PDF text; other scripts (Bengali ...) are
    # drawn by Qt and stored as a CMYK picture. Corner drag = the whole box and its text grow or
    # shrink together (never stretched); the size slider does the same.
    TB_MIN_FS, TB_MAX_FS = 5.0, 144.0

    @staticmethod
    def _tb_meta(annot):
        """(font size, CMYK colour) of a text box (also of boxes made by older versions)."""
        subj = annot.info.get("subject", "") or ""
        fs, c = 12.0, TB_BLACK
        if subj.startswith("SuReader-tb:"):
            try:
                m = json.loads(subj[len("SuReader-tb:"):])
                if "fs" in m:
                    fs, c = float(m["fs"]), tuple(int(v) for v in m.get("c", c))
                elif m.get("runs"):
                    fs = TB_BASE_PT * int(m.get("size", 100)) / 100.0
                    c = tuple(int(v) for v in m["runs"][0].get("c", c))
            except Exception:
                pass
        return fs, c

    @staticmethod
    def _tb_rot(annot):
        """How the text of a box is turned on the page's own (unrotated) space: 0 / 90 / 180 / 270 clockwise."""
        subj = annot.info.get("subject", "") or ""
        if subj.startswith("SuReader-tb:"):
            try:
                r = int(json.loads(subj[len("SuReader-tb:"):]).get("rot", 0)) % 360
                return r if r in (0, 90, 180, 270) else 0
            except Exception:
                pass
        return 0

    @staticmethod
    def _wrap_latin(text, short, fs, width):
        lines = []
        for para in text.split("\n"):
            cur = ""
            for word in para.split(" "):
                cand = word if not cur else cur + " " + word
                if pymupdf.get_text_length(cand, fontname=short, fontsize=fs) <= width or not cur:
                    cur = cand
                else:
                    lines.append(cur)
                    cur = word
                while pymupdf.get_text_length(cur, fontname=short, fontsize=fs) > width and len(cur) > 1:
                    k = len(cur) - 1                    # one very long word: break it
                    while k > 1 and pymupdf.get_text_length(cur[:k], fontname=short, fontsize=fs) > width:
                        k -= 1
                    lines.append(cur[:k])
                    cur = cur[k:]
            lines.append(cur)
        return lines

    def _new_objects(self):
        """PyMuPDF 1.24's journalling check raises while an operation is open although creating
        objects inside the operation is exactly what we want (one undo step) -> skip that check."""
        orig = getattr(pymupdf, "JM_have_operation", None)
        if orig is not None:
            pymupdf.JM_have_operation = lambda pdf: 1
        return orig

    def _set_text_appearance(self, annot, lines, basefont, fs, leading, col, w_pt, h_pt, rho=0):
        """Appearance stream with REAL text (Helvetica) in exact CMYK inks."""
        doc = self.doc
        orig = self._new_objects()
        try:
            xfont = doc.get_new_xref()
            doc.update_object(xfont, "<</Type/Font/Subtype/Type1/BaseFont/%s/Encoding/WinAnsiEncoding>>" % basefont)
            head = "BT\n%g %g %g %g k\n/F1 %g Tf\n%g TL\n3 %g Td\n" % (
                tuple(v / 100.0 for v in col) + (fs, leading, h_pt - 3 - fs * 0.99))
            body = b"".join(b"(" + ln.encode("latin-1", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(")
                            .replace(b")", b"\\)") + b") Tj T*\n" for ln in lines)
            xf = doc.get_new_xref()
            doc.update_object(xf, "<</Type/XObject/Subtype/Form/BBox[0 0 %g %g]/Matrix[%s]"
                                  "/Resources<</Font<</F1 %d 0 R>>>>>>" % (w_pt, h_pt, TB_MATRIX[rho], xfont))
            doc.update_stream(xf, head.encode() + body + b"ET\n")
            doc.xref_set_key(annot.xref, "AP", "<</N %d 0 R>>" % xf)
        finally:
            if orig is not None:
                pymupdf.JM_have_operation = orig

    def _set_layered_appearance(self, annot, alpha, col, wpx, hpx, w_pt, h_pt, rho=0):
        """Appearance stream for non-Latin text: a solid CMYK colour shown through a soft mask
        (the text as drawn by Qt): exact inks, smooth edges, transparent between the letters."""
        doc = self.doc
        orig = self._new_objects()
        try:
            xs = doc.get_new_xref()
            doc.update_object(xs, "<</Type/XObject/Subtype/Image/Width %d/Height %d/ColorSpace/DeviceGray"
                                  "/BitsPerComponent 8>>" % (wpx, hpx))
            doc.update_stream(xs, alpha, compress=True)
            xi = doc.get_new_xref()
            doc.update_object(xi, "<</Type/XObject/Subtype/Image/Width 1/Height 1/ColorSpace/DeviceCMYK"
                                  "/BitsPerComponent 8/SMask %d 0 R>>" % xs)
            doc.update_stream(xi, bytes(int(round(v * 255 / 100.0)) for v in col))
            xf = doc.get_new_xref()
            doc.update_object(xf, "<</Type/XObject/Subtype/Form/BBox[0 0 %g %g]/Matrix[%s]"
                                  "/Resources<</XObject<</Im0 %d 0 R>>>>>>" % (w_pt, h_pt, TB_MATRIX[rho], xi))
            doc.update_stream(xf, ("q %g 0 0 %g 0 0 cm /Im0 Do Q\n" % (w_pt, h_pt)).encode())
            doc.xref_set_key(annot.xref, "AP", "<</N %d 0 R>>" % xf)
        finally:
            if orig is not None:
                pymupdf.JM_have_operation = orig

    @staticmethod
    def _tb_font():
        f = QFont("Helvetica")
        if hasattr(f, "setFamilies"):                      # letters Helvetica lacks (Bengali ...) use the system font
            f.setFamilies(["Helvetica", QApplication.font().family()])
        return f

    def _render_text_layer(self, text, fs):
        """Non-Latin text as an 8-bit mask (4x supersampled), no wrapping, lines 1.2 x the size
        -> (alpha bytes, wpx, hpx, w_pt, h_pt)."""
        S = 4
        font = self._tb_font()
        font.setPixelSize(max(4, int(round(fs * S))))
        doc = QTextDocument()
        doc.setDefaultFont(font)
        doc.setDocumentMargin(3 * S)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(0, 0, 0))
        cur = QTextCursor(doc)
        cur.insertText(text, fmt)
        bf = QTextBlockFormat()
        bf.setLineHeight(fs * 1.2 * S, _FHV)
        cur.select(QTextCursor.SelectionType.Document)
        cur.mergeBlockFormat(bf)
        doc.setTextWidth(-1)
        wpx = int(math.ceil(doc.idealWidth())) + S
        hpx = int(math.ceil(doc.size().height()))
        img = QImage(wpx, hpx, QImage.Format.Format_ARGB32)
        img.fill(0)
        pnt = QPainter(img)
        pnt.setRenderHint(QPainter.RenderHint.Antialiasing)
        pnt.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        doc.drawContents(pnt, QRectF(0, 0, wpx, hpx))
        pnt.end()
        ptr = img.constBits()
        ptr.setsize(img.bytesPerLine() * img.height())
        raw = bytes(ptr)
        if img.bytesPerLine() != img.width() * 4:
            bpl = img.bytesPerLine()
            raw = b"".join(raw[r * bpl:r * bpl + img.width() * 4] for r in range(img.height()))
        return raw[3::4], wpx, hpx, wpx / float(S), hpx / float(S)

    def _make_textbox(self, page, x, y, text, fs, c, vis=0, center=False):
        """Create the annotation (call inside an op) and return it. The box is exactly as big as
        its text: a long line without Enter = a long box, every Enter = one more line.
        x, y = top-left (or the centre) of the box AS SHOWN on the page; vis = how the box looks turned on
        the screen (0 = upright). A turned page turns its boxes too, so the box is saved with the opposite turn."""
        pno = page.number
        W, H = self.dsizes[pno]
        rho = (vis - self.rots[pno]) % 360
        fs = max(self.TB_MIN_FS, min(self.TB_MAX_FS, float(fs)))
        c = tuple(int(v) for v in c)
        meta = "SuReader-tb:" + json.dumps({"v": 3, "fs": round(fs, 2), "c": list(c), "rot": rho}, separators=(",", ":"))
        rgb = cmyk_rgb(c)
        try:
            text.encode("latin-1")
            latin = True
        except UnicodeEncodeError:
            latin = False
        leading = fs * 1.2
        if latin:
            lines = text.split("\n")
            width = max(pymupdf.get_text_length(ln or " ", fontname="helv", fontsize=fs) for ln in lines) + 7.0
            h = len(lines) * leading + 6
        else:
            alpha, wpx, hpx, width, h = self._render_text_layer(text, fs)
        width = max(8.0, width)
        dw, dh = (width, h) if vis % 180 == 0 else (h, width)      # size as shown
        if center:
            x, y = x - dw / 2, y - dh / 2
        if dw <= W:                                        # keep the box on the page
            x = max(0.0, min(x, W - dw))
        if dh <= H:
            y = max(0.0, min(y, H - dh))
        rect = self._d2n_rect(pno, pymupdf.Rect(x, y, x + dw, y + dh))
        a = page.add_freetext_annot(rect, text if latin else " ", fontsize=fs, fontname="helv",
                                    text_color=rgb, fill_color=None, align=0)
        if latin:
            self._set_text_appearance(a, lines, "Helvetica", fs, leading, c, width, h, rho)
        else:
            self._set_layered_appearance(a, alpha, c, wpx, hpx, width, h, rho)
        a.set_info(content=text, subject=meta)
        return a

    def add_textbox_at(self, i, x, y, text, fs, c, vis=0, center=False):
        if not self._need_pdf():
            return None
        with self.op("Text box"):
            xref = self._make_textbox(self.doc[i], x, y, text, fs, c, vis, center).xref
        self._touch([i])
        return xref

    MARKUPS = ("Highlight", "Underline", "StrikeOut", "Squiggly")

    def _tb_marks_in(self, page, r):
        """Highlights / underlines / strikeouts lying on a text box -> [(type, quads, colours, opacity, xref)]."""
        out = []
        for a in page.annots():
            t = a.type[1]
            if t not in self.MARKUPS:
                continue
            c = pymupdf.Rect(a.rect)
            cx, cy = (c.x0 + c.x1) / 2, (c.y0 + c.y1) / 2
            if r.x0 - 1 <= cx <= r.x1 + 1 and r.y0 - 1 <= cy <= r.y1 + 1:
                v = list(a.vertices or [])
                quads = [pymupdf.Quad(v[k], v[k + 1], v[k + 2], v[k + 3]) for k in range(0, len(v) - 3, 4)]
                if quads:
                    out.append((t, quads, a.colors, a.opacity, a.xref))
        a = None
        return out

    def _tb_marks_follow(self, page, marks, old, new):
        """Put those markups on the new place / size of the box (same position inside it)."""
        sx = new.width / max(1e-6, old.width)
        sy = new.height / max(1e-6, old.height)

        def mp(p):
            return pymupdf.Point(new.x0 + (p.x - old.x0) * sx, new.y0 + (p.y - old.y0) * sy)
        add = {"Highlight": page.add_highlight_annot, "Underline": page.add_underline_annot,
               "StrikeOut": page.add_strikeout_annot, "Squiggly": page.add_squiggly_annot}
        for t, quads, colors, opacity, xr in marks:
            page.delete_annot(page.load_annot(xr))
            q = [pymupdf.Quad(mp(x.ul), mp(x.ur), mp(x.ll), mp(x.lr)) for x in quads]
            a = add[t](quads=q)
            if a is None:
                continue
            a.set_colors(stroke=colors.get("stroke"))
            if opacity is not None and opacity < 1:
                a.set_opacity(opacity)
            a.update()

    def rebuild_textbox(self, i, xref, name, text=None, fs=None, c=None, x=None, y=None, vis=None, center=False):
        """Delete the box and make it again with changed properties (one undo step) -> new xref.
        Highlights / underlines on its text move (and scale) with it, as long as its text is the same."""
        page = self.doc[i]
        old = page.load_annot(xref)
        r = pymupdf.Rect(old.rect)
        fs0, c0 = self._tb_meta(old)
        vis0 = (self._tb_rot(old) + self.rots[i]) % 360
        text0 = old.info.get("content", "") or ""
        old = None
        same = (text is None or text.rstrip() == text0.rstrip()) and (vis is None or vis == vis0)
        marks = self._tb_marks_in(page, r) if same else []
        if x is None:                                      # stay where it is (as shown)
            d = self._n2d_rect(i, r)
            x, y, center = (d.x0 + d.x1) / 2, (d.y0 + d.y1) / 2, True
        with self.op(name):
            page.delete_annot(page.load_annot(xref))
            a = self._make_textbox(page, x, y, text0 if text is None else text, fs0 if fs is None else fs,
                                   c0 if c is None else c, vis0 if vis is None else vis, center)
            new = a.xref
            nr = pymupdf.Rect(a.rect)
            a = None
            if marks:
                self._tb_marks_follow(page, marks, r, nr)
        self._touch([i])
        return new

    def move_textbox(self, i, xref, dx, dy):
        page = self.doc[i]
        W, H = self.sizes[i]
        with self.op("Move text box"):
            a = page.load_annot(xref)
            r = pymupdf.Rect(a.rect)
            r.x0 += dx
            r.x1 += dx
            r.y0 += dy
            r.y1 += dy
            a.set_rect(r)
            del a
        self._touch([i])

    # ---------------------------------------------------------- selection / geometry
    def _freetext_rects(self, i):
        r = self._ft_cache.get(i)
        if r is None:
            r = []
            try:
                page = self.doc[i]
                for a in page.annots():
                    if a.type[1] == "FreeText":
                        r.append((a.xref, pymupdf.Rect(a.rect)))
                a = page = None
            except Exception:
                pass
            self._ft_cache[i] = r
        return r

    def _freetext_at(self, pos):
        """(page, xref) of the text box under the viewport point, or None."""
        if self.doc is None or not self.doc.is_pdf or not self.sizes:
            return None
        i, x, y = self._locate(pos.x(), pos.y())
        W, H = self.sizes[i]
        if not (0 <= x <= W and 0 <= y <= H):
            return None
        pt = pymupdf.Point(x, y)
        best = None
        for xref, r in self._freetext_rects(i):
            if pt in pymupdf.Rect(r.x0 - 3, r.y0 - 3, r.x1 + 3, r.y1 + 3):
                area = r.width * r.height
                if best is None or area <= best[0]:
                    best = (area, xref)
        return (i, best[1]) if best else None

    def _page_to_view(self, i, x, y):
        x, y = self._n2d(i, x, y)
        px, py = self.page_pos[i]
        return (self._x_off() + px - self.horizontalScrollBar().value() + x * self.zoom,
                py - self.verticalScrollBar().value() + y * self.zoom)

    def _view_to_page(self, i, pos):
        px, py = self.page_pos[i]
        return self._d2n(i, (self.horizontalScrollBar().value() + pos.x() - self._x_off() - px) / self.zoom,
                         (self.verticalScrollBar().value() + pos.y() - py) / self.zoom)

    def _rect_view(self, i, r):
        d = self._n2d_rect(i, r)
        px, py = self.page_pos[i]
        x0 = self._x_off() + px - self.horizontalScrollBar().value() + d.x0 * self.zoom
        y0 = py - self.verticalScrollBar().value() + d.y0 * self.zoom
        return QRectF(x0, y0, d.width * self.zoom, d.height * self.zoom)

    def _dq(self, i, r, x, y):
        """Rectangle of the page's own space -> QRectF on the screen (page top-left at x, y)."""
        d, z = self._n2d_rect(i, r), self.zoom
        return QRectF(x + d.x0 * z, y + d.y0 * z, d.width * z, d.height * z)

    def _dview(self, i, X, Y):
        """Point of the page as it is shown (points) -> viewport."""
        px, py = self.page_pos[i]
        return (self._x_off() + px - self.horizontalScrollBar().value() + X * self.zoom,
                py - self.verticalScrollBar().value() + Y * self.zoom)

    def _vdisp(self, i, pos):
        """Viewport point -> point of the page as it is shown (points)."""
        px, py = self.page_pos[i]
        return ((self.horizontalScrollBar().value() + pos.x() - self._x_off() - px) / self.zoom,
                (self.verticalScrollBar().value() + pos.y() - py) / self.zoom)

    def _dp(self, i, pt, x, y):
        X, Y = self._n2d(i, pt[0], pt[1])
        return QPointF(x + X * self.zoom, y + Y * self.zoom)

    # ------------------------------------------------ text of text boxes = selectable page text
    def _tb_layout_words(self, text, fs, rect, block, rho=0):
        """Word rectangles of one text box (page points), like the words of the page text.
        rho = how the box is turned (0 / 90 / 180 / 270 clockwise); rect = the box on the page."""
        try:
            text.encode("latin-1")
            latin = True
        except UnicodeEncodeError:
            latin = False
        S = 4.0
        if latin:
            def width(s):
                return pymupdf.get_text_length(s, fontname="helv", fontsize=fs)
        else:
            f = self._tb_font()
            f.setPixelSize(max(1, int(round(fs * S))))
            fm = QFontMetricsF(f)
            adv = getattr(fm, "horizontalAdvance", None) or fm.width

            def width(s):
                return adv(s) / S
        lead = fs * 1.2

        def place(u, v):                                   # point of the upright text -> point on the page
            if rho == 90:
                return rect.x1 - v, rect.y0 + u
            if rho == 180:
                return rect.x1 - u, rect.y1 - v
            if rho == 270:
                return rect.x0 + v, rect.y1 - u
            return rect.x0 + u, rect.y0 + v
        out = []
        for ln, line in enumerate(text.split("\n")):
            v0 = 3 + ln * lead
            for wn, m in enumerate(re.finditer(r"\S+", line)):
                u0 = 3 + width(line[:m.start()])
                u1 = 3 + width(line[:m.end()])
                (ax, ay), (bx, by) = place(u0, v0), place(u1, v0 + lead)
                out.append((min(ax, bx), min(ay, by), max(ax, bx), max(ay, by), m.group(), block, ln, wn))
        return out

    def _tb_words(self, i):
        """Words of the text boxes of page `i`: their text can be selected, copied and marked."""
        out = []
        if self.doc is None or not self.doc.is_pdf:
            return out
        try:
            page = self.doc[i]
            page_words = native_words(page)
            n = 0
            for a in page.annots():
                if a.type[1] != "FreeText":
                    continue
                text = a.info.get("content", "") or ""
                if text.strip():
                    r = pymupdf.Rect(a.rect)
                    mine = self._tb_layout_words(text, fs=self._tb_meta(a)[0], rect=r, block=10000 + n, rho=self._tb_rot(a))
                    inside = sum(1 for w in page_words
                                 if r.x0 - 1 <= (w[0] + w[2]) / 2 <= r.x1 + 1 and r.y0 - 1 <= (w[1] + w[3]) / 2 <= r.y1 + 1)
                    if inside < max(1, len(mine) // 2):        # (some PyMuPDF versions list the box text already)
                        out.extend(mine)
                n += 1
            a = page = None
        except Exception:
            pass
        return out

    # ---------------------------------------------------------- geometry of the box being edited
    TB_GAP = 3                                   # px between the typing box and its frame

    def _tb_inner_rect(self):
        st = self._tb_edit
        x, y = self._dview(st["page"], st["x"], st["y"])
        return QRectF(x, y, st["w"] * self.zoom, st["h"] * self.zoom)

    def _tb_frame_rect(self):
        g = self.TB_GAP
        return self._tb_inner_rect().adjusted(-g, -g, g, g)

    @staticmethod
    def _tb_grip_rect(fr):
        return QRectF(fr.center().x() - 15, fr.top() - 16, 30, 10)

    def _tb_hit(self, pos):
        """What is under a viewport point while a box is edited: 'grip' (the hanger), a corner
        ('nw' 'ne' 'sw' 'se'), 'gap' (between typing box and frame: does nothing) or None."""
        if self._tb_edit is None:
            return None
        fr = self._tb_frame_rect()
        pt = QPointF(pos.x(), pos.y())
        if self._tb_grip_rect(fr).adjusted(-3, -3, 3, 3).contains(pt):
            return "grip"
        for name, c in (("nw", fr.topLeft()), ("ne", fr.topRight()),
                        ("sw", fr.bottomLeft()), ("se", fr.bottomRight())):
            if abs(pt.x() - c.x()) <= 8 and abs(pt.y() - c.y()) <= 8:
                return name
        if fr.adjusted(-2, -2, 2, 2).contains(pt):
            return "gap"
        return None

    # ---------------------------------------------------------- mouse: only while a box is edited
    def _tb_press(self, pos):
        """Left press while a box is being edited. True = the press belonged to its frame."""
        hit = self._tb_hit(pos)
        if hit is None:
            return False
        if self._tb_editor is not None:
            self._tb_editor.hold = True                  # keep typing after this click
        st = self._tb_edit
        if hit == "grip":
            self._tb_drag = {"mode": "move", "start": pos, "x0": st["x"], "y0": st["y"]}
        elif hit != "gap":
            self._tb_drag = {"mode": "scale", "corner": hit, "x0": st["x"], "y0": st["y"],
                             "w0": st["w"], "h0": st["h"], "fs0": st["fs"]}
        return True

    def _tb_drag_move(self, pos):
        d, st = self._tb_drag, self._tb_edit
        if d is None or st is None:
            return
        i = st["page"]
        W, H = self.dsizes[i]
        z = self.zoom
        if d["mode"] == "move":
            x = d["x0"] + (pos.x() - d["start"].x()) / z
            y = d["y0"] + (pos.y() - d["start"].y()) / z
            st["x"] = max(0.0, min(x, max(0.0, W - st["w"])))
            st["y"] = max(0.0, min(y, max(0.0, H - st["h"])))
        else:                                              # same shape: the box and its letters grow together
            corner = d["corner"]
            x0, y0, w0, h0 = d["x0"], d["y0"], d["w0"], d["h0"]
            ax = x0 + w0 if "w" in corner else x0          # the opposite corner stays where it is
            ay = y0 + h0 if "n" in corner else y0
            cx = x0 if "w" in corner else x0 + w0
            cy = y0 if "n" in corner else y0 + h0
            mx, my = self._vdisp(i, pos)
            vx, vy = cx - ax, cy - ay
            s = ((mx - ax) * vx + (my - ay) * vy) / max(1e-6, vx * vx + vy * vy)
            lo, hi = self.TB_MIN_FS / d["fs0"], self.TB_MAX_FS / d["fs0"]
            st["fs"] = d["fs0"] * max(lo, min(hi, s))
            self._place_tb_ui()                            # the new size of the text -> st["w"], st["h"]
            st["x"] = ax - st["w"] if "w" in corner else ax
            st["y"] = ay - st["h"] if "n" in corner else ay
        self._place_tb_ui()
        self.viewport().update()

    def _tb_drag_end(self):
        self._tb_drag = None
        if self._tb_editor is not None:
            self._tb_editor.setFocus()
        self.viewport().update()

    def _tb_hover(self, pos):
        """Cursors on the frame of the box being edited. Anywhere else (and for boxes that are not
        being edited) the cursor is never changed by a text box."""
        shape = None
        hit = self._tb_hit(pos) if self._tb_edit is not None else None
        if hit == "grip":
            shape = Qt.CursorShape.SizeAllCursor
        elif hit in ("nw", "se"):
            shape = Qt.CursorShape.SizeFDiagCursor
        elif hit in ("ne", "sw"):
            shape = Qt.CursorShape.SizeBDiagCursor
        elif hit == "gap":
            shape = Qt.CursorShape.ArrowCursor
        if shape is not None:
            self._tb_cur = True
            self._set_cursor(shape)
            return True
        if self._tb_cur:
            self._tb_cur = False
            self._over_link = False
            self._cur_shape = None
            self.viewport().setCursor(CURSORS.get(self.tool, CURSORS["hand"]))
        return False

    def _paint_tb(self, p, i, x, y):
        """The frame, corner handles and hanger of the box being edited."""
        st = self._tb_edit
        if st is None or st["page"] != i:
            return
        z = self.zoom
        if self._tb_clean is not None:
            cz, pm, r = self._tb_clean
            if abs(cz - z) > 1e-6:
                self._tb_clean = None
                self._tb_make_clean(i, r)
            if self._tb_clean is not None:
                p.drawPixmap(QPointF(x + r.x0 * z, y + r.y0 * z), self._tb_clean[1])
        fr = self._tb_frame_rect()
        g = self._tb_grip_rect(fr)
        cx = g.center().x()
        blue = QColor(42, 86, 198)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(blue, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(fr, 4, 4)
        p.drawLine(QPointF(cx, g.bottom()), QPointF(cx, fr.top() + self.TB_GAP))     # the hanger holds both boxes
        p.setBrush(blue)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(g, 4, 4)
        p.setPen(QPen(QColor(255, 255, 255), 1.2))
        for k in (-6, 0, 6):
            p.drawLine(QPointF(cx + k, g.top() + 2.5), QPointF(cx + k, g.bottom() - 2.5))
        p.setPen(QPen(blue, 1.5))
        p.setBrush(QColor(255, 255, 255))
        for c in (fr.topLeft(), fr.topRight(), fr.bottomLeft(), fr.bottomRight()):
            p.drawRect(QRectF(c.x() - 4.5, c.y() - 4.5, 9, 9))
        p.restore()

    # ---------------------------------------------------------- the bar above the box + typing on the page
    def _ensure_pill(self):
        if self._tb_pill is None:
            pill = TbPill(self.viewport())
            pill.color_clicked.connect(self._pill_color)
            pill.delete_clicked.connect(self._pill_delete)
            pill.rotate_clicked.connect(self._pill_rotate)
            pill.grabbed.connect(self._pill_grabbed)
            self._tb_pill = pill
        return self._tb_pill

    def _pill_grabbed(self):
        if self._tb_editor is not None:
            self._tb_editor.hold = True                    # (the click took the focus away from the typing box)

    def _tb_fix_lines(self):
        """Every line of the editor is 1.2 x the text size high (as in the saved box)."""
        ed, st = self._tb_editor, self._tb_edit
        if ed is None or st is None:
            return
        h = st["fs"] * 1.2 * self.zoom
        doc = ed.document()
        todo = []
        b = doc.begin()
        while b.isValid():
            bf = b.blockFormat()
            if abs(bf.lineHeight() - h) > 0.01 or int(bf.lineHeightType()) != int(_FHV):
                todo.append(b.position())
            b = b.next()
        if not todo:
            return
        self._tb_busy = True
        try:
            cur = QTextCursor(doc)
            cur.joinPreviousEditBlock()
            fmt = QTextBlockFormat()
            fmt.setLineHeight(h, _FHV)
            for pos in todo:
                cur.setPosition(pos)
                cur.mergeBlockFormat(fmt)
            cur.endEditBlock()
        finally:
            self._tb_busy = False

    def _tb_content_px(self):
        """Size of the typing box in pixels: exactly the size of its text."""
        ed, st = self._tb_editor, self._tb_edit
        d = ed.document()
        z = self.zoom
        d.setTextWidth(-1)
        w = int(math.ceil(d.idealWidth())) + 2
        h = int(math.ceil(d.size().height()))
        return max(w, int(round((8 + st["fs"] * 0.5) * z))), max(h, 4)

    def _tb_text_changed(self):
        if self._tb_busy:
            return
        self._tb_fix_lines()
        self._place_tb_ui()
        self.viewport().update()

    def _place_tb_ui(self):
        if self.doc is None:
            return
        ed, st = self._tb_editor, self._tb_edit
        pill = self._tb_pill
        if ed is None or not st:
            if pill is not None and pill.isVisible():
                pill.hide()
            return
        z = self.zoom
        key = (max(4, int(round(st["fs"] * z))), round(z, 4), round(st["fs"], 3))
        if st.get("_key") != key:                       # size of the letters follows the zoom / the box size
            st["_key"] = key
            f = ed.font()
            f.setPixelSize(key[0])
            ed.setFont(f)
            ed.document().setDocumentMargin(3 * z)
            self._tb_fix_lines()
        wpx, hpx = self._tb_content_px()
        st["w"], st["h"] = wpx / z, hpx / z
        x, y = self._dview(st["page"], st["x"], st["y"])
        geo = (int(round(x)), int(round(y)), wpx, hpx)
        g = ed.geometry()
        if (g.x(), g.y(), g.width(), g.height()) != geo:
            ed.setGeometry(*geo)
            ed.horizontalScrollBar().setValue(0)
            ed.verticalScrollBar().setValue(0)
            self.viewport().update()
        pill = self._ensure_pill()
        pill.set_values(st["c"])
        pill.set_dark(self.dark)
        sz = pill.sizeHint()
        fr = self._tb_frame_rect()
        py = self._tb_grip_rect(fr).top() - sz.height() - 4
        if py < 2:
            py = fr.bottom() + 8
        px = max(2, min(fr.left(), self.viewport().width() - sz.width() - 2))
        g = pill.geometry()
        if (g.x(), g.y(), g.width(), g.height()) != (int(px), int(py), sz.width(), sz.height()):
            pill.setGeometry(int(px), int(py), sz.width(), sz.height())
        if not pill.isVisible():
            pill.show()
        pill.raise_()

    def _tb_make_clean(self, i, rect):
        """The page without annotations under the box (so the old text does not show through the editor)."""
        try:
            pix = self.doc[i].get_pixmap(matrix=pymupdf.Matrix(self.zoom, self.zoom), clip=rect, alpha=False,
                                         annots=False)
            self._tb_clean = (self.zoom, QPixmap.fromImage(self._qimage(pix).copy()), pymupdf.Rect(rect))
        except Exception:
            self._tb_clean = None

    def _tb_set_color(self, c):
        rgb = cmyk_rgb(c)
        self._tb_editor.setStyleSheet(
            "QTextEdit { background: transparent; border: none; padding: 0px; color: rgb(%d,%d,%d); }"
            % tuple(int(v * 255) for v in rgb))

    def begin_tb_edit(self, i, xref=None, x=0.0, y=0.0):
        """Type in a text box on the page: a new one (xref None; x, y = where, in the page's own space) or an
        existing one (double click). The typing box is always upright on the screen; a box that is turned
        is turned again when the typing ends."""
        if self.doc is None or not self._need_pdf():
            return
        self._tb_end_edit(True)
        fs, c, text, vis = self.tb_defaults["fs"], tuple(self.tb_defaults["c"]), "", 0
        centre = None
        if xref is not None:
            page = self.doc[i]
            a = page.load_annot(xref)
            if a is None:
                return
            r = pymupdf.Rect(a.rect)
            fs, c = self._tb_meta(a)
            text = a.info.get("content", "") or ""
            vis = (self._tb_rot(a) + self.rots[i]) % 360
            a = page = None
            d = self._n2d_rect(i, r)                       # where the box is on the screen
            x, y = d.x0, d.y0
            if vis:
                centre = ((d.x0 + d.x1) / 2, (d.y0 + d.y1) / 2)
            self._tb_make_clean(i, d)
        else:
            x, y = self._n2d(i, x, y)
        self._tb_edit = {"page": i, "xref": xref, "x": x, "y": y, "w": 24.0, "h": fs * 1.2 + 6, "fs": fs, "c": c,
                         "vis": vis, "orig": None}
        ed = TbEditor(self.viewport())
        ed.setFont(self._tb_font())
        ed.setPlainText(text)
        self._tb_editor = ed
        self._tb_set_color(c)
        ed.finished.connect(lambda: self._tb_end_edit(True))
        self._place_tb_ui()
        if centre is not None:                             # an upright typing box where the turned box was
            st = self._tb_edit
            st["x"], st["y"] = centre[0] - st["w"] / 2, centre[1] - st["h"] / 2
            self._place_tb_ui()
        self._tb_edit["orig"] = (text.rstrip(), fs, tuple(c), self._tb_edit["x"], self._tb_edit["y"], vis)
        ed.textChanged.connect(self._tb_text_changed)
        ed.show()
        ed.setFocus()
        ed.moveCursor(QTextCursor.MoveOperation.End)
        self.viewport().update()

    def _tb_end_edit(self, commit=True):
        ed, st = self._tb_editor, self._tb_edit
        if ed is None or st is None:
            return
        text = ed.toPlainText().rstrip()
        self._tb_editor = self._tb_edit = None
        self._tb_clean = None
        self._tb_drag = None
        ed._closing = True
        ed.hide()
        ed.deleteLater()
        i, xref, vis = st["page"], st["xref"], st.get("vis", 0)
        # a turned box keeps its centre; an upright one its top-left corner
        ax, ay = (st["x"] + st["w"] / 2, st["y"] + st["h"] / 2) if vis else (st["x"], st["y"])
        if commit:
            if text.strip():
                if xref is None:
                    self.add_textbox_at(i, ax, ay, text, st["fs"], st["c"], vis, bool(vis))
                    if self.on_tb_defaults is not None:
                        self.on_tb_defaults(st["c"], st["fs"])
                elif (text, st["fs"], tuple(st["c"]), st["x"], st["y"], vis) != st["orig"]:
                    only_turn = (text, st["fs"], tuple(st["c"]), st["x"], st["y"]) == st["orig"][:5]
                    self.rebuild_textbox(i, xref, "Turn text box" if only_turn else "Edit text box", text=text,
                                         fs=st["fs"], c=st["c"], x=ax, y=ay, vis=vis, center=bool(vis))
                    if self.on_tb_defaults is not None:
                        self.on_tb_defaults(st["c"], st["fs"])
            elif xref is not None:                         # all text deleted: the box goes (as in Firefox)
                self.delete_annot_xref(i, xref)
        self._place_tb_ui()
        self.viewport().update()
        self.setFocus()

    def _pill_rotate(self, delta):
        """The turn buttons of the bar: turn the box 90 degrees and finish typing (the box shows how it is turned)."""
        st = self._tb_edit
        if st is None:
            return
        st["vis"] = (st.get("vis", 0) + delta) % 360
        self._tb_end_edit(True)

    def _pill_color(self):
        st, ed = self._tb_edit, self._tb_editor
        if st is None or ed is None:
            return
        ed.busy = True                                     # the colour window must not end the typing
        try:
            dlg = CmykPicker(self, st["c"], title="Text colour")
            ok = run_exec(dlg) == QDialog.DialogCode.Accepted and dlg.value is not None
        finally:
            ed.busy = False
        if ok and self._tb_edit is st:
            c = tuple(dlg.value)
            st["c"] = c
            self._tb_set_color(c)
            if self.on_tb_defaults is not None:
                self.on_tb_defaults(c, st["fs"])
            self._place_tb_ui()
        if self._tb_editor is ed:
            ed.setFocus()
        self.viewport().update()

    def _pill_delete(self):
        st = self._tb_edit
        if st is None:
            return
        self._tb_end_edit(False)
        if st["xref"] is not None:
            self.delete_annot_xref(st["page"], st["xref"])
        self._place_tb_ui()
        self.viewport().update()

    def edit_textbox(self, page, annot):
        self.begin_tb_edit(page.number, annot.xref)

    def edit_textbox_xref(self, i, xref):
        self.begin_tb_edit(i, xref)


    # ------------------------------------- remove (part of) a markup annotation
    @staticmethod
    def _annot_quad_rects(a):
        v = a.vertices or []
        return [pymupdf.Quad(v[k], v[k + 1], v[k + 2], v[k + 3]).rect for k in range(0, len(v) - 3, 4)]

    @staticmethod
    def _subtract(rect, cuts):
        """`rect` minus the horizontal spans of the `cuts` that lie on the same text line."""
        parts = [pymupdf.Rect(rect)]
        for c in cuts:
            if min(rect.y1, c.y1) - max(rect.y0, c.y0) < 0.5 * min(rect.height, c.height):
                continue
            new = []
            for r in parts:
                if c.x1 <= r.x0 or c.x0 >= r.x1:
                    new.append(r)
                    continue
                if c.x0 - r.x0 > 0.5:
                    new.append(pymupdf.Rect(r.x0, r.y0, c.x0, r.y1))
                if r.x1 - c.x1 > 0.5:
                    new.append(pymupdf.Rect(c.x1, r.y0, r.x1, r.y1))
            parts = new
        return parts

    def _plan_remove(self, kind):
        """Annotations of `kind` touched by the text selection -> list of (page, xref, colours, opacity, rest)."""
        n = self._sel_norm()
        if not n or self.doc is None or not self.doc.is_pdf:
            return []
        want, plans = MARKUP_TYPES[kind], []
        for i in range(n[0][0], n[1][0] + 1):
            cuts = self.sel_rects(i)
            if not cuts:
                continue
            page = self.doc[i]
            for a in page.annots():
                if a.type[1] != want:
                    continue
                rest, changed = [], False
                for q in self._annot_quad_rects(a):
                    parts = self._subtract(q, cuts)
                    if len(parts) != 1 or abs(parts[0].x0 - q.x0) > 0.01 or abs(parts[0].x1 - q.x1) > 0.01:
                        changed = True
                    rest.extend(parts)
                if changed:
                    plans.append((i, a.xref, dict(a.colors), a.opacity, rest))
            del page
        return plans

    def markup_overlaps(self, kind):
        return bool(self._plan_remove(kind))

    def remove_markup_from_selection(self, kind):
        """Remove highlight / underline / strikeout from the selected text only; the rest stays."""
        plans = self._plan_remove(kind)
        if not plans:
            return 0
        pages = []
        with self.op("Remove " + MARKUP_LABELS[kind]):
            for i, xref, colors, opacity, rest in plans:
                page = self.doc[i]
                old = page.load_annot(xref)
                page.delete_annot(old)
                del old
                if rest:
                    fn = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
                          "strike": page.add_strikeout_annot}[kind]
                    na = fn(quads=rest)
                    if na is not None:
                        na.set_colors(stroke=colors.get("stroke") or self.pdf_color(kind))
                        if opacity is not None and 0 <= opacity < 1:
                            na.set_opacity(opacity)
                        na.update()
                pages.append(i)
        self._touch(pages)
        self.sel = None
        self.viewport().update()
        return len(plans)

    def delete_annot_xref(self, i, xref):
        page = self.doc[i]
        a = page.load_annot(xref)
        if a is not None:
            self.delete_annot(page, a)

    def edit_note_xref(self, i, xref):
        page = self.doc[i]
        a = page.load_annot(xref)
        if a is not None:
            self.edit_note(a)

    def edit_note(self, annot):
        text, ok = QInputDialog.getMultiLineText(self, "Note", "Edit note:",
                                                 annot.info.get("content", ""))
        if ok:
            page = annot.parent                 # keep the page alive while editing
            with self.op("Edit note"):
                annot.set_info(content=text)
                annot.update()
            self._touch([page.number])

    def _click(self, pos):
        if self.tool in ("hand", "select"):
            l = self.link_at(pos)
            if l is not None:
                self.follow_link(l)
                return
        page, a = self.annot_under(pos)
        if a is not None and a.type[1] == "Text":
            self.edit_note(a)

    # ---------------------------------------------------------------- links
    def links(self, i):
        l = self.links_cache.get(i)
        if l is None:
            try:
                l = self.doc[i].get_links()
            except Exception:
                l = []
            self.links_cache[i] = l
        return l

    def link_at(self, pos):
        if self.doc is None or not self.sizes:
            return None
        i, x, y = self._locate(pos.x(), pos.y())
        w, h = self.sizes[i]
        if not (0 <= x <= w and 0 <= y <= h):
            return None
        pt = pymupdf.Point(x, y)
        for l in self.links(i):
            r = l.get("from")
            if r is not None and pt in r:
                return l
        return None

    def _set_cursor(self, shape):
        if shape != self._cur_shape:
            self._cur_shape = shape
            self.viewport().setCursor(shape)

    def _hover_highlight(self, pos):
        """Highlight tool: I-beam over text, cross-hair where a rectangle will be drawn, resize
        cursors on the adjustable rectangle."""
        if self.rect_sel is not None:
            hit = self._rect_hit(pos)
            if hit in ("ok", "cancel"):
                self._set_cursor(Qt.CursorShape.PointingHandCursor)
                return
            if hit == "inside":
                self._set_cursor(Qt.CursorShape.SizeAllCursor)
                return
            if hit in HANDLE_CURSORS:
                self._set_cursor(HANDLE_CURSORS[hit])
                return
        i, x, y = self._locate(pos.x(), pos.y())
        mode = self._highlight_mode_at(i, x, y, QApplication.keyboardModifiers())
        self._set_cursor(Qt.CursorShape.IBeamCursor if mode == "text" else Qt.CursorShape.CrossCursor)

    def _hover(self, pos):
        if self._tb_edit is not None and self._tb_hover(pos):
            return
        if self.doc is not None and self.sizes and self.tool == "highlight":
            self._hover_highlight(pos)
            return
        if self.doc is None or self.tool not in ("hand", "select"):
            return
        over = self.link_at(pos) is not None
        if over != self._over_link:
            self._over_link = over
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if over
                                      else CURSORS[self.tool])

    def jump_to(self, page, y=None):
        """Go to a page (optionally to a y offset in points), remembering where we were."""
        if self.page_pos == {}:
            return
        self.nav_stack.append((self.horizontalScrollBar().value(), self.verticalScrollBar().value()))
        del self.nav_stack[:-50]
        page = max(0, min(self.page_count - 1, page))
        if y is None:
            self.goto_page(page)
        else:
            yd = self._n2d(page, 0.0, max(0.0, y))[1] if self.rots[page] in (0, 180) else 0.0
            top = self.page_pos[page][1] + yd * self.zoom
            self.verticalScrollBar().setValue(int(top - 40))

    def nav_back(self):
        if self.nav_stack:
            hv, vv = self.nav_stack.pop()
            self.horizontalScrollBar().setValue(hv)
            self.verticalScrollBar().setValue(vv)

    def follow_link(self, l):
        kind = l.get("kind")
        if kind == pymupdf.LINK_GOTO:
            pg = l.get("page", -1)
            if pg is not None and 0 <= pg < self.page_count:
                to = l.get("to")
                self.jump_to(pg, to.y if to is not None else None)
        elif kind == pymupdf.LINK_URI:
            uri = l.get("uri", "") or ""
            if uri.lower().startswith(("http://", "https://", "mailto:", "ftp://")):
                QDesktopServices.openUrl(QUrl(uri))
            else:
                QMessageBox.information(self, "Link", "External link:\n%s" % uri)
        elif kind == pymupdf.LINK_NAMED:
            nd = l.get("nameddest")
            if nd:                                    # named destination (very common in LaTeX PDFs)
                try:
                    loc = self.doc.resolve_link("#" + nd)
                except Exception:
                    loc = None
                if loc and loc[0] is not None and 0 <= loc[0] < self.page_count:
                    self.jump_to(loc[0], loc[2])
                return
            cur = self.current_page()               # named action (NextPage, ...)
            target = {"NextPage": cur + 1, "PrevPage": cur - 1, "FirstPage": 0,
                      "LastPage": self.page_count - 1}.get(l.get("name", ""))
            if target is not None:
                self.jump_to(target)
        else:
            QMessageBox.information(self, "Link", "This link type is not supported.")

    # --------------------------------------------------------------- search
    def start_search(self, text):
        self.clear_search(emit=False)
        text = (text or "").strip()
        if self.doc is None or not text:
            self.search_changed.emit()
            return
        self.search_text = text
        self.searching = True
        self._s_page = 0
        self._s_from = self.current_page()
        self._s_pending = True
        self.search_timer.start()
        self.search_changed.emit()

    def clear_search(self, emit=True):
        self.search_timer.stop()
        self.search_text = ""
        self.hits, self.hit_map, self.hit_idx = [], {}, -1
        self.searching = False
        self._s_pending = False
        self.viewport().update()
        if emit:
            self.search_changed.emit()

    def _search_step(self):
        if self.doc is None or not self.searching:
            self.search_timer.stop()
            return
        t0 = time.monotonic()
        n = self.page_count
        while self._s_page < n and time.monotonic() - t0 < 0.03:
            i = self._s_page
            self._s_page += 1
            try:
                rects = native_search(self.doc[i], self.search_text)
            except Exception:
                rects = []
            for r in rects:
                if len(self.hits) >= 20000:
                    break
                self.hit_map.setdefault(i, []).append((len(self.hits), r))
                self.hits.append((i, r))
            if self._s_pending and self.hits and i >= self._s_from:
                k = next((k for k, h in enumerate(self.hits) if h[0] >= self._s_from), None)
                if k is not None:
                    self.hit_idx = k
                    self._s_pending = False
                    self._show_hit()
        if self._s_page >= n:
            self.search_timer.stop()
            self.searching = False
            if self._s_pending and self.hits:
                self.hit_idx = 0
                self._s_pending = False
                self._show_hit()
        self.viewport().update()
        self.search_changed.emit()

    def find_step(self, d):
        if not self.hits:
            return
        self.hit_idx = (self.hit_idx + d) % len(self.hits)
        self._show_hit()
        self.viewport().update()
        self.search_changed.emit()

    def _show_hit(self):
        page, r = self.hits[self.hit_idx]
        r = self._n2d_rect(page, r)
        z = self.zoom
        x0, y0 = self.page_pos[page]
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        vh, vw = self.viewport().height(), self.viewport().width()
        top, bottom = y0 + r.y0 * z, y0 + r.y1 * z
        if top - vs.value() < 30 or bottom - vs.value() > vh - 30:
            vs.setValue(int(top - vh / 3))
        left, right = x0 + r.x0 * z + self._x_off(), x0 + r.x1 * z + self._x_off()
        if left - hs.value() < 30 or right - hs.value() > vw - 30:
            hs.setValue(int(left - vw / 3))

    # ----------------------------------------------------------- rendering
    def _qimage(self, pix):
        return QImage(pix.samples, pix.width, pix.height, pix.stride,
                      QImage.Format.Format_RGB888).copy()

    def _paint_page(self, p, i, x, y, w, h):
        self._paint_page_raw(p, i, x, y, w, h)
        if self.invert:
            p.save()
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
            p.fillRect(QRectF(x, y, w, h), QColor(255, 255, 255))
            p.restore()

    def _paint_page_raw(self, p, i, x, y, w, h):
        dpr = self.devicePixelRatioF()
        z = self.zoom
        p.fillRect(QRectF(x, y, w, h), QColor("white"))
        if w * dpr * h * dpr <= FULL_RENDER_LIMIT:
            key = (i, round(z, 4), dpr)
            img = self.cache.get(key)
            if img is not None:
                self.cache.move_to_end(key)
                p.drawImage(QRectF(x, y, w, h), img)
                if key in self._soft:
                    self._lowmem = True
                return
            # not rendered yet: show the best stand-in now, the sharp page follows in the background
            self._need = True
            if i in self.last:
                p.drawImage(QRectF(x, y, w, h), self.last[i][1])
            elif i in self.low:
                p.drawImage(QRectF(x, y, w, h), self.low[i])
            else:
                p.setPen(QColor(150, 150, 150))
                p.drawText(QRectF(x, y, w, h), int(Qt.AlignmentFlag.AlignCenter), str(i + 1))
        else:
            if self._fast or (time.monotonic() - self._last_scroll) < self._quiet():
                return                      # huge zoom: draw while scrolling pauses (settle repaints)
            vw, vh = self.viewport().width(), self.viewport().height()
            l, t = max(0.0, -x) / z, max(0.0, -y) / z
            r, b = min(w, vw - x) / z, min(h, vh - y) / z
            if r <= l or b <= t:
                return
            budget = self._peak_budget()
            if budget is not None and (r - l) * (b - t) * (z * dpr) ** 2 * 3 * PEAK_FACTOR > budget:
                self._lowmem = True          # not enough free memory even for the visible part: leave it blank
                return
            pix = self.doc[i].get_pixmap(matrix=pymupdf.Matrix(z * dpr, z * dpr),
                                         clip=pymupdf.Rect(l, t, r, b), alpha=False)
            part = self._qimage(pix)
            p.drawImage(QRectF(x + l * z, y + t * z, pix.width / dpr, pix.height / dpr), part)

    def _paint_overlays(self, p, i, x, y):
        z = self.zoom
        for r in self.sel_rects(i):
            p.fillRect(self._dq(i, r, x, y), QColor(40, 110, 255, 90))
        for k, r in self.hit_map.get(i, ()):
            cur = k == self.hit_idx
            p.fillRect(self._dq(i, r, x, y), QColor(255, 140, 0, 150) if cur else QColor(255, 235, 0, 110))
        d, rs = self._rect_drag, self.rect_sel
        rect, live = None, False
        if d is not None and d["kind"] in ("new", "newtext") and d["page"] == i:
            rect = d["rect"]
        elif rs is not None and rs["page"] == i:
            rect, live = rs["rect"], True
        if rect is not None and rect.width > 0 and rect.height > 0:
            qr = self._dq(i, rect, x, y)
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(qcolor(cmyk_rgb(self.colors["highlight"]), 70) if self.tool == "highlight" else Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(30, 30, 30), 1.2, Qt.PenStyle.DashLine))
            p.drawRect(qr)
            if live:
                p.setPen(QPen(QColor(30, 30, 30), 1))
                p.setBrush(QColor("white"))
                for c in self._handle_points(qr).values():
                    p.drawRect(QRectF(c.x() - 3.5, c.y() - 3.5, 7, 7))
                ok, cancel = self._rect_buttons(qr)
                for b, col, sym in ((ok, QColor(46, 160, 67), "\u2714"), (cancel, QColor(200, 50, 50), "\u2715")):
                    p.setPen(QPen(QColor(255, 255, 255), 1))
                    p.setBrush(col)
                    p.drawRoundedRect(b, 4, 4)
                    p.drawText(b, int(Qt.AlignmentFlag.AlignCenter), sym)
            p.restore()
        if self._stroke is not None and self._stroke_page == i:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(qcolor(cmyk_rgb(self.colors["pen"])), max(1.0, 1.8 * z)))
            pts = self._stroke
            for a, b in zip(pts, pts[1:]):
                p.drawLine(self._dp(i, a, x, y), self._dp(i, b, x, y))

    def paintEvent(self, ev):
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), QColor(0x2a, 0x2a, 0x2c) if self.dark else QColor(0x80, 0x80, 0x80))
        if self.doc is None:
            p.setPen(QColor("white"))
            p.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter,
                       "Ctrl+O to open a PDF, or drop a file here")
            return
        hs, vs = self.horizontalScrollBar().value(), self.verticalScrollBar().value()
        vh, xo, z = self.viewport().height(), self._x_off(), self.zoom
        self._need = False
        self._lowmem = False
        for r in range(max(0, bisect_right(self.row_tops, vs) - 1), len(self.rows)):
            top = self.row_tops[r] - vs
            if top > vh:
                break
            if top + self.row_hs[r] < 0:
                continue
            for i in self.rows[r]:
                if i < 0:
                    continue
                px, py = self.page_pos[i]
                x, y = xo + px - hs, py - vs
                self._paint_page(p, i, x, y, self.dsizes[i][0] * z, self.dsizes[i][1] * z)
                self._paint_overlays(p, i, x, y)
                self._paint_tb(p, i, x, y)
        self._place_tb_ui()
        if self._lowmem:
            msg = "Low memory: pages are shown less sharp. Zoom out or close other programs."
            fm = p.fontMetrics()
            bw, bh = fm.horizontalAdvance(msg) + 24, fm.height() + 12
            bx = (self.viewport().width() - bw) // 2
            p.fillRect(QRectF(bx, 8, bw, bh), QColor(40, 40, 40, 215))
            p.setPen(QColor(255, 255, 255))
            p.drawText(QRectF(bx, 8, bw, bh), int(Qt.AlignmentFlag.AlignCenter), msg)
        if self._need:
            self._schedule_render(30 if (time.monotonic() - self._last_scroll) < self._quiet() else 0)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.home is not None and self.doc is None:
            self.home.setGeometry(self.viewport().rect())
        if self.fit:
            self._apply_fit()
        else:
            self._relayout()

    # --------------------------------------------------------------- input
    def wheelEvent(self, ev):
        delta = ev.angleDelta().y()
        right = bool(ev.buttons() & Qt.MouseButton.RightButton)
        ctrl = bool(ev.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if right or ctrl:
            if right:
                self._right_zoomed = True
            if delta and self.doc is not None:
                pos = ev_pos(ev)
                if self.wheel_down_in:
                    delta = -delta
                self.zoom_by((1 + self.zoom_pct / 100.0) ** (delta / 120.0), (pos.x(), pos.y()))
            ev.accept()
            return
        if ev.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            hs = self.horizontalScrollBar()
            hs.setValue(hs.value() - delta // 2)
            ev.accept()
            return
        notch = self.doc is not None and self._is_wheel_notch(ev)
        if self.smooth_scroll and notch:
            self._smooth_wheel(delta)                  # (a touchpad already scrolls smoothly by itself)
            ev.accept()
            return
        if notch:
            sb = self.verticalScrollBar()          # plain wheel: Qt's own distance (48 px x lines), 15% shorter
            sb.setValue(sb.value() - int(round(delta / 120.0 * self._wheel_px())))
            ev.accept()
            return
        super().wheelEvent(ev)

    @staticmethod
    def _is_wheel_notch(ev):
        """True for a turn of a mouse wheel, False for a touchpad (which scrolls smoothly by itself).

        On X11, Qt 6 may give an ordinary mouse wheel a pixelDelta too, so an empty pixelDelta is not
        enough: such a wheel is known by its whole notches (angleDelta is a multiple of 120)."""
        a = ev.angleDelta()
        if a.x() or not a.y():
            return False
        if ev.pixelDelta().isNull():
            return True
        if ev.phase() != Qt.ScrollPhase.NoScrollPhase:      # a touchpad gesture
            return False
        dev = getattr(ev, "device", None)
        if dev is not None and getattr(dev(), "type", None) is not None:
            if "TouchPad" in str(getattr(dev().type(), "name", dev().type())):
                return False
        return a.y() % 120 == 0

    def _arrow_scroll(self, sign):
        step = self.sm["sm_arrow_lines"] / 10.0 * self._line_px()
        self._smooth_by(sign * step, self.sm["sm_arrow_ms"], step + self.sm["sm_arrow_run"])

    def _smooth_stop(self):
        self._sm_timer.stop()
        self._sm_target = None
        self._sm_last = None

    def _gliding(self):
        return self._sm_target is not None and self.verticalScrollBar().value() == self._sm_last

    SMOOTH_MS = 445          # how long one glide takes (milliseconds)

    def _line_px(self):
        """Height of one line of ordinary page text on the screen (about 14.5 pt at this zoom)."""
        return max(14.0, min(40.0, 14.5 * self.zoom))

    def _smooth_start(self):
        if not self._sm_timer.isActive():
            self._sm_timer.start()

    def _smooth_set(self, target, ms=None, cap=None):
        sb = self.verticalScrollBar()
        if cap is not None:                          # never stay ahead of the screen by more than `cap` px
            target = max(sb.value() - cap, min(sb.value() + cap, target))
        self._sm_dur = float(ms or self.SMOOTH_MS)
        self._sm_last = sb.value()
        self._sm_from = float(sb.value())            # (a new notch while gliding starts from where it is now)
        self._sm_t0 = time.monotonic()
        self._sm_prev = None
        self._sm_target = max(float(sb.minimum()), min(float(sb.maximum()), float(target)))
        self._smooth_start()

    def _smooth_by(self, px, ms=None, cap=None):
        """Scroll down by `px` (up when negative): glides, and adds to a glide already going on."""
        sb = self.verticalScrollBar()
        if not self.smooth_scroll:
            sb.setValue(sb.value() + int(px))
            return
        self._smooth_set((self._sm_target if self._gliding() else sb.value()) + px, ms, cap)

    def _smooth_to(self, y):
        """Scroll to position `y`: glides when it is near, jumps when it is far away (no flying through a book)."""
        sb = self.verticalScrollBar()
        if not self.smooth_scroll or abs(y - sb.value()) > self.sm["sm_jump_screens"] * self.viewport().height():
            self._smooth_stop()
            sb.setValue(int(y))
            return
        self._smooth_set(y, self.sm["sm_page_ms"])

    def _wheel_px(self):
        """One plain wheel notch: Qt's own distance (48 px x lines), 15% shorter."""
        return 48 * QApplication.wheelScrollLines() * 0.85

    def _smooth_wheel(self, delta):
        """Speed-aware wheel: slow turns glide a short way, fast turns scroll plainly, with a smooth ramp between."""
        sm, sb = self.sm, self.verticalScrollBar()
        now = time.monotonic()
        dt = now - self._wh_t
        tau = sm["sm_rate_tau"] / 1000.0
        if dt > 0.7:                                   # a run of turning ended: learn how fast this hand goes
            dur = self._wh_t - self._wh_t0
            if self._wh_n >= 10 and dur >= 0.8 and self._wh_peak > sm["sm_rate_lo"] * 1.5:
                top = self._wh_peak / (1.0 - math.exp(-dur / tau))     # the steady rate this run was heading for
                k = sm["sm_rate_learn"]
                self._wh_hi = max(sm["sm_rate_hi_min"], min(sm["sm_rate_hi_max"],
                                  (1 - k) * self._wh_hi + k * 1.1 * top))
            self._wh_peak, self._wh_n, self._wh_t0 = 0.0, 0, now
        self._wh_rate *= math.exp(-min(dt, 30.0) / tau)
        if (delta > 0) != self._wh_up:
            self._wh_rate *= 0.3                       # turned the other way: ease off, do not start over
        self._wh_t, self._wh_up = now, delta > 0
        units = abs(delta) / 120.0
        self._wh_rate += units / tau
        self._wh_peak = max(self._wh_peak, self._wh_rate)
        self._wh_n += 1
        lo = sm["sm_rate_lo"]
        x = max(0.0, min(1.0, (self._wh_rate - lo) / max(1.0, self._wh_hi - lo)))
        f = x * x * (3 - 2 * x)                        # 0 = slow, careful turning; 1 = fast, wants to get there
        scale = sm["sm_wheel_scale"]
        step = delta / 120.0 * self._wheel_px() * (scale + (1.0 - scale) * f)
        if self._fast or f >= 0.97:
            if self._gliding():                        # fast: finish the glide at once, then scroll plainly
                sb.setValue(int(round(self._sm_target)))
            self._smooth_stop()
            sb.setValue(sb.value() - int(round(step)))
            return
        self._smooth_by(-step, max(60.0, sm["sm_wheel_ms"] * (1.0 - f)))

    def _smooth_step(self):
        sb = self.verticalScrollBar()
        if self._sm_target is None or sb.value() != self._sm_last:   # something else scrolled: let go
            self._smooth_stop()
            return
        now = time.monotonic()
        late = self._sm_prev is not None and now - self._sm_prev > 0.12
        self._sm_prev = now
        p = 1.0 if late else (now - self._sm_t0) * 1000.0 / self._sm_dur
        if p >= 1.0:
            sb.setValue(int(round(self._sm_target)))
            self._smooth_stop()
            return
        e = 1.0 - (1.0 - p) ** 3                      # fast start, soft landing
        sb.setValue(int(round(self._sm_from + (self._sm_target - self._sm_from) * e)))
        self._sm_last = sb.value()
        self._smooth_start()

    def mousePressEvent(self, ev):
        self.setFocus()
        if ev.button() == Qt.MouseButton.RightButton:
            self._right_zoomed = False
            if self.doc is not None and self.sizes:
                self._rpan = self._rstart = ev_pos(ev)
                self._rmoved = False
            return
        if ev.button() != Qt.MouseButton.LeftButton or self.doc is None or not self.sizes:
            return
        pos = ev_pos(ev)
        self._press, self._moved = pos, False
        t = self.tool
        if self._tb_edit is not None:
            if self._tb_press(pos):                   # the frame / hanger of the box being typed
                self._press = None
                return
            self._tb_end_edit(True)                   # a click anywhere else ends typing
        if t == "hand":
            self._pan = pos
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        elif t == "highlight":
            self._press_highlight(pos, ev.modifiers())
        elif t == "textbox":
            if self._freetext_at(pos) is None:        # (an existing box needs a double click)
                self._tb_new = self._locate(pos.x(), pos.y())   # only the cursor shows where it will start
        elif t == "select" or t in MARKUP:
            i, x, y = self._locate(pos.x(), pos.y())
            k = self.word_at(i, x, y)
            self.sel = None if k is None else ((i, k), (i, k))
            self._selecting = k is not None
            self.viewport().update()
        elif t == "pen":
            i, x, y = self._locate(pos.x(), pos.y())
            self._stroke, self._stroke_page = [(x, y)], i
        elif t == "note":
            if self._need_pdf():
                i, x, y = self._locate(pos.x(), pos.y())
                text, ok = QInputDialog.getMultiLineText(self, "Note", "Note text:")
                if ok and text.strip():
                    self.add_note(i, x, y, text)
        elif t == "erase":
            page, a = self.annot_under(pos)
            if a is not None:
                self.delete_annot(page, a)

    def mouseMoveEvent(self, ev):
        pos = ev_pos(ev)
        if self._rpan is not None and (ev.buttons() & Qt.MouseButton.RightButton):
            if not self._rmoved and (pos - self._rstart).manhattanLength() > 4:
                self._rmoved = True
                self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._rmoved:                                   # whatever tool is on: move the page
                d = pos - self._rpan
                self._rpan = pos
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        if self._tb_drag is not None and (ev.buttons() & Qt.MouseButton.LeftButton):
            self._tb_drag_move(pos)
            return
        if self._press is None:
            self._hover(pos)
            return
        if self._press is not None and (pos - self._press).manhattanLength() > 3:
            self._moved = True
        if self._rect_drag is not None:
            self._drag_rect(pos)
            self.viewport().update()
        elif self._pan is not None:
            d = pos - self._pan
            self._pan = pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
        elif self._selecting and self.sel:
            i, x, y = self._locate(pos.x(), pos.y())
            k = self.word_at(i, x, y)
            if k is not None:
                self.sel = (self.sel[0], (i, k))
                self.viewport().update()
        elif self._stroke is not None:
            i, x, y = self._locate(pos.x(), pos.y())
            if i == self._stroke_page:
                self._stroke.append((x, y))
                self.viewport().update()

    def mouseReleaseEvent(self, ev):
        pos = ev_pos(ev)
        if ev.button() == Qt.MouseButton.LeftButton:
            if self._tb_drag is not None:
                self._tb_drag_end()
                self._press = None
                return
            if self._tb_new is not None:
                i, x, y = self._tb_new
                self._tb_new = None
                self._press = None
                self.begin_tb_edit(i, None, x, y)
                return
            if self._rect_drag is not None:
                self._finish_rect_drag()
            elif self._pan is not None:
                self._pan = None
                self.viewport().setCursor(CURSORS["hand"])
                if not self._moved:
                    self._click(pos)
            elif self._selecting:
                self._selecting = False
                if not self._moved:
                    self.sel = None
                    self._click(pos)
                elif self.tool in MARKUP:
                    self.markup_selection(self.tool)
            elif self.tool == "highlight" and not self._moved:
                self._click(pos)
            elif self._stroke is not None:
                self._finish_stroke()
            elif self._press is not None and self.tool == "select":
                self._click(pos)
            self._press = None
            self.viewport().update()
        elif ev.button() == Qt.MouseButton.RightButton:
            moved = self._rmoved
            self._rpan = self._rstart = None
            self._rmoved = False
            if moved:
                self.viewport().setCursor(CURSORS.get(self.tool, CURSORS["hand"]))
            elif not self._right_zoomed and self.menu_factory:        # a plain click: the menu
                menu = self.menu_factory(self, pos)
                run_exec(menu, ev_global(ev))
                menu.deleteLater()
            self._right_zoomed = False

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self.doc is not None and self.doc.is_pdf and self.sizes:
            hit = self._freetext_at(ev_pos(ev))
            if hit:                                   # a double click, in any tool, makes the box editable
                self._tb_drag = self._tb_new = None
                self._press = self._pan = None
                self._selecting = False
                self.sel = None
                self.begin_tb_edit(hit[0], hit[1])
                return
        super().mouseDoubleClickEvent(ev)

    def keyPressEvent(self, ev):
        k, mod = ev.key(), ev.modifiers()
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        K = Qt.Key
        if k == K.Key_PageDown or (k == K.Key_Space and not mod):
            self._smooth_by(int(self.viewport().height() * self.sm["sm_page_pct"] / 100.0), self.sm["sm_page_ms"])
        elif k == K.Key_PageUp or (k == K.Key_Space and mod & Qt.KeyboardModifier.ShiftModifier):
            self._smooth_by(-int(self.viewport().height() * self.sm["sm_page_pct"] / 100.0), self.sm["sm_page_ms"])
        elif k == K.Key_Down:
            self._arrow_scroll(1)
        elif k == K.Key_Up:
            self._arrow_scroll(-1)
        elif k in (K.Key_Right, K.Key_Left):
            sign = 1 if k == K.Key_Right else -1
            if hs.maximum() > 0:
                hs.setValue(hs.value() + 60 * sign)
            else:
                self.goto_row_offset(sign, True)
        elif k == K.Key_Home:
            self.goto_page(0, True)
        elif k == K.Key_End:
            self.goto_page(self.page_count - 1, True)
        elif k in (K.Key_Return, K.Key_Enter) and self.rect_sel is not None:
            self.apply_rect_highlight()
        elif k == K.Key_Escape:
            self.sel = None
            self.cancel_rect()
        else:
            super().keyPressEvent(ev)


def _on_fuse(path):
    """True if `path` is on a FUSE filesystem (NTFS / exFAT drives mounted by ntfs-3g and friends)."""
    best, kind = "", ""
    try:
        with open("/proc/self/mounts", encoding="utf-8", errors="replace") as f:
            for line in f:
                p = line.split()
                m = p[1].replace("\\040", " ")
                if (path == m or path.startswith(m.rstrip("/") + "/")) and len(m) >= len(best):
                    best, kind = m, p[2]
    except OSError:
        return False
    return kind.startswith("fuse")


def _release_handles(path):
    """Before `path` is replaced: move every open handle on it to a private, nameless local copy.
    FUSE cannot delete a file that is still open; it renames it to .fuse_hiddenXXXX on the drive,
    where it stays for good after a crash or unplug. The open document reads the same bytes."""
    path = os.path.realpath(path)
    if not os.path.isfile(path) or not _on_fuse(path):
        return
    try:
        st, fds = os.stat(path), []
        for name in os.listdir("/proc/self/fd"):
            try:
                if os.path.samestat(os.fstat(int(name)), st):
                    fds.append(int(name))
            except OSError:
                pass
        if not fds:
            return
        cache = os.path.join(os.path.expanduser("~"), ".cache", "sureader")
        os.makedirs(cache, exist_ok=True)
        with tempfile.TemporaryFile(dir=cache) as copy:     # no name: freed by itself, even on a crash
            with open(path, "rb") as src:
                shutil.copyfileobj(src, copy, 1 << 20)
            copy.flush()
            for fd in fds:
                pos = os.lseek(fd, 0, os.SEEK_CUR)
                os.dup2(copy.fileno(), fd, inheritable=False)
                os.lseek(fd, pos, os.SEEK_SET)
    except OSError:
        pass                                  # saving still works; only the hidden file may appear


class BookmarkStore:
    """Per-file user bookmarks, kept in ~/.config/sumatra-linux/bookmarks.json"""

    _shared = None

    @classmethod
    def shared(cls):
        """One instance for all windows (two windows must not overwrite each other's data)."""
        if cls._shared is None:
            cls._shared = cls()
        return cls._shared

    def __init__(self):
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        self.file = os.path.join(base, "sumatra-linux", "bookmarks.json")
        try:
            with open(self.file, encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception:
            self.data = {}

    def get(self, path):
        return [dict(b) for b in self.data.get(os.path.realpath(path), [])]

    def put(self, path, items):
        key = os.path.realpath(path)
        if items:
            self.data[key] = items
        else:
            self.data.pop(key, None)
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            tmp = self.file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.file)
        except Exception:
            pass


class MarkList(QListWidget):
    delete_requested = pyqtSignal()
    resized = pyqtSignal()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.resized.emit()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Delete:
            self.delete_requested.emit()
        else:
            super().keyPressEvent(ev)


class ThumbView(QAbstractScrollArea):
    """Page thumbnails. Only the visible cells are drawn and thumbnails are rendered one at a time
    in the background, so even a thousand-page scan neither freezes nor needs seconds to build.
    Every cell has the shape of its page (slides are wide, A4 is tall), so there are no big gaps."""
    page_clicked = pyqtSignal(int)
    TW = 120                         # start value; it follows the width of the panel (80 - 400 px)
    LABEL_H = 34                     # room for the page number under each thumbnail

    def __init__(self):
        super().__init__()
        self.pix_tw = self.TW            # width the stored thumbnails were rendered at
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.timeout.connect(self._resize_settled)
        self.n = 0
        self.cur = -1
        self.aspects = []                # height / width of every page
        self.tops = [0]                  # y of every cell (+ the total height at the end)
        self.pix = OrderedDict()
        self.render_fn = None
        self.invert = False              # "Invert color": also for the cells not rendered yet
        _governor().register_extra(self)
        self._last_scroll = 0.0
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.verticalScrollBar().setSingleStep(80)
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._render_step)

    def count(self):
        return self.n

    # -- geometry
    def _th(self, i):
        a = self.aspects[i] if i < len(self.aspects) else 4 / 3.0
        return max(24, int(round(self.TW * a)))

    def _cell(self, i):
        return self._th(i) + self.LABEL_H

    def _relayout(self):
        t, tops = 0, [0]
        for i in range(self.n):
            t += self._cell(i)
            tops.append(t)
        self.tops = tops

    def _index_at(self, y):
        return max(0, min(self.n - 1, bisect.bisect_right(self.tops, y) - 1)) if self.n else 0

    def set_count(self, n, render_fn, aspects=None):
        self.n, self.render_fn, self.cur = n, render_fn, -1
        self.aspects = [min(2.5, max(0.4, a)) for a in (aspects or [])]
        self.pix.clear()
        self._relayout()
        self._update_range()
        self.verticalScrollBar().setValue(0)
        self.viewport().update()
        self._sched()

    def set_aspect(self, i, a):
        a = min(2.5, max(0.4, a))
        if 0 <= i < len(self.aspects) and abs(self.aspects[i] - a) > 1e-6:
            self.aspects[i] = a
            self._relayout()
            self._update_range()
            self.viewport().update()

    def _update_range(self):
        vh = self.viewport().height()
        vs = self.verticalScrollBar()
        vs.setRange(0, max(0, self.tops[-1] - vh))
        vs.setPageStep(vh)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        tw = max(80, min(400, (self.viewport().width() - 24) // 4 * 4))
        if tw != self.TW:
            y = self.verticalScrollBar().value()
            i = self._index_at(y)
            frac = i + (y - self.tops[i]) / max(1.0, float(self._cell(i))) if self.n else 0   # keep the same page on top
            self.TW = tw
            self._relayout()
            self._update_range()
            if self.n:
                k = min(int(frac), self.n - 1)
                self.verticalScrollBar().setValue(int(self.tops[k] + (frac - k) * self._cell(k)))
            self._settle.start(300)              # sharp thumbnails once the border stops moving
        self._update_range()
        self.viewport().update()

    def _resize_settled(self):
        self.pix.clear()
        self.pix_tw = self.TW
        self.viewport().update()
        self._sched()

    def showEvent(self, ev):
        super().showEvent(ev)
        self._sched()

    def _visible(self, extra=0):
        if not self.n:
            return range(0)
        vs, vh = self.verticalScrollBar().value(), self.viewport().height()
        first = self._index_at(vs)
        last = self._index_at(vs + vh)
        return range(max(0, first - extra), min(self.n, last + 1 + extra))

    def _scrolled(self, *a):
        self._last_scroll = time.monotonic()
        self.viewport().update()
        self._sched()

    def _sched(self):
        if not self._timer.isActive():
            self._timer.start(110 if (time.monotonic() - self._last_scroll) < 0.15 else 4)

    def _render_step(self):
        if self.render_fn is None or not self.isVisible():
            return
        if (time.monotonic() - self._last_scroll) < 0.1:          # still scrolling: wait
            self._sched()
            return
        vs, vh = self.verticalScrollBar().value(), self.viewport().height()
        mid = self._index_at(vs + vh // 2)
        for i in sorted(self._visible(2), key=lambda k: abs(k - mid)):
            if i in self.pix:
                continue
            try:
                pm = self.render_fn(i)
            except Exception:
                pm = None
            self.pix[i] = pm if pm is not None else QPixmap()
            self.pix_tw = self.TW
            while len(self.pix) > 400:
                self.pix.popitem(last=False)
            self.viewport().update()
            self._sched()
            return

    def _mem_bytes(self):
        """For the MemoryGovernor: memory held by the thumbnails."""
        return sum(pm.width() * pm.height() * 4 for pm in list(self.pix.values()) if not pm.isNull())

    def _mem_shrink(self):
        """Under memory pressure keep only the thumbnails near the visible ones (they are cheap to redo)."""
        while len(self.pix) > 60:
            self.pix.popitem(last=False)

    def reload(self):
        """Render every thumbnail again (the page colours changed)."""
        self.pix.clear()
        self.viewport().update()
        self._sched()

    def invalidate(self, i):
        if i in self.pix:
            del self.pix[i]
            self.viewport().update()
            self._sched()

    def select_page(self, page):
        if page == self.cur:
            return
        self.cur = page
        if 0 <= page < self.n and page not in self._visible():
            vh = self.viewport().height()
            self.verticalScrollBar().setValue(max(0, self.tops[page] - (vh - self._cell(page)) // 2))
        self.viewport().update()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self.n:
            y = self.verticalScrollBar().value() + ev_pos(ev).y()
            if 0 <= y < self.tops[-1]:
                self.page_clicked.emit(int(self._index_at(y)))

    def paintEvent(self, ev):
        p = QPainter(self.viewport())
        pal = self.palette()
        base = pal.color(QPalette.ColorRole.Base)
        p.fillRect(self.viewport().rect(), base)
        vs, vw = self.verticalScrollBar().value(), self.viewport().width()
        for i in self._visible():
            top = self.tops[i] - vs
            th = self._th(i)
            if i == self.cur:
                hl = QColor(pal.color(QPalette.ColorRole.Highlight))
                hl.setAlpha(90)
                p.fillRect(QRect(3, top + 2, vw - 6, th + self.LABEL_H - 4), hl)
            pm = self.pix.get(i)
            if pm is not None and not pm.isNull():
                if self.pix_tw != self.TW:               # border is being dragged: scale what we have
                    s = self.TW / float(self.pix_tw)
                    w_, h_ = int(pm.width() * s), int(pm.height() * s)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    p.drawPixmap(QRect((vw - w_) // 2, top + 4, w_, h_), pm)
                else:
                    p.drawPixmap((vw - pm.width()) // 2, top + 4, pm)
            else:
                box = QRect((vw - self.TW) // 2, top + 4, self.TW, th)
                p.fillRect(box, QColor(10, 10, 10) if self.invert else
                           QColor(60, 60, 64) if base.lightness() < 100 else QColor(245, 245, 245))
                p.setPen(QColor(150, 150, 150))
                p.drawRect(box.adjusted(0, 0, -1, -1))
            p.setPen(pal.color(QPalette.ColorRole.Text))
            p.drawText(QRect(0, top + 4 + th + 2, vw, 26), int(Qt.AlignmentFlag.AlignCenter), str(i + 1))


class Dock(QDockWidget):
    closed = pyqtSignal()
    resized = pyqtSignal()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.resized.emit()

    def closeEvent(self, ev):
        super().closeEvent(ev)
        self.closed.emit()


class Sidebar(QObject):
    """Controller for three independent panels: outline, thumbnails, bookmarks."""
    TW, TH = 120, 160

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.view = None
        self.has_toc = False
        self.mark_thumbs = True
        UR = Qt.ItemDataRole.UserRole
        self.UR = UR

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemClicked.connect(lambda it, col=0: self._goto(it.data(0, UR)))

        self.thumbs = ThumbView()
        self.thumbs.page_clicked.connect(self._goto)

        self.marks = MarkList()
        self.marks.itemClicked.connect(lambda it: self._goto(it.data(UR)))
        self.marks.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.marks.customContextMenuRequested.connect(self._marks_menu)
        self.marks.delete_requested.connect(self._delete_selected)

        self._mark_queue = []
        self._mark_gen = 0
        self._mark_icons = {}              # page -> QIcon: bookmark thumbnails are made once
        self.mark_tw = 120                 # width of a bookmark thumbnail (follows the panel width)
        self._mark_settle = QTimer(self)
        self._mark_settle.setSingleShot(True)
        self._mark_settle.timeout.connect(self._mark_resized)
        self.marks.resized.connect(lambda: self._mark_settle.start(250))
        self._mark_doc = None
        self._mark_scrolled = 0.0
        self.marks.verticalScrollBar().valueChanged.connect(lambda v: setattr(self, "_mark_scrolled", time.monotonic()))

    def set_mark_thumbs(self, on):
        self.mark_thumbs = on
        self._refresh_marks()

    def _goto(self, page):
        if self.view is not None and page is not None:
            self.view.jump_to(int(page))
            self.view.setFocus()

    # ------------------------------------------------------------- content
    def set_view(self, v, fresh=False):
        self.view = v
        self.tree.clear()
        self.thumbs.set_count(0, None)
        self.thumbs.invert = bool(v is not None and v.invert)
        self.has_toc = False
        if v is None or v.doc is None:
            self.marks.clear()
            return
        try:
            toc = v.doc.get_toc(simple=True)
        except Exception:
            toc = []
        self.has_toc = bool(toc)
        stack = [(0, self.tree.invisibleRootItem())]
        for lvl, title, page in toc:
            while len(stack) > 1 and stack[-1][0] >= lvl:
                stack.pop()
            it = QTreeWidgetItem(stack[-1][1], [(title or "").strip() or "(untitled)"])
            it.setData(0, self.UR, page - 1 if page > 0 else None)
            stack.append((lvl, it))
        if not toc:
            it = QTreeWidgetItem(self.tree, ["(no outline in this document)"])
            it.setDisabled(True)
        else:
            self.tree.expandToDepth(0)
        self.thumbs.set_count(v.page_count, self._thumb_pix,
                              [h / max(1.0, w) for (w, h) in v.dsizes])
        self._refresh_marks()
        self.select_page(v.current_page())

    def select_page(self, page):
        self.thumbs.select_page(page)

    # ----------------------------------------------------------- thumbnails
    @property
    def _loaded(self):
        return {k for k, pm in self.thumbs.pix.items() if not pm.isNull()}

    def _thumb_pix(self, i, tw=None, box=False):
        """Thumbnail of page i as a QPixmap with a thin border (None if it cannot be rendered).
        `tw` = width in px (default: the current width of the Thumbnails panel). The thumbnail fills
        that width; with box=True it fits inside a tw x (4/3 tw) box instead (bookmark list)."""
        v = self.view
        if v is None or v.doc is None or not (0 <= i < v.page_count):
            return None
        tw = tw or self.thumbs.TW
        th = tw * 4 // 3
        page = v.doc[i]
        r = page.rect
        z = min(tw / max(r.width, 1), th / max(r.height, 1)) if box else tw / max(r.width, 1)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
        del page
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        if v.invert:
            img.invertPixels()
        pm = QPixmap.fromImage(img)
        pp = QPainter(pm)
        pp.setPen(QColor(150, 150, 150))
        pp.drawRect(0, 0, pm.width() - 1, pm.height() - 1)
        pp.end()
        return pm

    def invert_changed(self):
        """"Invert color" was ticked or unticked: redo page and bookmark thumbnails."""
        self.thumbs.invert = bool(self.view is not None and self.view.invert)
        self.thumbs.reload()
        self._mark_icons = {}
        self._refresh_marks()

    def refresh_thumb(self, i):
        v = self.view
        if v is not None and i < len(v.dsizes):
            w, h = v.dsizes[i]
            self.thumbs.set_aspect(i, h / max(1.0, w))
        self.thumbs.invalidate(i)
        self._mark_icons.pop(i, None)
        for r in range(self.marks.count()):               # bookmark thumbnails follow annotation changes
            it = self.marks.item(r)
            if self.mark_thumbs and it is not None and it.data(self.UR) == i:
                self._mark_queue.append(r)
        if self._mark_queue:
            QTimer.singleShot(60, self._mark_icon_step)

    # ------------------------------------------------------------ bookmarks
    def _items(self):
        v = self.view
        return self.store.get(v.path) if v is not None and v.path else []

    def _refresh_marks(self):
        self.marks.clear()
        self._mark_gen += 1
        self._mark_queue = []
        use = self.mark_thumbs and self.view is not None and self.view.doc is not None
        doc = self.view.doc if self.view is not None else None
        if doc is not self._mark_doc:                      # another document: old thumbnails are useless
            self._mark_doc = doc
            self._mark_icons = {}
        tw_now = self._mark_tw_now()
        if tw_now != self.mark_tw:                         # panel got wider / narrower: new thumbnail size
            self.mark_tw = tw_now
            self._mark_icons = {}
        mtw, mth = self.mark_tw, self.mark_tw * 4 // 3
        if use:
            self.marks.setViewMode(QListView.ViewMode.IconMode)
            self.marks.setFlow(QListView.Flow.TopToBottom)
            self.marks.setWrapping(False)
            self.marks.setMovement(QListView.Movement.Static)
            self.marks.setResizeMode(QListView.ResizeMode.Adjust)
            self.marks.setIconSize(QSize(mtw, mth))
            self.marks.setGridSize(QSize(max(mtw + 20, self.marks.viewport().width() - 6), mth + 64))
            self.marks.setWordWrap(True)
            self.marks.setUniformItemSizes(True)
            self.marks.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
            self.marks.verticalScrollBar().setSingleStep(48)          # smooth wheel: ~150 px per notch
            ph = QPixmap(mtw, mth)
            ph.fill(QColor(10, 10, 10) if self.view.invert else QColor(245, 245, 245))
            pp = QPainter(ph)
            pp.setPen(QColor(150, 150, 150))
            pp.drawRect(0, 0, mtw - 1, mth - 1)
            pp.end()
            ph_icon = QIcon(ph)
        else:
            self.marks.setViewMode(QListView.ViewMode.ListMode)
            self.marks.setFlow(QListView.Flow.TopToBottom)
            self.marks.setWrapping(False)
            self.marks.setIconSize(QSize(16, 16))
            self.marks.setGridSize(QSize(-1, -1))
            self.marks.setWordWrap(False)
        for b in self._items():
            if use:
                it = QListWidgetItem(self._mark_icons.get(b["page"], ph_icon), "%s\n(p. %d)" % (b["label"], b["page"] + 1))
            else:
                it = QListWidgetItem("%s  (p. %d)" % (b["label"], b["page"] + 1))
            it.setData(self.UR, b["page"])
            self.marks.addItem(it)
        if use and self.marks.count():
            self._mark_queue = [r for r in range(self.marks.count())
                                if self.marks.item(r).data(self.UR) not in self._mark_icons]
            if self._mark_queue:
                QTimer.singleShot(20, self._mark_icon_step)

    def _mark_tw_now(self):
        vw = self.marks.viewport().width()
        return max(80, min(400, (vw - 40) // 8 * 8))

    def _mark_resized(self):
        if self.mark_thumbs and self._mark_tw_now() != self.mark_tw and self.marks.count():
            self._refresh_marks()

    def _mark_icon_step(self):
        """Make the bookmark thumbnails one by one: the ones on screen first, and never while the
        list is being scrolled (so scrolling stays smooth)."""
        if not self._mark_queue or not self.mark_thumbs:
            return
        gen = self._mark_gen
        if time.monotonic() - self._mark_scrolled < 0.3:
            QTimer.singleShot(150, self._mark_icon_step)
            return
        top = self.marks.indexAt(QPoint(5, 5)).row()
        top = max(top, 0)
        r = min(self._mark_queue, key=lambda q: abs(q - top))
        self._mark_queue.remove(r)
        it = self.marks.item(r)
        if it is not None:
            page = it.data(self.UR)
            try:
                pm = self._thumb_pix(page, self.mark_tw, box=True)
                if pm is not None and gen == self._mark_gen:
                    icon = QIcon(pm)
                    self._mark_icons[page] = icon
                    it.setIcon(icon)
            except Exception:
                pass
        if self._mark_queue and gen == self._mark_gen:
            QTimer.singleShot(15, self._mark_icon_step)

    def add_bookmark(self):
        v = self.view
        if v is None or v.doc is None or not v.path:
            return
        page = v.current_page()
        default = " ".join(w[4] for w in v.words(page)[:6]) or "Page %d" % (page + 1)
        label, ok = QInputDialog.getText(self.marks, "Add bookmark", "Name (page %d):" % (page + 1),
                                         QLineEdit.EchoMode.Normal, default[:80])
        if not ok:
            return
        items = [b for b in self._items() if b["page"] != page]
        items.append({"page": page, "label": label.strip() or default})
        items.sort(key=lambda b: b["page"])
        self.store.put(v.path, items)
        self._refresh_marks()

    def _marks_menu(self, pos):
        item = self.marks.itemAt(pos)
        if item is None:
            return
        m = QMenu(self.marks)
        m.addAction("Rename…", lambda checked=False: self._rename(item))
        m.addAction("Delete", lambda checked=False: self._delete(item))
        run_exec(m, self.marks.viewport().mapToGlobal(pos))

    def _rename(self, item):
        page = item.data(self.UR)
        items = self._items()
        for b in items:
            if b["page"] == page:
                new, ok = QInputDialog.getText(self.marks, "Rename bookmark", "Name:",
                                               QLineEdit.EchoMode.Normal, b["label"])
                if ok and new.strip():
                    b["label"] = new.strip()
                    self.store.put(self.view.path, items)
                    self._refresh_marks()
                return

    def _delete(self, item):
        page = item.data(self.UR)
        self.store.put(self.view.path, [b for b in self._items() if b["page"] != page])
        self._refresh_marks()

    def _delete_selected(self):
        item = self.marks.currentItem()
        if item is not None:
            self._delete(item)


class RecentStore:
    """Open counts per file (for the start page) + thumbnail cache location."""

    _shared = None

    @classmethod
    def shared(cls):
        if cls._shared is None:
            cls._shared = cls()
        return cls._shared

    def __init__(self):
        cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
        self.file = os.path.join(cfg, "sumatra-linux", "recent.json")
        self.thumb_dir = os.path.join(cache, "sumatra-linux", "thumbs")
        try:
            with open(self.file, encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception:
            self.data = {}
        self.data.setdefault("hide", False)
        self.data.setdefault("docs", {})
        self.data.setdefault("modes", {})
        self.data.setdefault("pos", {})            # last page / zoom of every file
        self.data.setdefault("panels", {})
        self.data.setdefault("widths", {})
        self.data.setdefault("settings", {})
        self.data.setdefault("pins", {})          # pinned books: path -> time pinned
        self.data.setdefault("session", None)     # {"windows": [{"tabs": [...], "current": n}]}

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            tmp = self.file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.file)
        except Exception:
            pass

    def touch(self, path, bump=True):
        """Record that a file was opened (bump=False: only refresh its 'recent' time)."""
        d = self.data["docs"].setdefault(os.path.realpath(path), {"n": 0, "t": 0})
        if bump:
            d["n"] += 1
        d["t"] = time.time()
        self._save()

    def remove(self, path):
        self.data["docs"].pop(path, None)
        self.data["pins"].pop(path, None)
        self._save()

    def recent(self, n=10):
        """Most recently opened files (newest first); files that no longer exist are skipped."""
        items = [(k, v) for k, v in self.data["docs"].items() if os.path.isfile(k)]
        items.sort(key=lambda kv: -kv[1].get("t", 0))
        return [k for k, _ in items[:n]]

    def clear(self):
        self.data["docs"] = {}
        self._save()

    PANELS = ("outline", "thumbs", "marks")

    def get_width(self, path):
        """Remembered side-panel width (px) for this file, or None."""
        w = self.data["widths"].get(os.path.realpath(path))
        return int(w) if isinstance(w, (int, float)) and w > 0 else None

    def set_width(self, path, w):
        self.data["widths"][os.path.realpath(path)] = int(w)
        self._save()

    SETTING_DEFAULTS = {"dark": False, "smooth_scroll": True,
                        "mark_thumbs": True, "invert": False, "hl_mode": "auto", "open_mode": "tabs", "tab_view": "list",
                        "color_highlight": 0, "color_underline": 0,
                        "color_strike": 0, "color_pen": 0, "palette": None,
                        "tb_text": [0, 0, 0, 100], "tb_fs": 14.0, "session_mode": "new",
                        "home_sort": "recent"}

    def setting(self, name):
        return self.data["settings"].get(name, self.SETTING_DEFAULTS[name])

    def set_setting(self, name, value):
        self.data["settings"][name] = value
        self._save()

    def set_session(self, sess):
        self.data["session"] = sess
        self._save()

    @property
    def zoom_step(self):
        try:
            return max(2, min(100, int(self.data.get("zoom_step", 10))))
        except (TypeError, ValueError):
            return 10

    @zoom_step.setter
    def zoom_step(self, v):
        self.data["zoom_step"] = max(2, min(100, int(v)))
        self._save()

    def get_panels(self, path):
        """Which side panels are open for this file (default: all three)."""
        st = self.data["panels"].get(os.path.realpath(path), {})
        return {k: bool(st.get(k, True)) for k in self.PANELS}

    def set_panels(self, path, state):
        key = os.path.realpath(path)
        if all(state.get(k, True) for k in self.PANELS):
            self.data["panels"].pop(key, None)          # default -> nothing to remember
        else:
            self.data["panels"][key] = {k: bool(state.get(k, True)) for k in self.PANELS}
        self._save()

    def get_pos(self, path):
        p = self.data["pos"].get(os.path.realpath(path))
        return dict(p) if isinstance(p, dict) else None

    def set_pos(self, path, state):
        key = os.path.realpath(path)
        if self.data["pos"].get(key) != state:
            self.data["pos"][key] = state
            self._save()

    def get_mode(self, path):
        m = self.data["modes"].get(os.path.realpath(path), "single")
        return m if m in ("single", "facing", "book") else "single"

    def set_mode(self, path, mode):
        key = os.path.realpath(path)
        if mode == "single":
            self.data["modes"].pop(key, None)
        else:
            self.data["modes"][key] = mode
        self._save()

    @property
    def hide(self):
        return bool(self.data.get("hide"))

    @hide.setter
    def hide(self, v):
        self.data["hide"] = bool(v)
        self._save()

    LIST_MAX = 10          # recently opened books on the start page - pinned books are not counted

    def is_pinned(self, path):
        return os.path.realpath(path) in self.data["pins"]

    def _ranked(self, exclude=()):
        """Unpinned books: most recently opened first, or (home_sort = frequent) most opened first."""
        pins = self.data["pins"]
        items = [(k, v) for k, v in self.data["docs"].items()
                 if k not in pins and k not in exclude]        # also books that are not mounted now
        if self.setting("home_sort") == "frequent":
            items.sort(key=lambda kv: (-kv[1].get("n", 0), -kv[1].get("t", 0)))
        else:
            items.sort(key=lambda kv: -kv[1].get("t", 0))
        return [k for k, _ in items]

    def set_pinned(self, path, on):
        key = os.path.realpath(path)
        if on:
            self.data["pins"][key] = time.time()
        else:
            self.data["pins"].pop(key, None)
            # an unpinned book joins the list like one that was just opened: it takes the first
            # place and the oldest book of the list drops out
            rest = self._ranked(exclude=(key,))
            d = self.data["docs"].setdefault(key, {"n": 0, "t": 0})
            if self.setting("home_sort") == "frequent" and len(rest) >= self.LIST_MAX:
                d["n"] = max(d.get("n", 0), self.data["docs"][rest[self.LIST_MAX - 1]].get("n", 0))
            d["t"] = time.time()
        self._save()

    def top(self, n=None):
        """Pinned books (in the order they were pinned) + the `n` first other books of the chosen order."""
        n = self.LIST_MAX if n is None else n
        pins = sorted((t, k) for k, t in self.data["pins"].items())
        return [k for _, k in pins] + self._ranked()[:n]

    def thumb_path(self, path):
        st = os.stat(path)             # (raises OSError if the file is not there)
        h = hashlib.sha1(("%s|%d|%d" % (path, st.st_mtime_ns, st.st_size)).encode()).hexdigest()
        return os.path.join(self.thumb_dir, h + ".png")


def pin_icon(pinned):
    """A small drawing-pin icon: red when the book is pinned, grey otherwise."""
    pm = QPixmap(24, 24)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(12, 12)
    p.rotate(40)
    p.translate(-12, -12)
    p.setPen(QPen(QColor(60, 60, 60), 1))
    p.setBrush(QColor(205, 40, 40) if pinned else QColor(150, 150, 150))
    p.drawRoundedRect(QRectF(7, 1.5, 10, 9), 3, 3)
    p.drawRect(QRectF(5, 10, 14, 2.5))
    p.setPen(QPen(QColor(70, 70, 70), 1.6))
    p.drawLine(QPointF(12, 12.5), QPointF(12, 22.5))
    p.end()
    return QIcon(pm)


class Card(QWidget):
    """One document on the start page: thumbnail + file name."""
    W, H = 212, 150
    clicked = pyqtSignal()
    remove_requested = pyqtSignal()
    pin_toggled = pyqtSignal()

    def __init__(self, path, pinned=False):
        super().__init__()
        self.path = path
        self.pinned = pinned
        self.missing = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.thumb = QLabel()
        self.thumb.setFixedSize(self.W + 2, self.H + 2)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setStyleSheet("background: white; border: 1px solid #555; color: #888;")
        self.thumb.setText("…")
        self.name = QLabel()
        self.name.setStyleSheet("color: #000;")
        self.dark = False
        self.name.setText(self.name.fontMetrics().elidedText(
            os.path.basename(path), Qt.TextElideMode.ElideRight, self.W - 6))
        self.name.setToolTip(path)
        lay.addWidget(self.thumb)
        lay.addWidget(self.name)
        self.pin = QToolButton(self.thumb)               # pin in the top-right corner of the thumbnail
        self.pin.setFixedSize(26, 26)
        self.pin.setIconSize(QSize(20, 20))
        self.pin.setCursor(Qt.CursorShape.ArrowCursor)
        self.pin.move(self.W + 2 - 26 - 3, 3)
        self.pin.clicked.connect(lambda checked=False: self.pin_toggled.emit())
        self.set_pinned(pinned)
        self.setFixedWidth(self.W + 2)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def set_pinned(self, pinned):
        self.pinned = pinned
        self.pin.setIcon(pin_icon(pinned))
        self.pin.setToolTip("Unpin (can be removed from the list again)" if pinned
                            else "Pin (keep this book on the start page)")
        self.pin.setStyleSheet("QToolButton { background: rgba(255,255,255,%d); border: 1px solid %s; "
                               "border-radius: 4px; }" % ((235, "#c82828") if pinned else (170, "#999999")))

    def set_dark(self, dark):
        self.dark = dark
        self.name.setStyleSheet("color: %s;" % ("#dddddd" if dark else "#000000"))
        self.thumb.setStyleSheet("background: %s; border: 1px solid %s; color: #888;" % (
            ("#1e1e1e", "#888") if dark else ("white", "#555")))

    def set_missing(self, missing):
        """The file is not there (e.g. an external drive that is not mounted): grey title, tooltip."""
        self.missing = missing
        self.name.setToolTip(("File not found:\n%s" % self.path) if missing else self.path)
        self.name.setEnabled(not missing)

    def set_thumb(self, pm):
        if pm is None or pm.isNull():
            self.thumb.setText(os.path.splitext(self.path)[1].upper().lstrip(".") or "FILE")
        else:
            self.thumb.setPixmap(pm)

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction("Unpin" if self.pinned else "Pin book", lambda checked=False: self.pin_toggled.emit())
        m.addAction("Remove from list", lambda checked=False: self.remove_requested.emit())
        run_exec(m, self.mapToGlobal(pos))

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self.rect().contains(ev_pos(ev)):
            self.clicked.emit()


class HomePage(QScrollArea):
    """'Frequently Read' start page shown in an empty tab (like SumatraPDF)."""
    open_path = pyqtSignal(str)
    open_dialog = pyqtSignal()
    MAX = 10

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.dark = False
        self.cards = []
        self._paths = None
        self._cols = 0
        self._queue = []
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.inner = QWidget()
        self.inner.setObjectName("home")
        self.inner.setStyleSheet("#home { background: #f2f2f2; } QLabel { color: #000; }")
        self.setWidget(self.inner)
        lay = QVBoxLayout(self.inner)
        lay.setContentsMargins(60, 36, 60, 18)
        lay.setSpacing(20)
        self.title = QLabel("Recently Read")
        f = self.title.font()
        f.setPointSize(18)
        self.title.setFont(f)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(28)
        self.grid.setVerticalSpacing(24)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.open_link = QLabel('<a href="open" style="color:#0000cc">Open a document…</a>')
        self.toggle_link = QLabel()
        self.toggle_link.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.open_link.linkActivated.connect(lambda _=None: self.open_dialog.emit())
        self.toggle_link.linkActivated.connect(lambda _=None: self._toggle())
        lay.addWidget(self.title)
        lay.addWidget(self.grid_host)
        lay.addWidget(self.open_link)
        lay.addStretch(1)
        lay.addWidget(self.toggle_link)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._next_thumb)

    def set_dark(self, dark):
        self.dark = dark
        self.inner.setStyleSheet(
            "#home { background: #2b2b2e; } QLabel { color: #dddddd; }" if dark
            else "#home { background: #f2f2f2; } QLabel { color: #000; }")
        link = "#7fb2ff" if dark else "#0000cc"
        self.open_link.setText('<a href="open" style="color:%s">Open a document…</a>' % link)
        self._paths = None
        for c in self.cards:
            c.set_dark(dark)
        if self.isVisible():
            self.refresh()

    def _toggle(self):
        self.store.hide = not self.store.hide
        self._paths = None
        self.refresh()

    def refresh(self):
        hide = self.store.hide
        paths = [] if hide else self.store.top(self.MAX)
        mode = self.store.setting("home_sort")
        what = "frequently read" if mode == "frequent" else "recently read"
        self.title.setText(what.title())
        key = (hide, mode, tuple((p, self.store.is_pinned(p), os.path.isfile(p)) for p in paths))
        if key == self._paths:
            return
        self._paths = key
        for c in self.cards:
            c.setParent(None)
            c.deleteLater()
        self.cards = []
        for pth in paths:
            c = Card(pth, self.store.is_pinned(pth))
            c.set_missing(not os.path.isfile(pth))
            c.set_dark(self.dark)
            c.pin_toggled.connect(lambda pth=pth: self._toggle_pin(pth))
            c.clicked.connect(lambda pth=pth: self.open_path.emit(pth))
            c.remove_requested.connect(lambda pth=pth: self._remove(pth))
            self.cards.append(c)
        self.title.setVisible(bool(paths))
        self.grid_host.setVisible(bool(paths))
        have_any = bool(self.store.data["docs"])
        self.toggle_link.setVisible(have_any)
        self.toggle_link.setText('<a href="t" style="color:%s">%s</a>' % (
            "#7fb2ff" if self.dark else "#0000cc",
            "Show " + what if hide else "Hide " + what))
        self._cols = 0
        self._relayout()
        self._queue = list(self.cards)
        self._timer.start()

    def _toggle_pin(self, path):
        self.store.set_pinned(path, not self.store.is_pinned(path))
        self._paths = None
        self.refresh()

    def _remove(self, path):
        self.store.remove(path)
        self._paths = None
        self.refresh()

    def _relayout(self):
        cols = max(1, (self.viewport().width() - 120) // (Card.W + 2 + 28))
        if cols == self._cols:
            return
        self._cols = cols
        for c in self.cards:
            self.grid.removeWidget(c)
        for i, c in enumerate(self.cards):
            self.grid.addWidget(c, i // cols, i % cols)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._relayout()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.refresh()
        if self._queue:
            self._timer.start()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self._timer.stop()

    def _next_thumb(self):
        if not self._queue:
            return
        card = self._queue.pop(0)
        try:
            card.set_thumb(self._thumb_for(card.path))
        except RuntimeError:           # card was deleted meanwhile
            pass
        if self._queue:
            self._timer.start()

    def _thumb_for(self, path):
        try:
            cache = self.store.thumb_path(path)
        except OSError:
            return None
        if os.path.isfile(cache):
            pm = QPixmap(cache)
            if not pm.isNull():
                return pm
        img = self._render(path)
        if img is None:
            return None
        try:
            os.makedirs(self.store.thumb_dir, exist_ok=True)
            img.save(cache, "PNG")
        except Exception:
            pass
        return QPixmap.fromImage(img)

    def _render(self, path):
        """First page, scaled to the card width and cropped to the card height."""
        try:
            doc = pymupdf.open(path)
            try:
                if doc.needs_pass or doc.page_count == 0:
                    return None
                page = doc[0]
                z = Card.W / max(page.rect.width, 1)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
                src = QImage(pix.samples, pix.width, pix.height, pix.stride,
                             QImage.Format.Format_RGB888).copy()
            finally:
                doc.close()
        except Exception:
            return None
        out = QImage(Card.W, Card.H, QImage.Format.Format_RGB32)
        out.fill(QColor("white"))
        p = QPainter(out)
        p.drawImage(0, 0, src, 0, 0, Card.W, min(src.height(), Card.H))
        p.end()
        return out


class AskBox(QMessageBox):
    """Yes/No message box where Esc or the window's close button simply cancels."""

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Escape:
            self.done(0)
        else:
            super().keyPressEvent(ev)

    def closeEvent(self, ev):
        ev.accept()
        self.done(0)


class FindEdit(QLineEdit):
    escape = pyqtSignal()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Escape:
            self.escape.emit()
        else:
            super().keyPressEvent(ev)


# ============================================================ colour picker
class CmykPicker(QDialog):
    """Small colour chooser that only knows CMYK: 28 ready colours (one click) or C, M, Y, K numbers."""
    HUES = ((100, 0, 0, 0), (0, 100, 0, 0), (0, 0, 100, 0), (0, 100, 100, 0),
            (100, 0, 100, 0), (100, 100, 0, 0), (0, 0, 0, 100))
    TINTS = (100, 75, 50, 25)

    def __init__(self, parent, current, allow_none=False, title="Colour"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.value = tuple(current) if current is not None else None
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        grid.setSpacing(4)
        for r, f in enumerate(self.TINTS):
            for c, hue in enumerate(self.HUES):
                col = tuple(int(round(v * f / 100.0)) for v in hue)
                b = QToolButton()
                b.setFixedSize(36, 26)
                b.setIcon(QIcon(swatch_pixmap(col, 30, 20)))
                b.setIconSize(QSize(30, 20))
                b.clicked.connect(lambda checked=False, col=col: self._choose(col))
                grid.addWidget(b, r, c)
        lay.addLayout(grid)
        row = QHBoxLayout()
        self.spins = []
        for name in "CMYK":
            row.addWidget(QLabel(name))
            s = QSpinBox()
            s.setRange(0, 100)
            s.setSuffix(" %")
            s.valueChanged.connect(self._spin_changed)
            row.addWidget(s)
            self.spins.append(s)
        self.preview = QLabel()
        self.preview.setFixedSize(54, 26)
        row.addWidget(self.preview)
        lay.addLayout(row)
        if allow_none:
            nb = QPushButton("None (transparent)")
            nb.clicked.connect(self._choose_none)
            lay.addWidget(nb)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._load(self.value)

    def _load(self, col):
        for s, v in zip(self.spins, col if col is not None else (0, 0, 0, 0)):
            s.blockSignals(True)
            s.setValue(int(v))
            s.blockSignals(False)
        self.preview.setPixmap(swatch_pixmap(col, 54, 26))

    def _choose(self, col):
        self.value = tuple(col)
        self.accept()

    def _choose_none(self):
        self.value = None
        self.accept()

    def _spin_changed(self):
        self.value = tuple(s.value() for s in self.spins)
        self.preview.setPixmap(swatch_pixmap(self.value, 54, 26))


# Appearance streams turn inside their rectangle with /Matrix (PDF coordinates, y up): clockwise 0 / 90 / 180 / 270.
TB_MATRIX = {0: "1 0 0 1 0 0", 90: "0 -1 1 0 0 0", 180: "-1 0 0 -1 0 0", 270: "0 1 -1 0 0 0"}


def native_words(page):
    """Words of a page in unrotated page points (the space annotations use), also for a rotated page."""
    if page.rotation == 0:
        return page.get_text("words")
    tp = pymupdf.TextPage(page._get_textpage(None, flags=pymupdf.TEXTFLAGS_WORDS, matrix=page.derotation_matrix))
    return tp.extractWORDS()


def native_search(page, text):
    """Hits of `text` as unrotated page rectangles, also for a rotated page."""
    if page.rotation == 0:
        return page.search_for(text)
    tp = pymupdf.TextPage(page._get_textpage(None, flags=pymupdf.TEXTFLAGS_SEARCH, matrix=page.derotation_matrix))
    return [q.rect for q in tp.search(text)]


class _Draggable:
    """Press and release = open the tab; press, hold and move = drag it (reorder / new window)."""
    _press = None
    _dragging = False

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self._press, self._dragging = QCursor.pos(), False

    def mouseMoveEvent(self, ev):
        if self._press is None:
            return
        if not self._dragging:
            if (QCursor.pos() - self._press).manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
            self._popup.drag_start(self)
        self._popup.drag_move()

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        self._press = None
        if self._dragging:
            self._dragging = False
            self._popup.drag_end(self._index)
        elif self.rect().contains(ev_pos(ev)):
            self._popup.pick(self._index)


class _TabCard(_Draggable, QWidget):
    """One thumbnail of the Tabs list: the page that tab is showing now, with its number and name."""

    def __init__(self, popup, index, text, tip, pm, width, height, current):
        super().__init__()
        self.setObjectName("tabrow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("cur", bool(current))
        self.setToolTip(tip)
        self._popup, self._index = popup, index
        self.setFixedSize(width, height)
        pic = QLabel(self)
        pic.setGeometry(6, 6, width - 12, height - 34)
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if pm is None:
            pic.setText("No page")
        else:
            pic.setPixmap(pm)
        lbl = QLabel(self)
        lbl.setGeometry(6, height - 26, width - 12, 20)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setText(lbl.fontMetrics().elidedText("%d  %s" % (index + 1, text), Qt.TextElideMode.ElideMiddle,
                                                 width - 16))
        for w in (pic, lbl):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        x = QToolButton(self)
        x.setObjectName("tabx")
        x.setText("\u2715")
        x.setGeometry(width - 26, 4, 22, 22)
        x.setCursor(Qt.CursorShape.ArrowCursor)
        x.setToolTip("Close this tab")
        x.clicked.connect(lambda checked=False: popup.close_index(index))


class _TabRow(_Draggable, QWidget):
    """One line of the Tabs list: a close button on the left, then the tab's number and name."""

    def __init__(self, popup, index, text, tip, width, current):
        super().__init__()
        self.setObjectName("tabrow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("cur", bool(current))
        self.setToolTip(tip)
        self._popup, self._index = popup, index
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 1, 6, 1)
        lay.setSpacing(6)
        x = QToolButton()
        x.setObjectName("tabx")
        x.setText("\u2715")
        x.setAutoRaise(True)
        x.setFixedSize(20, 20)
        x.setCursor(Qt.CursorShape.ArrowCursor)
        x.setToolTip("Close this tab")
        x.clicked.connect(lambda checked=False: popup.close_index(index))
        lbl = QLabel()
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        f = lbl.font()
        f.setBold(bool(current))
        lbl.setFont(f)
        lbl.setText(QFontMetrics(f).elidedText("%d  %s" % (index + 1, text), Qt.TextElideMode.ElideMiddle,
                                               max(60, width - 44)))
        lay.addWidget(x)
        lay.addWidget(lbl, 1)
        self._kids = (x, lbl)
        self.setFixedSize(width, 24)

    def _hot(self, on):
        self.setProperty("hot", bool(on))
        for w in (self,) + self._kids:
            w.style().unpolish(w)
            w.style().polish(w)

    def enterEvent(self, ev):
        self._hot(True)
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self._hot(False)
        super().leaveEvent(ev)


class TabsPopup(QFrame):
    """The 'Tabs' list: 60 tabs per page in three columns, a close button on every line, and a strip
    at the bottom - Previous page / Close all / Next page and 'page n/N'. The mouse wheel turns pages."""
    COLS, PER_COL = 3, 20
    PER_PAGE = COLS * PER_COL

    def __init__(self, win):
        super().__init__(win, Qt.WindowType.Popup)
        self.win = win
        self.page = 0
        self._wheel = 0
        self._anchor = None
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setAutoFillBackground(True)
        self.setStyleSheet(
            "#tabrow[cur=\"true\"] { background: rgba(127,127,127,50); }"
            "#tabrow[hot=\"true\"] { background: palette(highlight); }"
            "#tabrow[hot=\"true\"] QLabel { color: palette(highlighted-text); }"
            "#tabrow[hot=\"true\"] #tabx { color: palette(highlighted-text); }"
            "#tabx { border: none; border-radius: 3px; }"
            "#tabx:hover { background: #d9534f; color: white; }"
            "QPushButton { border: none; padding: 5px 12px; border-radius: 3px; }"
            "QPushButton:hover:enabled { background: rgba(127,127,127,70); }"
            "QPushButton:disabled { color: palette(mid); }"
            "#closeall { color: #d9534f; }")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        outer.setSpacing(4)
        self.host = QWidget()
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(0)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        outer.addWidget(self.host)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        outer.addWidget(line)
        foot = QHBoxLayout()
        foot.setContentsMargins(4, 0, 4, 0)
        self.prev_btn = QPushButton("\u2190  Previous page")
        self.all_btn = QPushButton("\u2715  Close all")
        self.all_btn.setObjectName("closeall")
        self.next_btn = QPushButton("Next page  \u2192")
        self.page_lbl = QLabel()
        for b in (self.prev_btn, self.all_btn, self.next_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.prev_btn.clicked.connect(lambda checked=False: self.turn(-1))
        self.next_btn.clicked.connect(lambda checked=False: self.turn(1))
        self.all_btn.clicked.connect(lambda checked=False: self.close_all())
        foot.addWidget(self.prev_btn)
        foot.addStretch(1)
        foot.addWidget(self.all_btn)
        foot.addStretch(1)
        foot.addWidget(self.next_btn)
        foot.addStretch(2)
        foot.addWidget(self.page_lbl)
        outer.addLayout(foot)

    def _screen_geo(self, widget):
        try:
            return widget.screen().availableGeometry()
        except Exception:
            return QApplication.primaryScreen().availableGeometry()

    def open_at(self, button):
        self.thumbs = self.win.recent.setting("tab_view") == "thumbs"
        self.PER_COL = 3 if self.thumbs else 20
        self.PER_PAGE = self.COLS * self.PER_COL
        self.page = max(0, self.win.tabs.currentIndex()) // self.PER_PAGE
        self._button = button
        self._rebuild()
        self._place()
        self.show()

    def _place(self):
        self.adjustSize()
        b = self._button
        geo = self._screen_geo(b)
        g = b.mapToGlobal(QPoint(b.width(), b.height()))
        x = max(geo.left(), min(g.x() - self.width(), geo.right() - self.width()))
        y = max(geo.top(), min(g.y(), geo.bottom() - self.height()))
        self.move(x, y)

    def _rebuild(self):
        tabs = self.win.tabs
        n = tabs.count()
        pages = max(1, -(-n // self.PER_PAGE))
        self.page = max(0, min(self.page, pages - 1))
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        geo = self._screen_geo(self._button)
        colw = max(220, min(380, (geo.width() - 80) // self.COLS))
        start = self.page * self.PER_PAGE
        end = min(n, start + self.PER_PAGE)
        cur = tabs.currentIndex()
        cols = max(1, min(self.COLS, -(-(end - start) // self.PER_COL)))
        if self.thumbs:
            cols = self.COLS
            cellh = max(150, min(300, (geo.height() - 110) // 3))
            colw = max(180, min(cellh * 4 // 5, (geo.width() - 60) // 3))
        elif cols == 1:
            colw = max(colw, 520)                       # one column fills the whole list
        for k, i in enumerate(range(start, end)):
            col, row = divmod(k, self.PER_COL)
            if self.thumbs:
                row, col = divmod(k, self.COLS)
            w = tabs.widget(i)
            tip = (getattr(w, "path", None) or "") if w is not None else ""
            if self.thumbs:
                cell = _TabCard(self, i, tabs.tabText(i), tip, self._snapshot(w, colw - 12, cellh - 34),
                                colw, cellh, i == cur)
            else:
                cell = _TabRow(self, i, tabs.tabText(i), tip, colw, i == cur)
            self.grid.addWidget(cell, row, col)
        for c in range(self.COLS):
            self.grid.setColumnMinimumWidth(c, colw if c < cols else 0)
        self.host.setFixedWidth(colw * cols)
        self.host.setMinimumHeight(cellh * 3 if self.thumbs else 0)
        self.prev_btn.setEnabled(self.page > 0)
        self.next_btn.setEnabled(self.page < pages - 1)
        self.page_lbl.setText("page %d/%d" % (self.page + 1, pages))

    def _snapshot(self, v, w, h):
        """The page tab `v` is showing right now, fitted into w x h (None for an empty tab)."""
        try:
            if v is None or v.doc is None:
                return None
            page = v.doc[v.current_page()]
            r = page.rect
            dpr = self.devicePixelRatioF()
            z = min(w / max(r.width, 1), h / max(r.height, 1)) * dpr
            pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            if v.invert:
                img.invertPixels()
            img.setDevicePixelRatio(dpr)
            return QPixmap.fromImage(img)
        except Exception:
            return None

    # ---- drag and drop
    _ghost = _mark = None

    def drag_start(self, item):
        self._ghost = QLabel(None, Qt.WindowType.ToolTip)
        self._ghost.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._ghost.setPixmap(item.grab())
        self._ghost.show()
        self._mark = QFrame(self)
        self._mark.setStyleSheet("background: palette(highlight);")

    def _target(self):
        """(cell under the mouse, True if the drop goes after it) - (None, False) if not on a cell."""
        pos = self.host.mapFromGlobal(QCursor.pos())
        for k in range(self.grid.count()):
            c = self.grid.itemAt(k).widget()
            if c.geometry().contains(pos):
                g = c.geometry()
                after = pos.x() > g.center().x() if self.thumbs else pos.y() > g.center().y()
                return c, after
        return None, False

    def drag_move(self):
        if self._ghost is None:
            return
        self._ghost.move(QCursor.pos() + QPoint(12, 12))
        c, after = self._target()
        if c is None:
            self._mark.hide()
            return
        g = c.geometry().translated(self.host.pos())
        if self.thumbs:
            self._mark.setGeometry(g.right() - 3 if after else g.left(), g.top(), 4, g.height())
        else:
            self._mark.setGeometry(g.left(), g.bottom() - 1 if after else g.top() - 1, g.width(), 3)
        self._mark.show()
        self._mark.raise_()

    def drag_end(self, src):
        c, after = self._target()
        outside = not self.rect().contains(self.mapFromGlobal(QCursor.pos()))
        where = QCursor.pos()
        for w in (self._ghost, self._mark):
            if w is not None:
                w.hide()
                w.deleteLater()
        self._ghost = self._mark = None
        if c is not None:
            dst = c._index + (1 if after else 0)
            if dst > src:
                dst -= 1
            if dst != src:
                self.win.tabs.tabBar().moveTab(src, dst)      # the main tab bar follows
                QTimer.singleShot(0, self._refresh)
        elif outside:
            self.hide()
            QTimer.singleShot(0, lambda: self.win.detach_tab(src, where))

    def turn(self, d):
        if self._ghost is not None:
            return                                  # not while a tab is being dragged
        pages = max(1, -(-self.win.tabs.count() // self.PER_PAGE))
        new = max(0, min(pages - 1, self.page + d))
        if new != self.page:
            self.page = new
            self._rebuild()
            self._place()

    def wheelEvent(self, ev):
        self._wheel += ev.angleDelta().y()
        while abs(self._wheel) >= 120:            # one notch of the wheel = one page
            self.turn(-1 if self._wheel > 0 else 1)
            self._wheel += -120 if self._wheel > 0 else 120
        ev.accept()

    def pick(self, i):
        self.hide()
        self.win.tabs.setCurrentIndex(i)

    def close_index(self, i):
        self.win.close_tab(i)
        self._refresh()                            # the list stays open and shows what is left
        QTimer.singleShot(0, self._refresh_if_hidden)   # closing the open tab moves the focus and can hide it

    def _refresh(self):
        self._rebuild()
        self._place()
        self.show()

    def _refresh_if_hidden(self):
        if not self.isVisible() and self.win.tabs.count():
            self._refresh()

    def close_all(self):
        n = self.win.tabs.count()
        self.hide()
        ans = QMessageBox.question(
            self.win, "Close all tabs",
            "Close all %d tabs?\n\nA document with unsaved changes will ask you first." % n,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if ans == QMessageBox.StandardButton.Yes:
            self.win.close_all_tabs()


class MainWindow(QMainWindow):
    instances = []                 # every open window (window mode opens each PDF in its own)
    _orig_style = None             # the desktop's own style / palette, kept for leaving dark mode
    _orig_palette = None

    def __init__(self):
        super().__init__()
        MainWindow.instances.append(self)
        self.tool = "hand"
        if MainWindow._orig_style is None:
            MainWindow._orig_style = QApplication.style().objectName()
            MainWindow._orig_palette = QPalette(QApplication.palette())
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.tabBar().installEventFilter(self)          # middle button on a tab closes it
        self.tabs.currentChanged.connect(self._tab_changed)
        self.setCentralWidget(self.tabs)
        self.store = BookmarkStore.shared()
        self.recent = RecentStore.shared()
        self.sidebar = Sidebar(self.store)
        self.docks = {}
        for key, title, widget in (("outline", "Outline", self.sidebar.tree),
                                   ("thumbs", "Thumbnails", self.sidebar.thumbs),
                                   ("marks", "Bookmarks", self.sidebar.marks)):
            d = Dock(title, self)
            d.setWidget(widget)
            d.setObjectName("dock_" + key)
            d.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable
                          | QDockWidget.DockWidgetFeature.DockWidgetMovable)
            d.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
            d.setMinimumWidth(200)
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, d)
            self.docks[key] = d
        self.tabifyDockWidget(self.docks["outline"], self.docks["thumbs"])
        self.tabifyDockWidget(self.docks["thumbs"], self.docks["marks"])
        self.docks["outline"].raise_()
        self.setTabPosition(Qt.DockWidgetArea.LeftDockWidgetArea, QTabWidget.TabPosition.North)
        self.setTabPosition(Qt.DockWidgetArea.RightDockWidgetArea, QTabWidget.TabPosition.North)
        self._side_key = None
        self._applying_w = False
        self._side_base = None
        self._side_timer = QTimer(self)
        self._side_timer.setSingleShot(True)
        self._side_timer.setInterval(400)
        self._side_timer.timeout.connect(self._side_resized)
        for d in self.docks.values():
            d.resized.connect(lambda: self._side_timer.start())
        self._open_panels = {}
        self._find_was_visible = False
        self.setAcceptDrops(True)
        self.resize(1100, 850)
        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self.sidebar.mark_thumbs = self.recent.setting("mark_thumbs")
        self.new_tab()
        # window mode: one PDF per window, so no tab bar / Tabs button (decided when the window is created)
        self._tabs_chrome = self.recent.setting("open_mode") == "tabs"
        self._apply_tab_chrome()
        if self.recent.setting("dark"):
            self.apply_theme()
            # the first time the window is on screen the ribbon would still show its light colours:
            # apply the theme once more as soon as the window exists
            QTimer.singleShot(0, self.apply_theme)

    # ------------------------------------------------------------- actions
    def _act(self, text, keys=None, slot=None, checkable=False):
        a = QAction(text, self)
        if keys:
            a.setShortcuts([QKeySequence(k) for k in keys])
        a.setCheckable(checkable)
        if slot:
            a.triggered.connect(slot)
        self.addAction(a)
        return a

    def view(self):
        return self.tabs.currentWidget()

    def _build_actions(self):
        v = self.view
        self.a_open = self._act("Open…", ["Ctrl+O"], lambda: self.open_dialog())
        self.a_save = self._act("Save", ["Ctrl+S"], lambda: self.save())
        self.a_saveas = self._act("Save as…", ["Ctrl+Shift+S"], lambda: self.save_as())
        self.a_reload = self._act("Refresh", ["Ctrl+R", "F5"], lambda: self.reload())
        self.a_closetab = self._act("Close tab", ["Ctrl+W"], lambda: self._close_current())
        self.a_next = self._act("Next tab", ["Ctrl+Tab", "Ctrl+PgDown"], lambda: self._step_tab(1))
        self.a_prev = self._act("Previous tab", ["Ctrl+Shift+Tab", "Ctrl+PgUp"], lambda: self._step_tab(-1))
        self.a_quit = self._act("Quit", ["Ctrl+Q"], lambda: self.quit_all())
        self.a_goto = self._act("Go to page…", ["Ctrl+G"], lambda: self.goto_dialog())
        self.a_copy = self._act("Copy text", ["Ctrl+C"], lambda: v().copy_selection())
        self.a_w = self._act("Fit width", ["Ctrl+3"], lambda: v().fit_width())
        self.a_p = self._act("Fit page", ["Ctrl+2"], lambda: v().fit_page())
        self.a_100 = self._act("Actual size", ["Ctrl+1"], lambda: v().actual_size())
        self.a_zi = self._act("Zoom in", ["Ctrl+=", "Ctrl++"], lambda: v().zoom_by(1.2))
        self.a_zo = self._act("Zoom out", ["Ctrl+-"], lambda: v().zoom_by(1 / 1.2))
        self.a_rotl = self._act("Rotate left", ["Ctrl+Shift+-"], lambda: self._rotate_current(-90))
        self.a_rotr = self._act("Rotate right", ["Ctrl+Shift++", "Ctrl+Shift+="], lambda: self._rotate_current(90))
        self.a_fs = self._act("Fullscreen", ["F11"], lambda: self.toggle_fullscreen())
        self.panel_actions = {}
        for key, label, sc in (("outline", "Outline", "F6"), ("thumbs", "Thumbnails", "F7"),
                               ("marks", "Bookmarks", "F8")):
            a = self._act(label, [sc], lambda checked=False, k=key: self._set_panel(k, checked), True)
            a.setChecked(True)
            self.panel_actions[key] = a
            self.docks[key].closed.connect(lambda k=key: self._panel_closed(k))
        self.a_print = self._act("Print…", ["Ctrl+P"], lambda: self.print_document())
        self.a_print.setEnabled(QPrinter is not None)
        self.a_refresh = self._act("Refresh", None, lambda: self.reload())
        self.a_refresh.setToolTip("Reload the file from disk (Ctrl+R)")
        self.a_home = self._act("Home", None, lambda: self.go_home())
        self.a_home.setToolTip("Start page (Home overview)")
        self.a_find_btn = QAction("Find", self)             # the ribbon button (Ctrl+F stays on the menu action)
        self.a_find_btn.setToolTip("Find text (Ctrl+F)")
        self.a_find_btn.triggered.connect(lambda checked=False: self.show_find())
        self.a_prevpage = self._act("\u2190", None, lambda: self.view().goto_row_offset(-1))
        self.a_prevpage.setToolTip("Previous page")
        self.a_nextpage = self._act("\u2192", None, lambda: self.view().goto_row_offset(1))
        self.a_nextpage.setToolTip("Next page")
        self.a_zin = self._act("+", None, lambda: self.view().zoom_by(1.25))
        self.a_zin.setToolTip("Zoom in")
        self.a_zout = self._act("\u2212", None, lambda: self.view().zoom_by(1 / 1.25))
        self.a_zout.setToolTip("Zoom out")
        self.a_rotl_btn = self._act("\u21ba", None, lambda: self._rotate_current(-90))     # anticlockwise arrow
        self.a_rotl_btn.setToolTip("Rotate this page left (Ctrl+Shift+\u2212)")
        self.a_rotr_btn = self._act("\u21bb", None, lambda: self._rotate_current(90))      # clockwise arrow
        self.a_rotr_btn.setToolTip("Rotate this page right (Ctrl+Shift++)")
        self.a_undo = self._act("Undo", ["Ctrl+Z"], lambda: self._undo_redo(-1))
        self.a_redo = self._act("Redo", ["Ctrl+Y", "Ctrl+Shift+Z"], lambda: self._undo_redo(1))
        self.a_undo.setEnabled(False)
        self.a_redo.setEnabled(False)
        self.a_undo_btn = QAction("Undo", self)            # the ribbon button (fixed text; Ctrl+Z stays on the menu action)
        self.a_undo_btn.triggered.connect(lambda checked=False: self._undo_redo(-1))
        self.a_undo_btn.setEnabled(False)
        self.a_find = self._act("Find…", ["Ctrl+F"], lambda: self.show_find())
        self.a_findnext = self._act("Find next", ["F3"], lambda: self.find_step(1))
        self.a_findprev = self._act("Find previous", ["Shift+F3"], lambda: self.find_step(-1))
        self.a_findclose = self._act("✕ Close", None, lambda: self.close_find())
        self.a_back = self._act("Go back", ["Alt+Left"], lambda: self.view().nav_back())
        self.a_zoomspeed = self._act("Zoom speed…", None, lambda: self.zoom_speed_dialog())
        self.a_about = self._act("About", None, lambda: self.about_dialog())
        self.a_colors = self._act("Colors…", None, lambda: self.colors_dialog())
        self.home_group = QActionGroup(self)
        self.home_actions = {}
        for key, label in (("frequent", "Frequently read"), ("recent", "Recent read")):
            a = self._act(label, None, lambda checked=False, k=key: self._set_home_sort(k), True)
            self.home_group.addAction(a)
            self.home_actions[key] = a
        self.home_actions[self.recent.setting("home_sort")].setChecked(True)
        # ---- Settings
        R = self.recent
        self.a_dark = self._act("Dark mode", None, lambda checked=False: self._set_dark(checked), True)
        self.a_dark.setChecked(R.setting("dark"))
        self.a_invert = self._act("Invert color", None, lambda checked=False: self._set_invert(checked), True)
        self.a_invert.setChecked(R.setting("invert"))
        self.a_smooth = self._act("Smooth scrolling", None,
                                  lambda checked=False: self._set_smooth(checked), True)
        self.a_smooth.setChecked(R.setting("smooth_scroll"))
        self.a_markthumbs = self._act("Show bookmarks with thumbnails", None,
                                      lambda checked=False: self._set_mark_thumbs(checked), True)
        self.a_markthumbs.setChecked(R.setting("mark_thumbs"))
        self.hl_group = QActionGroup(self)
        self.hl_actions = {}
        for key, label in (("rect", "Highlight with selection (draw a rectangle)"),
                           ("text", "Highlight with select text"),
                           ("auto", "Automatic (text where there is text, rectangle on images / figures)")):
            a = self._act(label, None, lambda checked=False, k=key: self._set_hl_mode(k), True)
            self.hl_group.addAction(a)
            self.hl_actions[key] = a
        self.hl_actions[R.setting("hl_mode")].setChecked(True)
        self.open_group = QActionGroup(self)
        self.open_actions = {}
        for key, label in (("tabs", "Tab mode: open new PDFs in tabs"),
                           ("window", "Window mode: open each PDF in its own window")):
            a = self._act(label, None, lambda checked=False, k=key: self._set_open_mode(k), True)
            self.open_group.addAction(a)
            self.open_actions[key] = a
        self.open_actions[R.setting("open_mode")].setChecked(True)
        self.session_group = QActionGroup(self)
        self.session_actions = {}
        for key, label in (("new", "Start new session"), ("restore", "Restore previous session"),
                           ("ask", "Ask every time upon opening")):
            a = self._act(label, None, lambda checked=False, k=key: self.recent.set_setting("session_mode", k), True)
            self.session_group.addAction(a)
            self.session_actions[key] = a
        self.session_actions[R.setting("session_mode")].setChecked(True)
        self.a_bookmark = self._act("Add bookmark…", ["Ctrl+D"], lambda: self._add_bookmark())
        self.mode_group = QActionGroup(self)
        self.mode_actions = {}
        for key, label, sc in (("single", "Single page", "Ctrl+6"), ("facing", "Facing (two pages)", "Ctrl+7"),
                               ("book", "Book view", "Ctrl+8")):
            a = self._act(label, [sc], lambda checked=False, k=key: self.set_mode(k), True)
            self.mode_group.addAction(a)
            self.mode_actions[key] = a
        self.mode_actions["single"].setChecked(True)
        self.tool_group = QActionGroup(self)
        self.tool_actions = {}
        for key, label, sc in TOOLS:
            a = self._act(label, [sc], lambda checked=False, k=key: self.set_tool(k), True)
            self.tool_group.addAction(a)
            self.tool_actions[key] = a
        self.tool_actions["hand"].setChecked(True)

    def _build_menus(self):
        mb = self.main_menu = QMenu(self)              # opened by the Menu button on the ribbon
        m = mb.addMenu("&File")
        m.addAction(self.a_open)
        self.recent_menu = m.addMenu("Open &Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        for a in (self.a_save, self.a_saveas, self.a_print, self.a_reload, self.a_closetab):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.a_quit)
        m = mb.addMenu("&View")
        for a in self.mode_actions.values():
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_w, self.a_p, self.a_100, self.a_zi, self.a_zo, self.a_rotl, self.a_rotr, self.a_goto,
                  self.a_back, self.a_bookmark, self.a_fs):
            m.addAction(a)
        m.addSeparator()
        for a in self.panel_actions.values():
            m.addAction(a)
        m = mb.addMenu("&Edit")
        m.aboutToShow.connect(self._sync_color_checks)       # the right-click menu / other windows may have changed them
        m.addAction(self.a_undo)
        m.addAction(self.a_redo)
        self.remove_sep = m.addSeparator()
        self.remove_actions = {}
        for kind in MARKUP:                      # only shown when the selected text is marked (as in the right-click menu)
            a = self._act("Remove %s from selection" % MARKUP_LABELS[kind], None,
                          lambda checked=False, k=kind: self._remove_markup(k))
            a.setVisible(False)
            m.addAction(a)
            self.remove_actions[kind] = a
        self.remove_sep.setVisible(False)
        m.aboutToShow.connect(self._sync_remove_actions)
        m.addSeparator()
        self.color_actions = {}
        for kind in COLOR_KINDS:
            sub = m.addMenu(KIND_LABELS[kind])
            items = []
            for slot in range(SLOTS):                  # only a colour swatch, no name
                items.append(swatch_action(sub, TB_WHITE, lambda k=kind, s=slot: self._set_kind_slot(k, s)))
            self.color_actions[kind] = items
        m.addAction(self.tool_actions["note"])
        m.addAction(self.tool_actions["textbox"])
        m.addSeparator()
        for a in (self.a_find, self.a_findnext, self.a_findprev):
            m.addAction(a)
        self._sync_color_checks()
        self.settings_menu = m = mb.addMenu("&Settings")
        m.aboutToShow.connect(self._sync_settings_checks)     # other windows may have changed them
        sub = m.addMenu("Opening PDFs")
        for a in self.open_actions.values():
            sub.addAction(a)
        sub = m.addMenu("Session")
        for a in self.session_actions.values():
            sub.addAction(a)
        sub = m.addMenu("Tab view")
        group = QActionGroup(self)
        self.tabview_actions = {}
        for key, label in (("list", "List view"), ("thumbs", "Dynamic thumbnail view")):
            a = self._act(label, None, lambda checked=False, k=key: self.recent.set_setting("tab_view", k), True)
            group.addAction(a)
            sub.addAction(a)
            self.tabview_actions[key] = a
        self.tabview_actions[self.recent.setting("tab_view")].setChecked(True)
        m.addAction(self.a_colors)
        m.addSeparator()
        m.addAction(self.a_zoomspeed)
        m.addSeparator()
        m.addAction(self.a_dark)
        m.addAction(self.a_invert)
        m.addAction(self.a_smooth)
        m.addAction(self.a_markthumbs)
        m.addSeparator()
        sub = m.addMenu("Highlight")
        for a in self.hl_actions.values():
            sub.addAction(a)
        sub = m.addMenu("Home overview")
        for a in self.home_actions.values():
            sub.addAction(a)
        m.addSeparator()
        m.addAction(self.a_about)

    def _build_toolbar(self):
        self.toolbar = QToolBar("Tools")
        self.toolbar.setMovable(False)
        self.toolbar.setStyleSheet("QToolButton { padding: 2px 2px; } QToolBar { spacing: 0px; }")
        f = QFont(self.toolbar.font())
        if f.pointSizeF() > 8.5:
            f.setPointSizeF(f.pointSizeF() - 1)
        self.toolbar.setFont(f)
        self.menu_button = QToolButton()
        self.menu_button.setText("Menu \u2002\u25be")
        self.menu_button.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0px; }")
        self.menu_button.setToolTip("File, View, Edit, Settings")
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setMenu(self.main_menu)
        self.toolbar.addWidget(self.menu_button)
        self.toolbar.addAction(self.a_refresh)
        self.toolbar.addAction(self.a_save)
        self.toolbar.addAction(self.a_home)
        self.toolbar.addAction(self.a_find_btn)
        self.toolbar.addSeparator()
        full = {"select": "Select text (T)", "textbox": "Text box (X)"}
        for key, a in self.tool_actions.items():
            a.setToolTip(full.get(key, a.text()))
            self.toolbar.addAction(a)
            if key == "select":
                self.toolbar.addAction(self.a_undo_btn)
        self.toolbar.addSeparator()
        self._build_nav_widgets(self.toolbar)           # page box, zoom box
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.toolbar.addWidget(spacer)                      # pushes the Tabs button to the right edge
        self.tabs_button = QToolButton()
        self.tabs_button.setText("Tabs \u2002\u25be")
        self.tabs_button.setToolTip("All open tabs")
        self.tabs_popup = TabsPopup(self)
        self.tabs_button.clicked.connect(lambda checked=False: self.tabs_popup.open_at(self.tabs_button))
        self.tabs_button_action = self.toolbar.addWidget(self.tabs_button)
        self.addToolBar(self.toolbar)
        self._build_findbar()
        self._pos_timer = QTimer(self)
        self._pos_timer.setInterval(30000)
        self._pos_timer.timeout.connect(lambda: [self._remember_pos(self.tabs.widget(i)) for i in range(self.tabs.count())])
        self._pos_timer.start()

    ZOOM_PRESETS = ("25 %", "50 %", "75 %", "100 %", "125 %", "150 %", "200 %", "300 %", "400 %", "800 %",
                    "Fit width", "Fit page")

    def _build_nav_widgets(self, tb):
        """Page box ("22 / 100" + arrows) and zoom box (+ / -) on the main ribbon `tb`."""
        self.page_edit = QLineEdit()
        self.page_edit.setFixedWidth(46)
        self.page_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.page_edit.setValidator(QIntValidator(1, 999999, self))
        self.page_edit.setToolTip("Page number (type a number and press Enter)")
        self.page_edit.returnPressed.connect(self._goto_page_box)
        self.page_total = QLabel(" / 0  ")
        tb.addWidget(self.page_edit)
        tb.addWidget(self.page_total)
        tb.addAction(self.a_prevpage)
        tb.addAction(self.a_nextpage)
        tb.addSeparator()
        self.zoom_combo = QComboBox()
        self.zoom_combo.setEditable(True)
        self.zoom_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.zoom_combo.setFixedWidth(88)
        self.zoom_combo.addItems(self.ZOOM_PRESETS)
        self.zoom_combo.setToolTip("Zoom (choose, or type a percentage and press Enter)")
        self.zoom_combo.activated.connect(lambda idx: self._apply_zoom_text(self.zoom_combo.itemText(idx)))
        self.zoom_combo.lineEdit().returnPressed.connect(
            lambda: self._apply_zoom_text(self.zoom_combo.lineEdit().text()))
        tb.addWidget(self.zoom_combo)
        # separators on both sides keep + / - one group of their own (themes such as Kvantum join
        # neighbouring buttons into one shape)
        tb.addSeparator()
        tb.addAction(self.a_zin)
        tb.addAction(self.a_zout)
        tb.addSeparator()
        tb.addAction(self.a_rotl_btn)
        tb.addAction(self.a_rotr_btn)
        self._even_nav_buttons()

    def _even_nav_buttons(self):
        """Give + and \u2212 exactly the size of the rotate buttons. The two signs differ in size, so the
        buttons sat a little apart in height, and Kvantum then does not join them into one group."""
        acts = (self.a_zin, self.a_zout, self.a_rotl_btn, self.a_rotr_btn)
        btns = [self.toolbar.widgetForAction(a) for a in acts]
        for b in btns:                       # forget the old size first (theme or font changed)
            b.setMinimumSize(0, 0)
            b.setMaximumSize(16777215, 16777215)
            b.ensurePolished()
        w = max(b.sizeHint().width() for b in btns)
        h = max(b.sizeHint().height() for b in btns)
        for b in btns:
            b.setFixedSize(w, h)

    def _goto_page_box(self):
        v = self.view()
        txt = self.page_edit.text().strip()
        if v is not None and v.doc is not None and txt.isdigit():
            v.jump_to(max(1, min(int(txt), v.page_count)) - 1)
            v.setFocus()

    def _apply_zoom_text(self, text):
        v = self.view()
        if v is None or v.doc is None:
            return
        t = text.strip().lower()
        if t.startswith("fit w"):
            v.fit_width()
        elif t.startswith("fit p"):
            v.fit_page()
        else:
            digits = re.sub(r"[^0-9.]", "", t)
            if digits:
                try:
                    v.set_zoom(BASE * max(5.0, min(float(digits), 6400.0)) / 100.0)
                except ValueError:
                    pass
        v.setFocus()

    def _sync_nav(self, v):
        """Refresh the page box and zoom box of the second ribbon from view `v`."""
        has = v is not None and v.doc is not None
        for w_ in (self.page_edit, self.zoom_combo):
            w_.setEnabled(has)
        for a in (self.a_prevpage, self.a_nextpage, self.a_zin, self.a_zout, self.a_rotl_btn, self.a_rotr_btn,
                  self.a_refresh):
            a.setEnabled(has)
        if not has:
            self.page_edit.clear()
            self.page_total.setText(" / 0  ")
            self.zoom_combo.setEditText("")
            return
        self.page_total.setText(" / %d  " % v.page_count)
        if not self.page_edit.hasFocus():
            self.page_edit.setText(str(v.current_page() + 1))
        if not self.zoom_combo.lineEdit().hasFocus():
            self.zoom_combo.setEditText("%.0f %%" % (v.zoom / BASE * 100))

    # ------------------------------------------------------------------ print
    def print_document(self):
        v = self.view()
        if QPrinter is None or v is None or v.doc is None:
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setFromTo(1, v.page_count)
        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle("Print")
        dlg.setMinMax(1, v.page_count)
        dlg.setOption(QAbstractPrintDialog.PrintDialogOption.PrintCurrentPage, True)
        if not run_exec(dlg):
            return
        rng = printer.printRange()
        R = QAbstractPrintDialog.PrintRange
        if rng == R.PageRange:
            first, last = printer.fromPage(), printer.toPage()
            pages = list(range(max(1, first) - 1, min(v.page_count, last or v.page_count)))
        elif rng == R.CurrentPage:
            pages = [v.current_page()]
        else:
            pages = list(range(v.page_count))
        self.print_pages(printer, v, pages)

    def print_pages(self, printer, v, pages):
        """Paint the given pages (0-based) of v, with all annotations, onto `printer`."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        painter = QPainter()
        try:
            if not painter.begin(printer):
                raise RuntimeError("cannot start printing")
            for n, i in enumerate(pages):
                if n:
                    printer.newPage()
                page = v.doc[i]
                z = min(printer.resolution(), 300) / 72.0
                pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                             QImage.Format.Format_RGB888).copy()
                del page
                area = printer.pageRect(QPrinter.Unit.DevicePixel)
                sc = min(area.width() / img.width(), area.height() / img.height())
                tw, th = img.width() * sc, img.height() * sc
                painter.drawImage(QRectF(area.x() + (area.width() - tw) / 2,
                                         area.y() + (area.height() - th) / 2, tw, th), img)
                QApplication.processEvents()
            return True
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Print", "Printing failed:\n%s" % e)
            return False
        finally:
            if painter.isActive():
                painter.end()
            QApplication.restoreOverrideCursor()

    def _build_findbar(self):
        self.findbar = QToolBar("Find")
        self.findbar.setMovable(False)
        self.findbar.addWidget(QLabel(" Find: "))
        self.find_edit = FindEdit()
        self.find_edit.setMinimumWidth(300)
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.setPlaceholderText("Text to find (Enter = next, F3 / Shift+F3)")
        self.findbar.addWidget(self.find_edit)
        self.findbar.addAction(self.a_findprev)
        self.findbar.addAction(self.a_findnext)
        self.find_label = QLabel("")
        self.findbar.addWidget(self.find_label)
        self.findbar.addAction(self.a_findclose)
        self.addToolBarBreak(Qt.ToolBarArea.TopToolBarArea)           # ribbon 3: below the tools, above the tabs
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.findbar)
        self.findbar.hide()
        self._find_timer = QTimer(self)
        self._find_timer.setSingleShot(True)
        self._find_timer.setInterval(300)
        self._find_timer.timeout.connect(self._do_search)
        self.find_edit.textChanged.connect(lambda t: self._find_timer.start())
        self.find_edit.returnPressed.connect(self._find_enter)
        self.find_edit.escape.connect(self.close_find)

    def show_find(self):
        v = self.view()
        self.findbar.show()
        if v is not None and v.search_text and not self.find_edit.text():
            self.find_edit.setText(v.search_text)
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def close_find(self):
        self._find_timer.stop()
        self.findbar.hide()
        v = self.view()
        if v is not None:
            v.clear_search()
            v.setFocus()

    def _do_search(self):
        v = self.view()
        if v is not None:
            v.start_search(self.find_edit.text())

    def _find_enter(self):
        v = self.view()
        if v is None:
            return
        if v.search_text == self.find_edit.text().strip() and v.hits:
            v.find_step(1)
        else:
            self._find_timer.stop()
            self._do_search()

    def find_step(self, d):
        v = self.view()
        if v is None:
            return
        if not self.findbar.isVisible():
            self.show_find()
        elif v.hits:
            v.find_step(d)

    def _update_find_label(self, v):
        if v is not self.view():
            return
        if not v.search_text:
            self.find_label.setText("")
        elif v.searching:
            self.find_label.setText("  searching… %d found" % len(v.hits))
        elif v.hits:
            self.find_label.setText("  %d of %d" % (v.hit_idx + 1, len(v.hits)))
        else:
            self.find_label.setText("  no matches")

    SIDEBAR_W = 340

    def _open_docks(self):
        return [d for d in self.docks.values() if not d.isHidden()]

    def _side_extent(self):
        """Width taken by the side-panel area = left edge of the document area.
        Measured on the central widget, so it doesn't matter which panel tab is in front."""
        return self.tabs.x()

    def _apply_width(self, v):
        """Give the side panels the width remembered for v's document (default otherwise)."""
        if v is None or v.doc is None or not v.path or self.isFullScreen():
            return
        self._applying_w = True
        QTimer.singleShot(60, lambda: self._do_apply_width(self.recent.get_width(v.path)))

    def _do_apply_width(self, m):
        docks = self._open_docks()
        if not docks:
            self._applying_w = False
            return
        self._last_target = (m - 6) if m else self.SIDEBAR_W
        self.resizeDocks(docks, [self._last_target] * len(docks), Qt.Orientation.Horizontal)
        if m:
            QTimer.singleShot(150, lambda: self._correct_width(m))
        QTimer.singleShot(600, self._finish_apply_width)

    def _correct_width(self, m):
        """One closed-loop correction so the remembered extent is matched exactly."""
        docks = self._open_docks()
        err = m - self._side_extent()
        if docks and abs(err) > 2:
            self._last_target += err
            self.resizeDocks(docks, [self._last_target] * len(docks), Qt.Orientation.Horizontal)

    def _finish_apply_width(self):
        self._side_base = self._side_extent() if self._open_docks() else None
        self._applying_w = False

    def _side_resized(self):
        """The user dragged the divider: remember the width for this document."""
        v = self.view()
        if (self._applying_w or not self._open_docks() or v is None or v.doc is None
                or not v.path or self.isFullScreen()):
            return
        m = self._side_extent()
        if self._side_base is not None and abs(m - self._side_base) <= 3:
            return
        self._side_base = m
        self.recent.set_width(v.path, m)

    def zoom_speed_dialog(self):
        n, ok = QInputDialog.getInt(
            self, "Zoom speed", "Zoom change per wheel notch (%)\n(used by right-button + wheel and Ctrl + wheel):",
            self.recent.zoom_step, 2, 100)
        if ok:
            self.recent.zoom_step = n
            for v in self._all_views():
                v.zoom_pct = n

    def _panel_closed(self, key):
        self.panel_actions[key].setChecked(False)
        self._remember_panels()

    def _remember_panels(self):
        """Save which panels are open for the document in the current tab."""
        v = self.view()
        if v is not None and v.path and v.doc is not None:
            self.recent.set_panels(v.path, {k: a.isChecked() for k, a in self.panel_actions.items()})

    def _apply_panels(self, v):
        """Load the remembered panel state of v's document into the panel actions."""
        if v is not None and v.path and v.doc is not None:
            for k, on in self.recent.get_panels(v.path).items():
                self.panel_actions[k].setChecked(on)

    def _sync_panels(self, v):
        """Panels are only shown while the current tab has a document (keeps the start page roomy)."""
        if self.isFullScreen():
            return
        for k, d in self.docks.items():
            if v.doc is not None and self.panel_actions[k].isChecked():
                d.show()
            else:
                d.hide()
        for k in ("outline", "thumbs", "marks"):
            if v.doc is not None and self.panel_actions[k].isChecked():
                self.docks[k].raise_()
                break

    def _set_panel(self, key, on):
        d = self.docks[key]
        if on:
            self.panel_actions[key].setChecked(True)
            d.show()
            d.raise_()
            self._remember_panels()
            self._apply_width(self.view())
        else:
            d.close()                      # -> _panel_closed() saves the state

    # ------------------------------------------------------------------ colours (all CMYK)
    def _palette(self):
        saved = self.recent.setting("palette")
        out = {}
        for k in COLOR_KINDS:
            row = saved.get(k) if isinstance(saved, dict) else None
            if not (isinstance(row, list) and len(row) == SLOTS):
                row = DEFAULT_PALETTE[k]
            out[k] = [tuple(int(x) for x in c) for c in row]
        return out

    def _slot(self, kind):
        v = self.recent.setting("color_" + kind)
        if isinstance(v, str):                                   # older versions stored a colour name
            v = OLD_COLOR_NAMES.index(v) if v in OLD_COLOR_NAMES else 0
        return v if isinstance(v, int) and 0 <= v < SLOTS else 0

    def _cmyk_of(self, kind):
        return self._palette()[kind][self._slot(kind)]

    def _apply_colors(self):
        for v in self._all_views():
            for kind in COLOR_KINDS:
                v.colors[kind] = self._cmyk_of(kind)
        self._sync_color_checks()

    def _set_kind_slot(self, kind, slot):
        """Remember which of the 7 colours highlight / underline / strikeout / pen uses (all windows)."""
        self.recent.set_setting("color_" + kind, int(slot))
        self._apply_colors()

    def _sync_color_checks(self):
        pal = self._palette()
        for kind, acts in self.color_actions.items():
            cur = self._slot(kind)
            for i, item in enumerate(acts):
                item.set_state(pal[kind][i], i == cur)

    def _menu_color(self, view, kind, slot):
        """Right-click menu: pick a colour. It becomes the tool's colour (shown with a tick in
        Edit) and, if text is selected, is applied to it right away. No tool is switched on."""
        self._set_kind_slot(kind, slot)
        if view is None or view.doc is None:
            return
        if kind == "highlight" and view.rect_sel is not None:
            view.apply_rect_highlight()
        elif kind in MARKUP and view.sel:
            view.markup_selection(kind)

    def _save_tb_defaults(self, color, size):
        """The last text colour and size used for a text box start the next one."""
        self.recent.set_setting("tb_text", list(color))
        self.recent.set_setting("tb_fs", float(size))
        for v in self._all_views():
            v.tb_defaults = {"c": tuple(color), "fs": float(size)}

    def colors_dialog(self):
        """Settings > Colors: the 7 colours of every tool, all CMYK (a small window of round colours)."""
        work = {k: [tuple(c) for c in v] for k, v in self._palette().items()}
        dlg = QDialog(self)
        dlg.setWindowTitle("Colors")
        lay = QVBoxLayout(dlg)
        info = QLabel("All colours are CMYK: the printed page has the same inks as the screen.\n"
                      "Click a colour to change it.")
        lay.addWidget(info)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        btns = {}
        for c, kind in enumerate(COLOR_KINDS):
            head = QLabel("<b>%s</b>" % KIND_LABELS[kind])
            head.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(head, 0, c)
            for s in range(SLOTS):
                b = QToolButton()
                b.setAutoRaise(True)
                b.setFixedSize(34, 34)
                b.setIconSize(QSize(26, 26))
                grid.addWidget(b, s + 1, c, Qt.AlignmentFlag.AlignCenter)
                btns[(kind, s)] = b

                def pick(checked=False, kind=kind, s=s):
                    p = CmykPicker(dlg, work[kind][s], title="Colour")
                    if run_exec(p) == QDialog.DialogCode.Accepted and p.value is not None:
                        work[kind][s] = p.value
                        refresh()
                b.clicked.connect(pick)
        lay.addLayout(grid)

        def refresh():
            for (kind, s), b in btns.items():
                b.setIcon(QIcon(swatch_pixmap(work[kind][s], 26, 26, round_=True)))

        def reset():
            for kind in COLOR_KINDS:
                work[kind] = [tuple(c) for c in DEFAULT_PALETTE[kind]]
            refresh()
        refresh()
        row = QHBoxLayout()
        rb = QPushButton("Reset")
        rb.clicked.connect(reset)
        row.addWidget(rb)
        row.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        row.addWidget(bb)
        lay.addLayout(row)
        if run_exec(dlg) == QDialog.DialogCode.Accepted:
            self.recent.set_setting("palette", {k: [list(c) for c in v] for k, v in work.items()})
            self._apply_colors()

    FEATURES = (
        "Simple, compact design (SumatraPDF style) - one ribbon: Menu, Refresh, Save, Home, tools, Undo, page and zoom boxes, Tabs",
        "Menu button (File, View, Edit, Settings) and Tabs button - the same drop-down style at both ends of the ribbon",
        "Dark mode for the interface - pages always keep their real colours",
        "Invert color (Settings): optional night reading with the page colours inverted",
        "Smooth scrolling for the mouse wheel and the keyboard (arrows, Page Up / Down, Space, Home / End); can be switched off in Settings",
        "Home overview: your recent (or most opened) books with thumbnails; pin a book to keep it there",
        "Mouse zoom: hold the right button and turn the wheel - zooms at the pointer (SumatraPDF inspired)",
        "Tabbed view (middle click closes a tab), or one window per PDF (Tab mode / Window mode)",
        "Single page, facing (two pages) and book view; the layout is remembered per file",
        "Highlight, underline, strikeout, pen, note and text box - each tool has its own 7 colours",
        "All colours are CMYK (Settings > Colors): the printed page has exactly the inks you chose",
        "Select tool: select and copy text, then mark it; Edit > Remove highlight / underline / strikeout appears only when the selected text is marked (like the right-click menu)",
        "Text boxes: click with the Text box tool to start typing right on the page; the box is exactly as big as its text (a long line makes a long box, every Enter one more line)",
        "Text box handling is deliberate: hovering or a single click never touches a box; a double click makes it editable and shows a frame with a hanger (drag to move) and corner handles (drag to scale box and letters together)",
        "Text of a text box can be selected, copied and marked like normal page text; highlights on it move and scale with the box",
        "Text boxes are plain, transparent, standard PDF text boxes with a colour button and a trash can - every PDF reader understands them",
        "Bengali and other scripts work in text boxes too (stored as a picture, so they look the same everywhere)",
        "Undo / Redo for every annotation change - Undo button on the ribbon, Ctrl+Z / Ctrl+Y",
        "Session: start new, restore the previous session, or ask every time you open SuReader",
        "One running SuReader: opening a PDF from the file manager adds a tab to it (an open file just shows its tab)",
        "Every file opens at the page where you closed it",
        "Right button drags the page (any tool); a plain right click opens the menu",
        "Colour menus in Edit and in the right-click menu; text is marked straight from the right-click menu",
        "Find with next / previous, with all hits marked",
        "Outline, thumbnails and bookmarks panels; thumbnails grow and shrink with the panel width",
        "Clickable links, with Go back (Alt+Left)",
        "Save / Save as, with a question before replacing the original file",
        "Damaged PDFs are repaired in memory so they can still be read",
        "Drag and drop to open, Print, Fullscreen, adjustable zoom speed",
        "Native Linux program - no Wine",
    )

    def about_dialog(self):
        QtCore = sys.modules[Qt.__module__]
        binding = Qt.__module__.split(".")[0]
        try:
            mu = pymupdf.version
            pymupdf_ver, mupdf_ver = mu[0], mu[1]
        except Exception:
            pymupdf_ver = getattr(pymupdf, "__version__", "?")
            mupdf_ver = "?"
        rows = (
            ("Version", APP_VERSION),
            ("License", "AGPL-3.0 (SuReader uses AGPL / GPL components, see below)"),
            ("Rendering engine", "MuPDF %s (by Artifex Software), through PyMuPDF %s" % (mupdf_ver, pymupdf_ver)),
            ("User interface", "Qt %s, %s %s" % (getattr(QtCore, "QT_VERSION_STR", "?"), binding,
                                                getattr(QtCore, "PYQT_VERSION_STR", "?"))),
            ("Python", platform.python_version()),
            ("System", platform.platform()),
            ("Settings file", self.recent.file),
            ("Project page", '<a href="%s">%s</a>' % (APP_URL, APP_URL)),
        )
        dlg = QDialog(self)
        dlg.setWindowTitle("About " + APP_NAME)
        dlg.resize(640, 560)
        lay = QVBoxLayout(dlg)
        head = QLabel("<span style='font-size:20pt'><b>%s</b></span> &nbsp; %s<br>"
                      "Lightweight SumatraPDF-style PDF reader for Linux" % (APP_NAME, APP_VERSION))
        lay.addWidget(head)
        tabs = QTabWidget()
        feat = QTextBrowser()
        feat.setHtml("<ul>%s</ul>" % "".join("<li style='margin-bottom:5px'>%s</li>" % f.replace("&", "&amp;")
                                              for f in self.FEATURES))
        tech = QTextBrowser()
        tech.setOpenExternalLinks(True)
        tech.setHtml(
            "<table cellspacing='0' cellpadding='5'>%s</table><br>"
            "<b>Based on</b><br>"
            "SuReader is built on <b>MuPDF</b> (PDF engine, AGPL-3.0, Artifex Software) via <b>PyMuPDF</b> "
            "(AGPL-3.0), and on <b>Qt</b> through <b>PyQt</b> (GPL-3.0). Because of these licenses SuReader "
            "is released under the AGPL-3.0."
            % "".join("<tr><td><b>%s</b></td><td>%s</td></tr>" % r for r in rows))
        tabs.addTab(feat, "Features")
        tabs.addTab(tech, "Technical info")
        lay.addWidget(tabs)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(dlg.reject)
        bb.accepted.connect(dlg.accept)
        lay.addWidget(bb)
        run_exec(dlg)

    def go_home(self):
        """Show the start page (Frequently Read): an empty tab, or an empty window in window mode."""
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if w.doc is None:
                self.tabs.setCurrentIndex(i)
                if w.home is not None:
                    w.home.refresh()
                return
        if self.recent.setting("open_mode") == "window":
            self._new_window()
        else:
            self.new_tab()

    def set_tool(self, name):
        self.tool = name
        self.tool_actions[name].setChecked(True)
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_tool(name)

    def set_mode(self, mode):
        v = self.view()
        v.set_view_mode(mode)
        if v.path:
            self.recent.set_mode(v.path, mode)

    # ---------------------------------------------------------------- tabs
    def _sync_remove_actions(self):
        v = self.view()
        any_ = False
        for kind, a in self.remove_actions.items():
            on = bool(v is not None and v.doc is not None and v.sel and v.sel_text() and v.markup_overlaps(kind))
            a.setVisible(on)
            any_ = any_ or on
        self.remove_sep.setVisible(any_)

    def _remove_markup(self, kind):
        v = self.view()
        if v is None or v.doc is None:
            return
        if not v.remove_markup_from_selection(kind):
            QMessageBox.information(self, "Remove %s" % MARKUP_LABELS[kind],
                                    "Select (with the Select text tool) the part of the %s you want to remove, "
                                    "then use this command again." % MARKUP_LABELS[kind])

    def _rotate_current(self, delta):
        v = self.view()
        if v is not None and v.doc is not None:
            v.rotate_page(v.current_page(), delta)

    def _undo_redo(self, direction):
        v = self.view()
        if v is not None and v.doc is not None:
            v.undo() if direction < 0 else v.redo()

    def _update_undo(self, v=None):
        v = v or self.view()
        if v is None or v is not self.view():
            return
        cu, cr = (v.doc is not None and v.can_undo()), (v.doc is not None and v.can_redo())
        self.a_undo.setEnabled(cu)
        self.a_undo_btn.setEnabled(cu)
        self.a_undo_btn.setToolTip(("Undo " + v.undo_name()).strip() + " (Ctrl+Z)" if cu else "Undo (Ctrl+Z)")
        self.a_redo.setEnabled(cr)
        self.a_undo.setText(("Undo " + v.undo_name()).strip() if cu else "Undo")
        self.a_redo.setText(("Redo " + v.redo_name()).strip() if cr else "Redo")

    def _push_settings(self, v):
        R = self.recent
        v.hl_mode = R.setting("hl_mode")
        v.colors = {k: self._cmyk_of(k) for k in COLOR_KINDS}
        v.tb_defaults = {"c": tuple(self.recent.setting("tb_text")), "fs": float(self.recent.setting("tb_fs"))}
        v.on_tb_defaults = self._save_tb_defaults
        v.set_dark(R.setting("dark"))
        v.set_invert(R.setting("invert"))
        v.smooth_scroll = bool(R.setting("smooth_scroll"))

    @staticmethod
    def _all_views():
        for win in list(MainWindow.instances):
            for i in range(win.tabs.count()):
                yield win.tabs.widget(i)

    def _sync_settings_checks(self):
        R = self.recent
        self.a_dark.setChecked(R.setting("dark"))
        self.a_invert.setChecked(R.setting("invert"))
        self.a_markthumbs.setChecked(R.setting("mark_thumbs"))
        self.a_smooth.setChecked(R.setting("smooth_scroll"))
        self.hl_actions[R.setting("hl_mode")].setChecked(True)
        self.open_actions[R.setting("open_mode")].setChecked(True)
        self.home_actions[R.setting("home_sort")].setChecked(True)
        self.session_actions[R.setting("session_mode")].setChecked(True)
        self.tabview_actions[self.recent.setting("tab_view")].setChecked(True)
        self._sync_color_checks()

    def _apply_tab_chrome(self):
        """Show / hide the tab bar and the Tabs button (hidden in window mode)."""
        self.tabs.tabBar().setVisible(self._tabs_chrome)
        self.tabs_button_action.setVisible(self._tabs_chrome)

    def _set_open_mode(self, mode):
        self.recent.set_setting("open_mode", mode)
        if mode == "tabs":
            if not self._tabs_chrome:                 # tabs must be visible again right away
                self._tabs_chrome = True
                self._apply_tab_chrome()
        elif self._tabs_chrome:
            QMessageBox.information(
                self, "Window mode",
                "From now on every PDF opens in its own window.\n\n"
                "The Tabs bar and the Tabs button disappear the next time SuReader is started.")

    # ------------------------------------------------------------------ session
    _closed_burst = []            # (time, window session) of windows closed one after the other

    def _window_session(self):
        tabs, cur = [], 0
        for i in range(self.tabs.count()):
            v = self.tabs.widget(i)
            if v.doc is not None and v.path and os.path.isfile(v.path):
                if i == self.tabs.currentIndex():
                    cur = len(tabs)
                tabs.append({"path": os.path.realpath(v.path), "page": v.current_page(),
                             "fit": v.fit, "zoom": round(v.zoom, 4)})
        return {"tabs": tabs, "current": cur}

    @staticmethod
    def session_all():
        wins = [w._window_session() for w in MainWindow.instances]
        return [w for w in wins if w["tabs"]]

    def quit_all(self):
        """Quit: remember every open window, then close them all."""
        snap = MainWindow.session_all()
        for win in list(MainWindow.instances):
            if not win.close():
                return                                   # a window kept open (unsaved changes): not quitting
        self.recent.set_session({"windows": snap})

    def _apply_entry(self, v, e):
        if v is None or v.doc is None:
            return
        if e.get("fit") in ("width", "page"):
            (v.fit_width if e["fit"] == "width" else v.fit_page)()
        elif e.get("zoom"):
            v.set_zoom(float(e["zoom"]))
        v.goto_page(int(e.get("page", 0)))

    def restore_session(self, sess):
        """Open the documents of a saved session again (tab order, page and zoom)."""
        for wi, wd in enumerate(sess.get("windows", [])):
            target = self if wi == 0 else self._new_window()
            cur_view = None
            for k, e in enumerate(wd.get("tabs", [])):
                if not os.path.isfile(e.get("path", "")):
                    continue                              # moved / deleted: just skip it
                target.open_file(e["path"])
                real = os.path.realpath(e["path"])
                for win in MainWindow.instances:
                    for i in range(win.tabs.count()):
                        v = win.tabs.widget(i)
                        if v.path and os.path.realpath(v.path) == real:
                            self._apply_entry(v, e)
                            if k == wd.get("current", 0):
                                cur_view = (win, v)
            if cur_view is not None:
                win, v = cur_view
                win.tabs.setCurrentIndex(win.tabs.indexOf(v))

    def ask_restore(self, sess):
        names = [os.path.basename(e["path"]) for w in sess.get("windows", []) for e in w.get("tabs", [])]
        box = QMessageBox(self)
        box.setWindowTitle("Session")
        box.setText("Restore the previous session?")
        box.setInformativeText("%d document(s) were open when SuReader was closed." % len(names))
        box.setDetailedText("\n".join(names))
        yes = box.addButton("Restore previous session", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Start new session", QMessageBox.ButtonRole.RejectRole)
        run_exec(box)
        return box.clickedButton() is yes

    def _new_window(self):
        w = MainWindow()
        g = self.geometry()
        w.resize(g.size())
        w.move(g.x() + 32, g.y() + 32)
        w.show()
        w.resizeDocks([w.docks["outline"]], [340], Qt.Orientation.Horizontal)
        return w

    def _close_current(self):
        if self._tabs_chrome:
            self.close_tab(self.tabs.currentIndex())
        else:
            self.close()                                # window mode: Ctrl+W closes the window

    def _set_home_sort(self, mode):
        """Home overview: 'recent' (last opened first) or 'frequent' (most opened first)."""
        self.recent.set_setting("home_sort", mode)
        for v in self._all_views():
            if v.home is not None:
                v.home._paths = None
                if v.home.isVisible():
                    v.home.refresh()

    def _set_hl_mode(self, mode):
        self.recent.set_setting("hl_mode", mode)
        for v in self._all_views():
            v.hl_mode = mode

    def _set_dark(self, on):
        self.recent.set_setting("dark", bool(on))
        for win in list(MainWindow.instances):
            win.apply_theme()

    def _set_invert(self, on):
        self.recent.set_setting("invert", bool(on))
        for win in list(MainWindow.instances):
            win.a_invert.setChecked(bool(on))
        for v in self._all_views():
            v.set_invert(bool(on))
        for win in list(MainWindow.instances):
            win.sidebar.invert_changed()

    def _set_smooth(self, on):
        self.recent.set_setting("smooth_scroll", bool(on))
        for v in self._all_views():
            v.smooth_scroll = bool(on)
            if not on:
                v._smooth_stop()

    def _set_mark_thumbs(self, on):
        self.recent.set_setting("mark_thumbs", bool(on))
        for win in list(MainWindow.instances):
            win.sidebar.set_mark_thumbs(bool(on))

    def _style_tab_close(self, dark):
        """The little cross on every tab: white in dark mode (the normal style draws it dark grey)."""
        bar = self.tabs.tabBar()
        if not dark:
            bar.setStyleSheet("")
            return
        import tempfile
        path = os.path.join(tempfile.gettempdir(), "sureader_tab_close_white.png")
        pm = QPixmap(16, 16)
        pm.fill(QColor(0, 0, 0, 0))
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(245, 245, 245), 1.8))
        p.drawLine(QPointF(4.5, 4.5), QPointF(11.5, 11.5))
        p.drawLine(QPointF(11.5, 4.5), QPointF(4.5, 11.5))
        p.end()
        pm.save(path, "PNG")
        bar.setStyleSheet(
            "QTabBar::close-button { image: url(%s); subcontrol-position: right; padding: 1px; }"
            "QTabBar::close-button:hover { background: rgba(255, 255, 255, 55); border-radius: 3px; }"
            % path.replace("\\", "/"))

    def apply_theme(self):
        R = self.recent
        dark = R.setting("dark")
        app = QApplication.instance()
        if dark:
            app.setStyle("Fusion")
            app.setPalette(make_dark_palette())
        else:
            app.setStyle(self._orig_style)
            app.setPalette(self._orig_palette)
        for v in self._all_views():
            v.set_dark(dark)
        self._style_tab_close(dark)
        # widgets that carry their own style sheet (the ribbon) keep the colours they had when the
        # style sheet was set - set it again so they take the new palette
        for w_ in [self.toolbar] + self.findChildren(QWidget):
            ss = w_.styleSheet()
            if ss:
                w_.setStyleSheet(ss)
        for w_ in [self.toolbar] + self.toolbar.findChildren(QWidget):     # children of the ribbon too
            w_.style().unpolish(w_)
            w_.style().polish(w_)
            w_.update()
        self._even_nav_buttons()

    def new_tab(self):
        v = PdfView()
        v.menu_factory = self._context_menu
        self._push_settings(v)
        v.zoom_pct = self.recent.zoom_step
        v.set_tool(self.tool)
        home = HomePage(self.recent, v.viewport())
        v.attach_home(home)
        home.set_dark(self.recent.setting("dark"))
        self._wire(v)
        idx = self.tabs.addTab(v, "New tab")
        self.tabs.setCurrentIndex(idx)
        return v

    def _wire(self, v):
        """Connect a tab's view to this window."""
        v.menu_factory = self._context_menu
        home = v.home
        v.changed.connect(lambda v=v: self._view_changed(v))
        v.modified_changed.connect(lambda v=v: self._view_changed(v))
        v.undo_changed.connect(lambda v=v: self._update_undo(v))
        v.loaded.connect(lambda v=v: self._on_loaded(v))
        v.search_changed.connect(lambda v=v: self._update_find_label(v))
        v.content_changed.connect(lambda i, v=v: self._on_content(v, i))
        home.open_path.connect(lambda p: self.open_file(p))
        home.open_dialog.connect(lambda: self.open_dialog())

    def detach_tab(self, idx, where):
        """Move a tab into a window of its own. The view itself moves, so unsaved work stays."""
        v = self.tabs.widget(idx)
        if v is None or v.doc is None or self.tabs.count() < 2:
            return
        for sig in (v.changed, v.modified_changed, v.undo_changed, v.loaded, v.search_changed,
                    v.content_changed, v.home.open_path, v.home.open_dialog):
            sig.disconnect()
        if self.sidebar.view is v:
            self.sidebar.set_view(None)
        self.tabs.removeTab(idx)
        new = self._new_window()
        blank = new.tabs.widget(0)
        new._wire(v)
        new.tabs.addTab(v, "New tab")
        new.tabs.removeTab(0)
        blank.deleteLater()
        v.show()
        new._tab_changed(0)
        new.move(where - QPoint(120, 20))

    def _step_tab(self, d):
        n = self.tabs.count()
        self.tabs.setCurrentIndex((self.tabs.currentIndex() + d) % n)

    def _ask_unsaved(self, v):
        """Ask what to do with unsaved annotations -> 'replace' | 'saveas' | 'discard' | 'cancel'."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Unsaved annotations")
        box.setText("\u201c%s\u201d has changes that are not saved yet." % os.path.basename(v.path or "document"))
        box.setInformativeText("Replace the original file, or keep the original and save the "
                               "changed version under a new name?")
        b_rep = box.addButton("Replace original", QMessageBox.ButtonRole.AcceptRole)
        b_new = box.addButton("Save as new file\u2026", QMessageBox.ButtonRole.AcceptRole)
        b_dis = box.addButton("Discard changes", QMessageBox.ButtonRole.DestructiveRole)
        b_can = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_new)
        box.setEscapeButton(b_can)
        run_exec(box)
        c = box.clickedButton()
        if c is b_rep:
            return "replace"
        if c is b_new:
            return "saveas"
        if c is b_dis:
            return "discard"
        return "cancel"

    def _confirm(self, v):
        """True if it is OK to close v (annotations saved or deliberately discarded)."""
        if not v.modified:
            return True
        choice = self._ask_unsaved(v)
        if choice == "replace":
            return self._replace_view(v, reload=False)
        if choice == "saveas":
            return self._save_as_view(v, reload=False)
        return choice == "discard"

    def _remember_pos(self, v):
        """Remember where in the file the reader was, so the next time it opens right there."""
        if v is not None and v.doc is not None and v.path and os.path.isfile(v.path):
            self.recent.set_pos(v.path, {"page": v.current_page(), "fit": v.fit, "zoom": round(v.zoom, 4)})

    def close_tab(self, idx):
        v = self.tabs.widget(idx)
        if v is None or not self._confirm(v):
            return
        self._remember_pos(v)
        self.tabs.removeTab(idx)
        v.deleteLater()
        if self.tabs.count() == 0:
            self.new_tab()

    def close_all_tabs(self):
        """Close every tab (a document with unsaved changes asks first; Cancel stops here)."""
        self.tabs.blockSignals(True)               # no tab switching (and no side panel rebuild) in between
        try:
            while self.tabs.count():
                v = self.tabs.widget(0)
                if v is not None and not self._confirm(v):
                    break
                self._remember_pos(v)
                self.tabs.removeTab(0)
                if v is not None:
                    v.deleteLater()
        finally:
            self.tabs.blockSignals(False)
        if self.tabs.count() == 0:
            self.new_tab()
        else:
            self._tab_changed(self.tabs.currentIndex())

    def _tab_changed(self, idx):
        _governor().poke()                 # the open tab gets the memory budget, the others give it up
        v = self.tabs.widget(idx)
        if v is None:
            self.sidebar.set_view(None)
            return
        self.mode_actions[v.mode].setChecked(True)
        self._side_key = None
        self.sidebar.set_view(v)
        self._apply_panels(v)
        self._sync_panels(v)
        self._apply_width(v)
        self.find_edit.blockSignals(True)
        self.find_edit.setText(v.search_text)
        self.find_edit.blockSignals(False)
        self._update_find_label(v)
        self._update_undo(v)
        self._sync_nav(v)
        self._view_changed(v)

    def _on_loaded(self, v):
        if v is self.view():
            self._side_key = None
            self.sidebar.set_view(v, fresh=True)
            self._apply_panels(v)
            self._sync_panels(v)
            self._apply_width(v)
            want = "outline" if self.sidebar.has_toc else "thumbs"
            if self.panel_actions[want].isChecked():
                self.docks[want].raise_()

    def _on_content(self, v, i):
        if v is self.view():
            self.sidebar.refresh_thumb(i)

    def _add_bookmark(self):
        self._set_panel("marks", True)
        self.panel_actions["marks"].setChecked(True)
        self.sidebar.add_bookmark()

    def _view_changed(self, v):
        idx = self.tabs.indexOf(v)
        if idx < 0:
            return
        name = os.path.basename(v.path) if v.path else "New tab"
        self.tabs.setTabText(idx, ("* " if v.modified else "") + name)
        self.tabs.setTabToolTip(idx, v.path or "")
        if v is self.view():
            self._sync_nav(v)
            if v.doc is not None:
                key = (id(v), v.current_page())
                if key != self._side_key:
                    self._side_key = key
                    self.sidebar.select_page(key[1])
                self.setWindowTitle("%s%s%s — page %d/%d — %.0f%%" % (
                    "* " if v.modified else "", name, " (repaired)" if v.repaired else "",
                    v.current_page() + 1, v.page_count, v.zoom / BASE * 100))
            else:
                self.setWindowTitle("SuReader")

    # --------------------------------------------------------------- files
    def open_dialog(self):
        v = self.view()
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Open", os.path.dirname(v.path) if v and v.path else "",
            "Documents (*.pdf *.epub *.xps *.cbz *.mobi *.fb2);;All files (*)")
        for p in paths:
            self.open_file(p)

    def _fill_recent(self):
        m = self.recent_menu
        m.clear()
        paths = self.recent.recent(10)
        if not paths:
            m.addAction("(no recent files)").setEnabled(False)
            return
        for i, pth in enumerate(paths):
            name = os.path.basename(pth).replace("&", "&&")
            a = m.addAction(("&%d  %s" % (i + 1, name)) if i < 9 else ("%d  %s" % (i + 1, name)))
            a.setToolTip(pth)
            a.setStatusTip(pth)
            a.triggered.connect(lambda checked=False, p=pth: self.open_file(p))
        m.addSeparator()
        m.addAction("Clear recent list", lambda checked=False: self._clear_recent())

    def _clear_recent(self):
        self.recent.clear()
        for i in range(self.tabs.count()):          # refresh start pages
            h = self.tabs.widget(i).home
            if h is not None:
                h._paths = None

    def open_file(self, path):
        if not os.path.isfile(path):
            QMessageBox.warning(self, "File not found",
                                "There is no file at this path:\n%s\n\n"
                                "(Is the drive connected and mounted?)" % path)
            return
        real = os.path.realpath(path)
        for win in list(MainWindow.instances):          # already open (in any window)? show it
            for i in range(win.tabs.count()):
                w = win.tabs.widget(i)
                if w.path and os.path.realpath(w.path) == real:
                    win.tabs.setCurrentIndex(i)
                    win.raise_()
                    win.activateWindow()
                    self.recent.touch(path, bump=False)     # just make it the most recent
                    return
        cur = self.view()
        if self.recent.setting("open_mode") == "window" and cur is not None and cur.doc is not None:
            self._new_window().open_file(path)              # window mode: this window is taken
            return
        fresh = cur is not None and cur.doc is None
        v = cur if fresh else self.new_tab()
        try:
            v.mode = self.recent.get_mode(path)     # remembered page layout for this file
            v.load(path)
        except Exception as e:
            QMessageBox.warning(self, "Error", "Cannot open file:\n%s" % e)
            if not fresh:
                self.close_tab(self.tabs.indexOf(v))
            return
        self.recent.touch(path)
        pos = self.recent.get_pos(path)
        if pos and pos.get("page"):                      # open at the page where it was closed
            self._apply_entry(v, pos)
        if v.repaired:
            QMessageBox.information(
                self, "File repaired",
                "The internal index of this PDF was damaged, so it could not be read normally "
                "(this can happen after an interrupted or repeated in-place save).\n\n"
                "SuReader repaired it in memory. Your pages and annotations are intact.\n"
                "Press Save and choose Yes to write the repaired file permanently.")
        if v is self.view():
            self.mode_actions[v.mode].setChecked(True)
        self._view_changed(v)

    def _replace_view(self, v, reload=False):
        if v.doc is None:
            return False
        if not v.doc.is_pdf:
            QMessageBox.information(self, "Save", "Only PDF files can be saved.")
            return False
        try:
            v.save(reload=reload)
            return True
        except Exception as e:
            QMessageBox.warning(
                self, "Cannot save",
                "Could not replace the original file:\n%s\n\nThe original file was not changed. "
                "Use \u201cSave as\u2026\u201d to write a copy somewhere else." % e)
            return False

    def _ask_save_here(self, v):
        """'Save these changes to this same file?'  -> 'yes' | 'no' | 'cancel' (Esc / X)."""
        box = AskBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Save changes")
        box.setText("Save these changes to this same file?")
        box.setInformativeText("%s\n%s\n\nChoose \u201cNo\u201d to save them to a different file instead."
                               % (os.path.basename(v.path or ""), os.path.dirname(v.path or "")))
        yes = box.addButton("Yes", QMessageBox.ButtonRole.YesRole)
        no = box.addButton("No", QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(yes)
        run_exec(box)
        c = box.clickedButton()
        return "yes" if c is yes else ("no" if c is no else "cancel")

    def _save_view(self, v):
        """Save button / Ctrl+S: Yes = replace this file, No = pick another file name."""
        if v.doc is None:
            return False
        if not v.doc.is_pdf:
            QMessageBox.information(self, "Save", "Only PDF files can be saved.")
            return False
        if not v.modified and not v.repaired:
            QMessageBox.information(self, "Save", "There are no unsaved changes.")
            return False
        choice = self._ask_save_here(v)
        if choice == "yes":
            return self._replace_view(v)
        if choice == "no":
            return self._save_as_view(v)
        return False

    def _save_as_view(self, v, reload=False):
        if v.doc is None or not v.doc.is_pdf:
            return False
        base, ext = os.path.splitext(v.path or "document.pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Save as", base + "_annotated" + (ext or ".pdf"),
                                              "PDF (*.pdf)")
        if not path:
            return False
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            v.save_as(path, reload=reload)
            self.recent.touch(path, bump=False)
            return True
        except Exception as e:
            QMessageBox.warning(self, "Cannot save", "Could not save the file:\n%s" % e)
            return False

    def save(self):
        self._save_view(self.view())

    def save_as(self):
        self._save_as_view(self.view())

    def reload(self):
        v = self.view()
        if v.path and self._confirm(v):
            v.modified = False
            v.load(v.path, keep=True)

    def goto_dialog(self):
        v = self.view()
        if v.doc is None:
            return
        n, ok = QInputDialog.getInt(self, "Go to page", "Page (1–%d):" % v.page_count,
                                    v.current_page() + 1, 1, v.page_count)
        if ok:
            v.goto_page(n - 1)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.toolbar.show()
            self.tabs.tabBar().setVisible(self._tabs_chrome)
            for k, d in self.docks.items():
                if self._open_panels.get(k):
                    d.show()
            if self._open_panels.get("outline"):
                self.docks["outline"].raise_()
            self.findbar.setVisible(self._find_was_visible)
        else:
            self._open_panels = {k: a.isChecked() for k, a in self.panel_actions.items()}
            self._find_was_visible = self.findbar.isVisible()
            self.showFullScreen()
            for d in self.docks.values():
                d.hide()
            self.findbar.hide()
            self.toolbar.hide()
            self.tabs.tabBar().hide()

    def _context_menu(self, view, pos):
        m = QMenu(self)
        for act in (self.a_bookmark, self.a_goto, self.a_back, self.a_find):
            m.addAction(act)
        # things that depend on what is under the mouse / selected
        groups = []
        if view.doc is not None:
            text = view.sel_text() if view.sel else ""
            if text:
                g = [("Copy text", lambda checked=False: view.copy_selection())]
                for kind in MARKUP:
                    if view.markup_overlaps(kind):
                        g.append(("Remove %s from selection" % MARKUP_LABELS[kind],
                                  lambda checked=False, k=kind: view.remove_markup_from_selection(k)))
                groups.append(g)
            if view.rect_sel is not None:
                groups.append([("Apply highlight to the rectangle", lambda checked=False: view.apply_rect_highlight()),
                               ("Cancel the rectangle", lambda checked=False: view.cancel_rect())])
            page, annot = view.annot_under(pos)
            if annot is not None:
                # keep only plain numbers in the menu callbacks: a menu that holds on to Page /
                # Annot objects would stop undo/redo from reloading that page
                pno, xref, atype = page.number, annot.xref, annot.type[1]
                del page, annot
                g = []
                if atype == "Text":
                    g.append(("Edit note", lambda checked=False, i=pno, x=xref: view.edit_note_xref(i, x)))
                if atype == "FreeText":
                    g.append(("Edit text box", lambda checked=False, i=pno, x=xref: view.edit_textbox_xref(i, x)))
                g.append(("Delete", lambda checked=False, i=pno, x=xref: view.delete_annot_xref(i, x)))
                groups.append(g)
        for g in groups:
            m.addSeparator()
            for label, fn in g:
                m.addAction(label, fn)
        m.addSeparator()
        for kind in COLOR_KINDS:
            sub = m.addMenu(KIND_LABELS[kind])
            pal = self._palette()[kind]
            for slot in range(SLOTS):
                swatch_action(sub, pal[slot], lambda k=kind, s=slot: self._menu_color(view, k, s))
        m.addAction("Note", lambda checked=False: view.note_at(pos))
        m.addAction("Textbox", lambda checked=False: view.textbox_at(pos))
        m.addSeparator()
        m.addAction(self.a_fs)
        return m

    def eventFilter(self, obj, ev):
        if (obj is self.tabs.tabBar() and ev.type() == QEvent.Type.MouseButtonRelease
                and ev.button() == Qt.MouseButton.MiddleButton):
            i = obj.tabAt(ev_pos(ev))
            if i >= 0:
                self.close_tab(i)
                return True
        return super().eventFilter(obj, ev)

    def closeEvent(self, ev):
        for i in range(self.tabs.count()):
            if not self._confirm(self.tabs.widget(i)):
                ev.ignore()
                return
        for i in range(self.tabs.count()):
            self.tabs.widget(i).modified = False
        for i in range(self.tabs.count()):
            self._remember_pos(self.tabs.widget(i))
        entry = self._window_session()
        now = time.monotonic()
        if entry["tabs"]:
            MainWindow._closed_burst.append((now, entry))
        if self in MainWindow.instances:
            MainWindow.instances.remove(self)
        if not MainWindow.instances:
            # last window: the session is this window plus the windows closed right before it
            # (closing them one after the other counts as one shutdown)
            wins, last = [], now
            for t, e in reversed(MainWindow._closed_burst):
                if last - t <= 10:
                    wins.append(e)
                    last = t
                else:
                    break
            wins.reverse()
            MainWindow._closed_burst = []
            self.recent.set_session({"windows": wins})
        ev.accept()

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        for u in ev.mimeData().urls():
            self.open_file(u.toLocalFile())


_last_err = [0.0]


def _excepthook(t, e, tb):
    traceback.print_exception(t, e, tb)
    now = time.monotonic()
    if now - _last_err[0] > 3:             # don't spam dialogs
        _last_err[0] = now
        try:
            QMessageBox.critical(None, "Unexpected error", "%s: %s" % (t.__name__, e))
        except Exception:
            pass


def _instance_name():
    return "SuReader-%s" % (os.getuid() if hasattr(os, "getuid") else os.environ.get("USERNAME", "user"))


def send_to_running(paths, name=None):
    """If SuReader is already running, give it the files and return True (this process can then exit)."""
    if QLocalSocket is None:
        return False
    sock = QLocalSocket()
    sock.connectToServer(name or _instance_name())
    if not sock.waitForConnected(400):
        return False
    msg = json.dumps({"open": [os.path.abspath(p) for p in paths]}).encode("utf-8") + b"\n"
    sock.write(msg)
    sock.waitForBytesWritten(1500)
    sock.disconnectFromServer()
    return True


class InstanceServer(QObject):
    """Listens for later starts of SuReader (double click on a PDF in the file manager)."""

    def __init__(self, handler, name=None, parent=None):
        super().__init__(parent)
        self.handler = handler
        self.server = None
        if QLocalServer is None:
            return
        name = name or _instance_name()
        QLocalServer.removeServer(name)                  # a leftover of a crashed run
        s = QLocalServer(self)
        if s.listen(name):
            s.newConnection.connect(self._accept)
            self.server = s

    def _accept(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            self._socks = getattr(self, "_socks", []) + [sock]
            sock.readyRead.connect(lambda s=sock: self._read(s))
            if sock.bytesAvailable():
                self._read(sock)

    def _read(self, sock):
        data = bytes(sock.readAll())
        try:
            paths = json.loads(data.decode("utf-8").strip().splitlines()[0]).get("open", [])
        except Exception:
            paths = []
        sock.disconnectFromServer()
        self.handler(paths)


def open_from_outside(paths):
    """A PDF was opened from the file manager while SuReader runs: same rules as drag and drop
    (a file that is already open just shows its tab)."""
    wins = list(MainWindow.instances)
    if not wins:
        return
    win = QApplication.activeWindow() if isinstance(QApplication.activeWindow(), MainWindow) else wins[-1]
    for p in paths:
        win.open_file(p)
    target = QApplication.activeWindow() if isinstance(QApplication.activeWindow(), MainWindow) else win
    target.raise_()
    target.activateWindow()


def main():
    sys.excepthook = _excepthook
    app = QApplication(sys.argv)
    if send_to_running(sys.argv[1:]):                 # SuReader is already open: it takes the files
        return
    global _server
    _server = InstanceServer(open_from_outside)
    w = MainWindow()
    w.show()
    w.resizeDocks([w.docks["outline"]], [340], Qt.Orientation.Horizontal)
    sess = w.recent.data.get("session")
    mode = w.recent.setting("session_mode")
    has = bool(sess) and any(os.path.isfile(e.get("path", "")) for wd in sess.get("windows", [])
                             for e in wd.get("tabs", []))
    if has and (mode == "restore" or (mode == "ask" and w.ask_restore(sess))):
        w.restore_session(sess)
    for p in sys.argv[1:]:                          # a file given on the command line is always opened
        w.open_file(p)
    sys.exit(run_exec(app))


if __name__ == "__main__":
    main()
