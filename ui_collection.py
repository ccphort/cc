# -*- coding: utf-8 -*-
"""A reusable collection with Windows-Explorer-like views: list, grid, icons only, text only, plus sorting.

Items are plain dicts:
    key, title, subtitle, time (sortable text), emoji (fallback icon name), thumb (image url),
    thumb_ratio ("wide" 16:9 or "square"), state (running/queued/done/error/cancelled or ""),
    progress (0..1000), status (one line under the title), text (long text, typed history),
    actions: [(FluentIcon, tooltip, callback, primary)]   primary=True -> shown as a labelled button in list/grid
    open: callback for double click (and click in icon view)
"""
import threading

from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QPixmap, QColor
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy
from qfluentwidgets import (CardWidget, SimpleCardWidget, BodyLabel, CaptionLabel, StrongBodyLabel, SubtitleLabel,
                            ComboBox, TransparentToolButton, PushButton, PrimaryPushButton, ProgressBar, FlowLayout,
                            RoundMenu, Action, SearchLineEdit, FluentIcon as FIF, ToolTipFilter, isDarkTheme,
                            TransparentToggleToolButton)

MODES = [("list", FIF.MENU, "لیستی"), ("grid", FIF.TILES, "شبکه‌ای"),
         ("icons", FIF.PHOTO, "فقط تصویر"), ("text", FIF.ALIGNMENT, "فقط متن")]

_cache = {}           # url -> QPixmap
_pending = {}         # url -> [callbacks]


def load_thumb(url, cb, caller):
    """Fetch an image once (cached) and call cb(QPixmap) on the UI thread."""
    if not url:
        return
    if url in _cache:
        cb(_cache[url])
        return
    if url in _pending:
        _pending[url].append(cb)
        return
    _pending[url] = [cb]

    def work():
        data = None
        try:
            import ytdl
            data = ytdl.fetch_bytes(url)
        except Exception:
            pass

        def ui():
            cbs = _pending.pop(url, [])
            if not data:
                return
            pm = QPixmap()
            if pm.loadFromData(data):
                _cache[url] = pm
                for c in cbs:
                    try:
                        c(pm)
                    except RuntimeError:
                        pass
        caller(ui)
    threading.Thread(target=work, daemon=True).start()


def _rounded(pm, w, h, r):
    from ui_yt import rounded_pixmap
    return rounded_pixmap(pm, w, h, r)


class Thumb(QLabel):
    def __init__(self, item, w, h, radius, caller):
        super().__init__()
        self.radius = radius
        self.src = None
        self.setFixedSize(w, h)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("background:%s;border-radius:%dpx" % ("#2B2B2B" if isDarkTheme() else "#ECECEC", radius))
        emo = item.get("emoji")
        if emo:
            from ui import emoji_pixmap
            s = int(min(w, h) * 0.55)
            pm = emoji_pixmap(emo, s)
            if pm and not pm.isNull():
                self.setPixmap(pm)
        url = item.get("thumb")
        if url:
            load_thumb(url, self._got, caller)

    def _got(self, pm):
        self.src = pm
        self.setPixmap(_rounded(pm, self.width(), self.height(), self.radius))

    def set_box(self, w, h):
        if (w, h) == (self.width(), self.height()) or w < 40:
            return
        self.setFixedSize(w, h)
        if self.src is not None:
            self.setPixmap(_rounded(self.src, w, h, self.radius))


