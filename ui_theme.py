# -*- coding: utf-8 -*-
"""ظاهر داشبوردی تایپینو: پس‌زمینهٔ یاسی، منوی کناری سفید و گرد، بنر بنفش و کارت‌های سفید سایه‌دار."""
import os
import time

from PySide6.QtCore import Qt, QRectF, QSize, Signal, QPointF
from PySide6.QtGui import (QColor, QPainter, QPainterPath, QLinearGradient, QRadialGradient, QFont, QPen,
                           QIcon, QPixmap)
from PySide6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QAbstractButton,
                               QPushButton, QGraphicsDropShadowEffect, QApplication, QSizePolicy)

from qfluentwidgets import (isDarkTheme, themeColor, CardWidget, SimpleCardWidget, PrimaryPushButton,
                            CaptionLabel, StrongBodyLabel, BodyLabel)

import core

VIOLET = "#6C5CE7"
BG_LIGHT, BG_DARK = QColor("#F3F1FC"), QColor("#121019")
PANEL_LIGHT, PANEL_DARK = QColor(255, 255, 255), QColor(30, 27, 42)
CARD_LIGHT, CARD_DARK = QColor(255, 255, 255), QColor(33, 30, 47)
TILE_COLORS = ["#7C6CF2", "#FF8A3D", "#F2558E", "#22B8A7", "#3B8BF5", "#F5B722"]


def family():
    return QApplication.font().family()


def font(size, bold=False):
    f = QFont(family(), size)
    f.setBold(bold)
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


def emoji_pm(name, size):
    return QIcon(core.resource(f"emoji/{name}.png")).pixmap(size, size)


def shadow(w, blur=28, alpha=28, dy=6):
    """A soft violet shadow under a card (lighter in dark mode)."""
    eff = QGraphicsDropShadowEffect(w)
    eff.setBlurRadius(blur)
    eff.setOffset(0, dy)
    eff.setColor(QColor(60, 40, 160, alpha))
    w.setGraphicsEffect(eff)
    return eff


# ------------------------------------------------------------------ cards everywhere
def patch_cards():
    """White, rounder cards in light mode and deep-violet cards in dark mode, app-wide."""
    def normal(self):
        return CARD_DARK if isDarkTheme() else CARD_LIGHT

    def hover(self):
        return QColor(40, 36, 57) if isDarkTheme() else QColor(250, 249, 255)

    def pressed(self):
        return QColor(36, 33, 52) if isDarkTheme() else QColor(244, 242, 254)

    CardWidget._normalBackgroundColor = normal
    CardWidget._hoverBackgroundColor = hover
    CardWidget._pressedBackgroundColor = pressed
    SimpleCardWidget._normalBackgroundColor = normal
    SimpleCardWidget._hoverBackgroundColor = normal
    SimpleCardWidget._pressedBackgroundColor = normal
    orig = CardWidget.__init__

    def init(self, *a, **k):
        orig(self, *a, **k)
        self._borderRadius = 14
    CardWidget.__init__ = init


# ------------------------------------------------------------------ small pieces
class IconTile(QWidget):
    """A 3D emoji on a rounded, softly tinted square."""

    def __init__(self, emoji, color=VIOLET, size=46, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.color = QColor(color)
        self.pm = emoji_pm(emoji, int(size * 0.66))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self.color)
        c.setAlpha(60 if isDarkTheme() else 34)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(self.rect()), 13, 13)
        s = self.pm.deviceIndependentSize()
        p.drawPixmap(QPointF((self.width() - s.width()) / 2, (self.height() - s.height()) / 2), self.pm)


class Pill(QWidget):
    """A coloured status pill like «● آماده»."""

    def __init__(self, text="", color="#2EA043", parent=None):
        super().__init__(parent)
        self.text, self.color = text, QColor(color)
        self.setFixedHeight(28)
        self._fit()

    def set(self, text, color):
        self.text, self.color = text, QColor(color)
        self._fit()
        self.update()

    def _fit(self):
        from PySide6.QtGui import QFontMetrics
        self.setFixedWidth(QFontMetrics(font(9, True)).horizontalAdvance(self.text) + 40)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.color)
        p.drawRoundedRect(QRectF(self.rect()), 14, 14)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(self.width() - 15, self.height() / 2), 3.5, 3.5)
        p.setPen(QColor(255, 255, 255))
        p.setFont(font(9, True))
        p.drawText(QRectF(8, 0, self.width() - 32, self.height()), Qt.AlignCenter, self.text)