class Tile(CardWidget):
    """One item drawn for one view mode."""

    def __init__(self, view, item, mode):
        super().__init__()
        self.view, self.item, self.mode = view, item, mode
        self.bar = None
        self.status = None
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)
        getattr(self, "_build_" + mode)()
        self.update_progress()

    # ---------- parts
    def _title(self, lines=2, strong=True):
        t = (StrongBodyLabel if strong else BodyLabel)(self.item.get("title", ""))
        t.setWordWrap(lines > 1)
        if lines > 1:
            fm = t.fontMetrics()
            t.setMaximumHeight(fm.lineSpacing() * lines + 2)
        t.setToolTip(self.item.get("title", ""))
        return t

    def _actions(self, labelled=True, small=False):
        row = QHBoxLayout()
        row.setSpacing(4)
        for icon, tip, fn, primary in self.item.get("actions", []):
            if primary and labelled:
                b = PrimaryPushButton(icon, tip) if primary == "main" else PushButton(icon, tip)
            else:
                b = TransparentToolButton(icon)
                b.setToolTip(tip)
                b.installEventFilter(ToolTipFilter(b))
                if small:
                    b.setFixedSize(28, 28)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        return row

    def _progress_widgets(self, lay):
        self.status = CaptionLabel(self.item.get("status", ""))
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.bar = ProgressBar()
        self.bar.setRange(0, 1000)
        lay.addWidget(self.bar)

    def _build_list(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 12, 10)
        lay.setSpacing(12)
        wide = self.item.get("thumb_ratio") == "wide"
        if self.item.get("emoji") or self.item.get("thumb"):
            lay.addWidget(Thumb(self.item, 96 if wide else 56, 54 if wide else 56, 8, self.view.caller))
        col = QVBoxLayout()
        col.setSpacing(3)
        if self.item.get("text"):
            t = BodyLabel(self.item["text"])
            t.setWordWrap(True)
            t.setTextInteractionFlags(Qt.TextSelectableByMouse)
            col.addWidget(t)
        else:
            col.addWidget(self._title(2))
        if self.item.get("subtitle"):
            col.addWidget(CaptionLabel(self.item["subtitle"]))
        self._progress_widgets(col)
        lay.addLayout(col, 1)
        lay.addLayout(self._actions(True))

    def _build_grid(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)
        w = self.view.grid_w - 40
        if self.item.get("text"):
            t = BodyLabel(self.item["text"])
            t.setWordWrap(True)
            t.setMaximumHeight(t.fontMetrics().lineSpacing() * 6 + 2)
            t.setToolTip(self.item["text"][:600])
            lay.addWidget(t, 1, Qt.AlignTop)
        else:
            wide = self.item.get("thumb_ratio") == "wide"
            self.wide = wide
            self.thumb = Thumb(self.item, w, int(w * 9 / 16) if wide else int(w * 0.62), 10, self.view.caller)
            lay.addWidget(self.thumb, 0, Qt.AlignHCenter)
            lay.addWidget(self._title(2))
        if self.item.get("subtitle"):
            s = CaptionLabel(self.item["subtitle"])
            s.setWordWrap(True)
            lay.addWidget(s)
        self._progress_widgets(lay)
        lay.addStretch(1)
        row = self._actions(False, small=True)
        row.addStretch(1)
        lay.addLayout(row)

    def _build_icons(self):
        self.setFixedSize(124, 146)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 10, 8, 8)
        lay.setSpacing(6)
        if self.item.get("text"):
            from ui import emoji_pixmap
            th = QLabel()
            th.setAlignment(Qt.AlignCenter)
            th.setPixmap(emoji_pixmap("memo", 56))
            lay.addWidget(th, 0, Qt.AlignHCenter)
            cap = CaptionLabel(" ".join(self.item["text"].split()[:6]))
        else:
            lay.addWidget(Thumb(self.item, 92, 92, 12, self.view.caller), 0, Qt.AlignHCenter)
            cap = CaptionLabel(self.item.get("title", ""))
        cap.setWordWrap(True)
        cap.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        cap.setMaximumHeight(cap.fontMetrics().lineSpacing() * 2 + 2)
        lay.addWidget(cap)
        self.bar = ProgressBar()
        self.bar.setRange(0, 1000)
        lay.addWidget(self.bar)
        self.setToolTip((self.item.get("text") or self.item.get("title", ""))[:400] +
                        ("\n" + self.item["subtitle"] if self.item.get("subtitle") else "") +
                        "\n(کلیک راست: گزینه‌ها)")
        self.installEventFilter(ToolTipFilter(self, 400))

    def _build_text(self):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 4, 8, 4)
        lay.setSpacing(10)
        text = self.item.get("text") or self.item.get("title", "")
        t = BodyLabel(" ".join(text.split()))
        t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        t.setToolTip(text[:600])
        lay.addWidget(t, 3)
        if self.item.get("subtitle"):
            s = CaptionLabel(self.item["subtitle"])
            s.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            lay.addWidget(s, 2)
        self.status = CaptionLabel("")
        lay.addWidget(self.status)
        lay.addLayout(self._actions(False, small=True))
        self.setFixedHeight(42)

    def prepare(self, tile_w):
        th = getattr(self, "thumb", None)
        if th is not None and self.mode == "grid":
            w = tile_w - 20
            th.set_box(w, int(w * 9 / 16) if self.wide else int(w * 0.62))
            self.layout().activate()

    # ---------- behaviour
    def update_progress(self):
        it = self.item
        running = it.get("state") in ("running", "queued")
        if self.bar is not None:
            self.bar.setVisible(running)
            self.bar.setValue(int(it.get("progress", 0)))
        if self.status is not None:
            st = it.get("status", "")
            self.status.setText(st)
            self.status.setVisible(bool(st))

    def menu(self, pos):
        m = RoundMenu(parent=self)
        for icon, tip, fn, _p in self.item.get("actions", []):
            m.addAction(Action(icon, tip, triggered=lambda _=False, fn=fn: fn()))
        if self.item.get("text"):
            pass
        m.exec(self.mapToGlobal(pos))

    def mouseDoubleClickEvent(self, e):
        if self.item.get("open"):
            self.item["open"]()
        super().mouseDoubleClickEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if self.mode == "icons" and e.button() == Qt.LeftButton and self.item.get("open"):
            self.item["open"]()


class CollectionView(QWidget):
    """Header (title, count, search, sort, view buttons) + items in the chosen view."""

    def __init__(self, cfg, save, name, title, emoji=None, sorts=None, search=False, empty_text="",
                 caller=None, grid_w=220, default_mode="list"):
        super().__init__()
        self.cfg, self.save, self.name = cfg, save, name
        self.caller = caller or (lambda f: f())
        self.grid_w = grid_w
        self.items = []
        self.tiles = {}
        st = cfg.get("view_" + name) or {}
        self.mode = st.get("mode", default_mode)
        self.sorts = sorts or [("new", "جدیدترین", lambda i: i.get("time", ""), True),
                               ("old", "قدیمی‌ترین", lambda i: i.get("time", ""), False),
                               ("name", "نام (الف تا ی)", lambda i: (i.get("title") or i.get("text") or "").lower(), False)]
        self.sort = st.get("sort", self.sorts[0][0])
        self.query = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(6)
        if emoji:
            from ui import Emoji
            head.addWidget(Emoji(emoji, 26))
        head.addWidget(SubtitleLabel(title))
        self.count = CaptionLabel("")
        head.addWidget(self.count, 0, Qt.AlignBottom)
        head.addStretch(1)
        self.extra = QHBoxLayout()
        head.addLayout(self.extra)
        if search:
            self.search = SearchLineEdit()
            self.search.setPlaceholderText("جست‌وجو...")
            self.search.setFixedWidth(200)
            self.search.textChanged.connect(self._on_search)
            head.addWidget(self.search)
        self.sort_box = ComboBox()
        for k, label, _f, _r in self.sorts:
            self.sort_box.addItem(label, userData=k)
        keys = [s[0] for s in self.sorts]
        self.sort_box.setCurrentIndex(keys.index(self.sort) if self.sort in keys else 0)
        self.sort_box.currentIndexChanged.connect(self._on_sort)
        self.sort_box.setMinimumWidth(130)
        head.addWidget(self.sort_box)
        self.mode_btns = {}
        for k, icon, tip in MODES:
            b = TransparentToggleToolButton(icon)
            b.setToolTip("نمایش " + tip)
            b.installEventFilter(ToolTipFilter(b))
            b.clicked.connect(lambda _=False, k=k: self.set_mode(k))
            self.mode_btns[k] = b
            head.addWidget(b)
        root.addLayout(head)

        self.body = QWidget()
        self.body.setLayoutDirection(Qt.RightToLeft)
        root.addWidget(self.body)
        self.empty_text = empty_text
        self.empty = BodyLabel(empty_text)
        self.empty.setWordWrap(True)
        self.empty.setTextColor(QColor(120, 120, 120), QColor(160, 160, 160))
        root.addWidget(self.empty)
        self._layout = None
        self._sync_buttons()

    # ---------- state
    def _persist(self):
        self.cfg["view_" + self.name] = {"mode": self.mode, "sort": self.sort}
        self.save()

    def _sync_buttons(self):
        for k, b in self.mode_btns.items():
            b.setChecked(k == self.mode)

    def set_mode(self, mode):
        self.mode = mode
        self._sync_buttons()
        self._persist()
        self.render()

    def _on_sort(self, i):
        self.sort = self.sort_box.itemData(i)
        self._persist()
        self.render()

    def _on_search(self, t):
        self.query = t.strip()
        self.render()

    # ---------- items
    def set_items(self, items):
        self.items = list(items)
        self.render()

    def update_item(self, key):
        """Refresh one tile's progress/status in place (cheap)."""
        t = self.tiles.get(key)
        if t is not None:
            try:
                t.update_progress()
            except RuntimeError:
                pass

    def rebuild_item(self, key):
        self.render()

    def _visible(self):
        q = self.query
        items = [i for i in self.items if not q or q in (i.get("title", "") + " " + i.get("text", "") + " " +
                                                         i.get("subtitle", ""))]
        for k, _l, f, rev in self.sorts:
            if k == self.sort:
                # running/queued always first
                items.sort(key=f, reverse=rev)
                items.sort(key=lambda i: 0 if i.get("state") in ("running", "queued") else 1)
                break
        return items

    def render(self):
        old = self.body.layout()
        if old is not None:
            while old.count():
                it = old.takeAt(0)
                w = it.widget()
                if w:
                    w.setParent(None)
                    w.deleteLater()
            QWidget().setLayout(old)       # detach the old layout
        self.tiles = {}
        if self.mode in ("grid", "icons"):
            lay = GridFlow(self.body, self.grid_w if self.mode == "grid" else 124, 10, stretch=self.mode == "grid")
            lay.setContentsMargins(0, 0, 0, 0)
        else:
            lay = QVBoxLayout(self.body)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(6 if self.mode == "text" else 8)
        items = self._visible()
        for it in items:
            t = Tile(self, it, self.mode)
            self.tiles[it.get("key")] = t
            lay.addWidget(t)
        n = len(self.items)
        from ui import fa_digits
        self.count.setText(fa_digits(f"({n})") if n else "")
        self.empty.setVisible(not items)
        self.body.setVisible(bool(items))
        self.empty.setText("چیزی پیدا نشد." if (self.query and self.items) else self.empty_text)
        self.body.updateGeometry()