class SoftBar(QWidget):
    """A rounded progress bar in two segments, like the 'achievement' card of the reference."""

    def __init__(self, color=VIOLET, parent=None):
        super().__init__(parent)
        self.value, self.color = 0.0, QColor(color)
        self.setFixedHeight(8)

    def set_value(self, v):
        self.value = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 22) if isDarkTheme() else QColor(236, 233, 250))
        r = QRectF(self.rect())
        p.drawRoundedRect(r, 4, 4)
        if self.value > 0:
            w = max(8.0, r.width() * self.value)
            p.setBrush(self.color)
            p.drawRoundedRect(QRectF(r.right() - w, 0, w, r.height()), 4, 4)     # fills from the right (RTL)


class Avatar(QWidget):
    def __init__(self, name, size=40, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.letter = (name or "؟").strip()[:1]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#FFB36B"))
        g.setColorAt(1, QColor("#F2558E"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        p.setPen(QColor(255, 255, 255))
        p.setFont(font(13, True))
        p.drawText(QRectF(self.rect()), Qt.AlignCenter, self.letter)


def hero_button(text, solid=False):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    b.setFont(font(10, True))
    if solid:
        b.setStyleSheet("QPushButton{color:#5B4BD6;background:white;border:none;border-radius:11px;padding:9px 20px}"
                        "QPushButton:hover{background:#F1EEFF}QPushButton:disabled{color:#A9A0E8}")
    else:
        b.setStyleSheet("QPushButton{color:white;background:rgba(255,255,255,30);border:1.5px solid rgba(255,255,255,170);"
                        "border-radius:11px;padding:8px 20px}QPushButton:hover{background:rgba(255,255,255,55)}"
                        "QPushButton:disabled{color:rgba(255,255,255,120);border-color:rgba(255,255,255,80)}")
    return b


class Hero(QWidget):
    """The purple welcome banner: title, subtitle, buttons, and a big 3D illustration."""

    def __init__(self, title, subtitle, emoji, side_emoji=None, height=196, parent=None):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setLayoutDirection(Qt.RightToLeft)
        self.emoji_pm = emoji_pm(emoji, int(height * 0.78))
        self.side_pm = emoji_pm(side_emoji, int(height * 0.36)) if side_emoji else None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(34, 24, 34, 24)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.top = QHBoxLayout()
        self.top.setSpacing(8)
        self.top.addStretch(1)
        col.addLayout(self.top)
        self.title = QLabel(title)
        self.title.setFont(font(19, True))
        self.title.setStyleSheet("color:white;background:transparent")
        self.sub = QLabel(subtitle)
        self.sub.setFont(font(10))
        self.sub.setWordWrap(True)
        self.sub.setStyleSheet("color:rgba(255,255,255,215);background:transparent")
        for l in (self.title, self.sub):
            l.setAlignment(Qt.AlignAbsolute | Qt.AlignRight | Qt.AlignVCenter)
        col.addWidget(self.title)
        col.addWidget(self.sub)
        col.addSpacing(8)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(10)
        col.addLayout(self.buttons)
        col.addStretch(1)
        lay.addLayout(col, 1)
        lay.addSpacing(int(height * 0.95))       # room for the illustration on the left

    def add_button(self, b):
        self.buttons.insertWidget(self.buttons.count(), b)
        return b

    def finish(self):
        self.buttons.addStretch(1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 22, 22)
        p.setClipPath(path)
        c = QColor(themeColor())
        g = QLinearGradient(r.topRight(), r.bottomLeft())
        g.setColorAt(0, c.lighter(128))
        g.setColorAt(1, c.darker(108))
        p.fillPath(path, g)
        p.setPen(Qt.NoPen)
        # soft blobs
        rg = QRadialGradient(QPointF(r.width() * 0.18, r.height() * 1.05), r.height() * 0.95)
        rg.setColorAt(0, QColor(255, 255, 255, 60))
        rg.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(rg)
        p.drawEllipse(QPointF(r.width() * 0.18, r.height() * 1.05), r.height() * 0.95, r.height() * 0.95)
        p.setBrush(QColor(255, 255, 255, 18))
        p.drawEllipse(QPointF(r.width() * 0.62, -r.height() * 0.25), r.height() * 0.6, r.height() * 0.6)
        # little rings and dots
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#FFC94D"), 2.4))
        p.drawEllipse(QPointF(r.width() * 0.40, r.height() * 0.20), 6, 6)
        p.drawEllipse(QPointF(r.width() * 0.06, r.height() * 0.22), 5, 5)
        p.setPen(Qt.NoPen)
        for x, y, rad, col in ((0.33, 0.78, 3.5, "#7FE3FF"), (0.47, 0.88, 2.5, "#FF9EC7"), (0.27, 0.30, 2.5, "#FFFFFF")):
            p.setBrush(QColor(col))
            p.drawEllipse(QPointF(r.width() * x, r.height() * y), rad, rad)
        # illustrations
        s = self.emoji_pm.deviceIndependentSize()
        p.setClipping(False)
        p.drawPixmap(QPointF(34, (r.height() - s.height()) / 2 + 4), self.emoji_pm)
        if self.side_pm:
            s2 = self.side_pm.deviceIndependentSize()
            p.drawPixmap(QPointF(34 + s.width() * 0.78, r.height() - s2.height() - 16), self.side_pm)


class SectionTitle(QWidget):
    """«عنوان  ·········  دیدن همه»"""

    def __init__(self, text, action_text=None, on_action=None, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        t = StrongBodyLabel(text)
        t.setFont(font(12, True))
        lay.addWidget(t)
        lay.addStretch(1)
        if action_text:
            b = QPushButton(action_text)
            b.setCursor(Qt.PointingHandCursor)
            b.setFont(font(8))
            b.setStyleSheet("QPushButton{color:#8C86A8;background:transparent;border:none}"
                            "QPushButton:hover{color:%s}" % VIOLET)
            if on_action:
                b.clicked.connect(on_action)
            lay.addWidget(b)


# ------------------------------------------------------------------ sidebar
class NavButton(QAbstractButton):
    def __init__(self, emoji, text, parent=None):
        super().__init__(parent)
        self.pm = emoji_pm(emoji, 22)
        self.setText(text)
        self.setCheckable(True)
        self.setFixedHeight(44)
        self.setCursor(Qt.PointingHandCursor)
        self.hover = False
        self.badge = False

    def enterEvent(self, e):
        self.hover = True
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        dark = isDarkTheme()
        acc = QColor(themeColor())
        r = QRectF(self.rect()).adjusted(12, 2, -12, -2)
        p.setPen(Qt.NoPen)
        if self.isChecked():
            bg = QColor(acc)
            bg.setAlpha(55 if dark else 30)
            p.setBrush(bg)
            p.drawRoundedRect(r, 12, 12)
            p.setBrush(acc)
            p.drawRoundedRect(QRectF(self.width() - 4, 10, 4, self.height() - 20), 2, 2)
        elif self.hover:
            p.setBrush(QColor(255, 255, 255, 12) if dark else QColor(108, 92, 231, 14))
            p.drawRoundedRect(r, 12, 12)
        p.drawPixmap(QPointF(r.right() - 14 - 22, (self.height() - 22) / 2), self.pm)
        if self.isChecked():
            col = acc.lighter(150) if dark else acc
        else:
            col = QColor(205, 202, 222) if dark else QColor(92, 88, 112)
        p.setPen(col)
        p.setFont(font(10, self.isChecked()))
        p.drawText(QRectF(r.left() + 10, 0, r.width() - 56, self.height()),
                   Qt.AlignVCenter | Qt.AlignRight | Qt.AlignAbsolute, self.text())
        if self.badge:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#F04B5A"))
            p.drawEllipse(QPointF(r.left() + 16, self.height() / 2), 4.5, 4.5)


class Sidebar(QFrame):
    """White rounded side panel: logo, page buttons, an update card and the bottom pages."""
    pageClicked = Signal(object)

    def __init__(self, version, parent=None):
        super().__init__(parent)
        self.setFixedWidth(236)
        self.setLayoutDirection(Qt.RightToLeft)
        self.buttons = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 22, 0, 16)
        lay.setSpacing(3)
        logo = QHBoxLayout()
        logo.setContentsMargins(22, 0, 22, 0)
        logo.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(QIcon(core.resource("icon.ico")).pixmap(36, 36))
        ic.setFixedSize(36, 36)
        name = QLabel("تایپینو")
        name.setFont(font(15, True))
        self.name = name
        logo.addWidget(ic)
        logo.addWidget(name)
        logo.addStretch(1)
        lay.addLayout(logo)
        lay.addSpacing(22)
        self.top = QVBoxLayout()
        self.top.setSpacing(3)
        lay.addLayout(self.top)
        lay.addStretch(1)
        # update / version card
        self.card = QFrame()
        self.card.setObjectName("sideCard")
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(8)
        self.card_emoji = QLabel()
        self.card_emoji.setPixmap(emoji_pm("rocket", 40))
        self.card_emoji.setAlignment(Qt.AlignCenter)
        self.card_text = QLabel()
        self.card_text.setFont(font(9))
        self.card_text.setAlignment(Qt.AlignCenter)
        self.card_text.setWordWrap(True)
        self.card_btn = PrimaryPushButton("به‌روزرسانی")
        cl.addWidget(self.card_emoji)
        cl.addWidget(self.card_text)
        cl.addWidget(self.card_btn)
        cw = QHBoxLayout()
        cw.setContentsMargins(16, 0, 16, 0)
        cw.addWidget(self.card)
        lay.addLayout(cw)
        lay.addSpacing(10)
        self.bottom = QVBoxLayout()
        self.bottom.setSpacing(3)
        lay.addLayout(self.bottom)
        self.version = version
        self.set_update(False)
        shadow(self, 36, 22, 4)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        n, H = len(self.buttons), self.height()
        if H >= 96 + n * 47 + 196:
            h, card = 44, True
        elif H >= 96 + n * 42 + 196:
            h, card = 39, True
        else:
            h, card = (39 if H < 96 + n * 47 else 44), False
        self.card.setVisible(card)
        for b in self.buttons.values():
            b.setFixedHeight(h)

    def add(self, page, emoji, text, bottom=False):
        b = NavButton(emoji, text)
        b.clicked.connect(lambda: self.pageClicked.emit(page))
        (self.bottom if bottom else self.top).addWidget(b)
        self.buttons[page] = b
        return b

    def set_current(self, page):
        for p, b in self.buttons.items():
            b.setChecked(p is page)

    def set_update(self, pending, new_version=None):
        v = core.fa_digits(self.version) if hasattr(core, "fa_digits") else self.version
        if pending:
            self.card_text.setText(f"نسخهٔ تازهٔ تایپینو آماده است{(' (' + new_version + ')') if new_version else ''}")
            self.card_btn.setText("نصب نسخهٔ جدید")
        else:
            self.card_text.setText(f"تایپینو نسخهٔ {v}\nبرای امکانات تازه سر بزن")
            self.card_btn.setText("به‌روزرسانی")
        self.restyle()

    def restyle(self):
        dark = isDarkTheme()
        self.name.setStyleSheet(f"color:{'#F1EFFA' if dark else '#24213A'};background:transparent")
        self.card_text.setStyleSheet(f"color:{'#BDB8D6' if dark else '#6B6684'};background:transparent")
        self.card.setStyleSheet("#sideCard{background:%s;border-radius:16px}" % ("#2A2640" if dark else "#F5F3FE"))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(PANEL_DARK if isDarkTheme() else PANEL_LIGHT)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0, 0, 0, 0), 20, 20)


def greeting(now=None):
    h = (now or time.localtime()).tm_hour
    if 5 <= h < 12:
        return "صبح بخیر"
    if 12 <= h < 17:
        return "ظهر بخیر"
    if 17 <= h < 21:
        return "عصر بخیر"
    return "شب بخیر"


def user_name(cfg):
    n = (cfg.get("user_name") or "").strip()
    if n:
        return n
    try:
        return os.environ.get("USERNAME") or os.getlogin()
    except Exception:
        return ""


def page_hero(area, lay, title, sub, emoji, side=None, height=184):
    """Swap a page's plain title for the purple banner; returns the hero (its .sub is the intro label)."""
    while area.head.count():
        it = area.head.takeAt(0)
        if it.widget():
            it.widget().hide()
    hero = Hero(title, sub, emoji, side, height)
    hero.title.setFont(font(18, True))
    hero.finish()
    shadow(hero, 34, 55, 10)
    lay.addWidget(hero)
    return hero


class SoftRow(QFrame):
    """A row on a pale tinted background that follows the theme at paint time."""

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 10) if isDarkTheme() else QColor("#F7F6FD"))
        p.drawRoundedRect(QRectF(self.rect()), 12, 12)