from PySide6.QtCore import QRect, QPoint
from PySide6.QtWidgets import QLayout


class GridFlow(QLayout):
    """Flow layout that starts from the right in RTL and stretches tiles so each row fills the width."""

    def __init__(self, parent=None, tile_w=220, spacing=10, stretch=True):
        super().__init__(parent)
        self._items = []
        self.tile_w, self.sp, self.stretch = tile_w, spacing, stretch

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        return QSize(self.tile_w, 0)

    def _do(self, rect, test):
        W = rect.width()
        cols = max(1, (W + self.sp) // (self.tile_w + self.sp))
        tw = (W - self.sp * (cols - 1)) // cols if self.stretch else self.tile_w
        rtl = self.parentWidget() is not None and self.parentWidget().layoutDirection() == Qt.RightToLeft
        heights = []
        for it in self._items:
            w = it.widget()
            if w is not None and self.stretch:
                if w.width() != tw or not test:
                    w.setFixedWidth(tw)
                if hasattr(w, "prepare"):
                    w.prepare(tw)
            h = it.sizeHint().height() if w is None else max(w.minimumSizeHint().height(), w.sizeHint().height(),
                                                            w.minimumHeight())
            if w is not None and w.maximumHeight() < h:
                h = w.maximumHeight()
            heights.append(h)
        y = rect.y()
        row_h = 0
        for n, it in enumerate(self._items):
            c = n % cols
            if c == 0:
                if n:
                    y += row_h + self.sp
                row_h = max(heights[n:n + cols])      # tiles in one row share a height
            x = rect.x() + c * (tw + self.sp)
            if rtl:
                x = rect.x() + W - (c + 1) * tw - c * self.sp
            if not test:
                it.setGeometry(QRect(QPoint(x, y), QSize(tw, row_h)))
        return y + row_h - rect.y()
