"""Light and dark themes: design tokens, one app-wide stylesheet, palette and icons.

Every colour in the UI comes from a :class:`Tokens` instance. Widgets never
hard-code colours; they set a dynamic ``role`` property (``role="danger"``,
``role="primary"`` …) that the global stylesheet styles, or ask
:func:`color` for a token at paint time.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass, fields
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QIcon,
    QIconEngine,
    QImage,
    QPainter,
    QPalette,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QWidget

SYSTEM = "system"
LIGHT = "light"
DARK = "dark"
MODES = {SYSTEM: "Follow system", LIGHT: "Light", DARK: "Dark"}


@dataclass(frozen=True)
class Tokens:
    name: str
    background: str  # window / content area
    surface: str  # cards, inputs, tables
    surface_alt: str  # hover, alternate rows, header strips
    sidebar: str
    sidebar_text: str
    sidebar_muted: str
    sidebar_hover: str
    sidebar_active: str
    sidebar_active_text: str
    border: str
    border_strong: str
    text: str
    muted: str
    accent: str  # fill of primary buttons, selection, progress
    accent_hover: str
    accent_text: str  # accent used as text/icon colour on a surface
    on_accent: str  # text on an accent or danger fill
    selection: str  # selected table row (text stays `text`)
    success: str
    warning: str
    danger: str  # danger as text on a surface
    danger_fill: str  # fill of destructive buttons
    danger_soft: str  # banner background
    focus: str
    # Tinted stat cards: a soft background, a slightly stronger border and an
    # accent for the small icon and label. See TINTS.
    green_bg: str
    green_border: str
    green_text: str
    amber_bg: str
    amber_border: str
    amber_text: str
    red_bg: str
    red_border: str
    red_text: str
    blue_bg: str
    blue_border: str
    blue_text: str
    violet_bg: str
    violet_border: str
    violet_text: str
    teal_bg: str
    teal_border: str
    teal_text: str
    slate_bg: str
    slate_border: str
    slate_text: str


LIGHT_TOKENS = Tokens(
    name=LIGHT,
    background="#f3f5f9",
    surface="#ffffff",
    surface_alt="#f3f6fa",
    sidebar="#15203a",
    sidebar_text="#c7d0e2",
    sidebar_muted="#8b97b0",
    sidebar_hover="#1f2c4a",
    sidebar_active="#2b4c85",
    sidebar_active_text="#ffffff",
    border="#dde3ec",
    border_strong="#c3ccd9",
    text="#1a2233",
    muted="#5a6478",
    accent="#2c62d6",
    accent_hover="#2453b8",
    accent_text="#2357c7",
    on_accent="#ffffff",
    selection="#dce7fb",
    success="#17783f",
    warning="#9a5a00",
    danger="#c0322b",
    danger_fill="#c0322b",
    danger_soft="#fdeceb",
    focus="#2c62d6",
    green_bg="#ebf7f0",
    green_border="#b3dec5",
    green_text="#156b38",
    amber_bg="#fdf4e3",
    amber_border="#efd096",
    amber_text="#86500a",
    red_bg="#fdeeed",
    red_border="#f2c1bd",
    red_text="#b02c25",
    blue_bg="#ecf2fd",
    blue_border="#bcd0f5",
    blue_text="#2153c0",
    violet_bg="#f3effd",
    violet_border="#d4c6f3",
    violet_text="#6338bd",
    teal_bg="#e8f6f6",
    teal_border="#acdbdb",
    teal_text="#0d6767",
    slate_bg="#f1f3f7",
    slate_border="#d3d9e3",
    slate_text="#4f5c71",
)

DARK_TOKENS = Tokens(
    name=DARK,
    background="#15171b",
    surface="#1e2126",
    surface_alt="#252930",
    sidebar="#1a1c21",
    sidebar_text="#c3c9d3",
    sidebar_muted="#8a929f",
    sidebar_hover="#23262d",
    sidebar_active="#24406b",
    sidebar_active_text="#ffffff",
    border="#2f343c",
    border_strong="#3d434d",
    text="#e5e8ed",
    muted="#a0a8b5",
    accent="#3567d0",
    accent_hover="#4174de",
    accent_text="#80a9ff",
    on_accent="#ffffff",
    selection="#243a5e",
    success="#55c98f",
    warning="#e6ac4a",
    danger="#f27a72",
    danger_fill="#b9342d",
    danger_soft="#3a2224",
    focus="#5b8cf0",
    green_bg="#152a1f",
    green_border="#2b5c40",
    green_text="#62d69d",
    amber_bg="#2d2414",
    amber_border="#6b5224",
    amber_text="#ebb65e",
    red_bg="#311c1d",
    red_border="#6e3535",
    red_text="#f68c84",
    blue_bg="#172438",
    blue_border="#30507f",
    blue_text="#8fb5ff",
    violet_bg="#221c37",
    violet_border="#4d3f7d",
    violet_text="#bba5ff",
    teal_bg="#122a2b",
    teal_border="#2a5e60",
    teal_text="#62d2d1",
    slate_bg="#1f232a",
    slate_border="#3b414b",
    slate_text="#a9b2bf",
)


TINTS = ("green", "amber", "red", "blue", "violet", "teal", "slate")
"""Card tints. Meaning stays fixed: green good, amber attention, red problem;
blue, violet and teal neutral information; slate "nothing to say yet"."""


def tokens_for(name: str) -> Tokens:
    return DARK_TOKENS if name == DARK else LIGHT_TOKENS


# -- stylesheet -------------------------------------------------------------


def indicator_images(t: Tokens) -> dict[str, str]:
    """Write the check box tick and dash in the theme's colour; return their QSS paths."""
    folder = Path(tempfile.gettempdir()) / f"yabackup-theme-{os.getpid()}"
    folder.mkdir(parents=True, exist_ok=True)
    images = {}
    for key, name in (("check", "check"), ("partial", "minus")):
        svg = _svg(name).replace("currentColor", t.on_accent).replace(
            'stroke-width="2"', 'stroke-width="3.5"'
        )
        path = folder / f"{name}-{t.name}.svg"
        path.write_text(svg, encoding="utf-8")
        images[key] = path.as_posix()
    return images


def stylesheet(t: Tokens, images: dict[str, str] | None = None) -> str:
    images = images or indicator_images(t)
    return f"""
QMainWindow, QDialog {{ background: {t.background}; }}
QWidget#Content {{ background: {t.background}; }}
QWidget {{ color: {t.text}; }}
QToolTip {{
    background: {t.surface}; color: {t.text}; border: 1px solid {t.border_strong};
    padding: 4px 6px; border-radius: 4px;
}}

/* -- sidebar ----------------------------------------------------------- */
QFrame#Sidebar {{ background: {t.sidebar}; border: none; }}
QFrame#Sidebar QLabel {{ color: {t.sidebar_text}; background: transparent; }}
QLabel#SidebarTitle {{ font-size: 18px; font-weight: 700; color: {t.sidebar_active_text}; }}
QFrame#Sidebar QLabel[role="muted"] {{ color: {t.sidebar_muted}; font-size: 11px; }}
QToolButton#NavButton {{
    color: {t.sidebar_text}; background: transparent; border: none;
    border-radius: 8px; padding: 9px 12px; text-align: left;
}}
QToolButton#NavButton:hover {{ background: {t.sidebar_hover}; }}
QToolButton#NavButton:checked {{
    background: {t.sidebar_active}; color: {t.sidebar_active_text}; font-weight: 600;
}}
QToolButton#NavButton:focus {{ border: 1px solid {t.focus}; }}
QToolButton#CollapseButton {{
    background: transparent; border: none; border-radius: 6px; padding: 4px;
}}
QToolButton#CollapseButton:hover {{ background: {t.sidebar_hover}; }}
QToolButton#CollapseButton:focus {{ border: 1px solid {t.focus}; }}

/* -- page chrome --------------------------------------------------------- */
QLabel[role="title"] {{ font-size: 24px; font-weight: 700; }}
QLabel[role="cardtitle"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="statvalue"] {{ font-size: 26px; font-weight: 700; color: {t.text}; }}
QLabel[role="tintlabel"] {{ font-weight: 600; }}
QFrame#Card QLabel[role="stepnumber"] {{
    color: {t.accent_text}; background: {t.blue_bg}; border: 1px solid {t.blue_border};
    border-radius: 11px; font-weight: 700; font-size: 12px;
}}
QFrame#Separator {{ background: {t.border}; border: none; }}
QToolButton#StepButton {{ background: transparent; border: 1px solid transparent; padding: 6px; }}
QToolButton#StepButton:hover {{ background: {t.surface_alt}; border-color: {t.border}; }}
QToolButton#StepButton:focus {{ border: 1px solid {t.focus}; }}
QLabel[role="muted"] {{ color: {t.muted}; }}
QLabel[role="success"] {{ color: {t.success}; }}
QLabel[role="warning"] {{ color: {t.warning}; }}
QLabel[role="danger"] {{ color: {t.danger}; }}
QLabel#StatusLine {{ color: {t.muted}; }}
QFrame#TopBar {{ border: none; border-bottom: 1px solid {t.border}; }}
QFrame#Card {{
    background: {t.surface}; border: 1px solid {t.border}; border-radius: 10px;
}}
QFrame#Card QLabel {{ background: transparent; }}
{_tint_rules(t)}
QFrame[role="banner-danger"] {{
    background: {t.danger_soft}; border: 1px solid {t.danger}; border-radius: 8px;
}}
QFrame[role="banner-danger"] QLabel {{ color: {t.text}; background: transparent; }}
QFrame#ProgressCard {{
    background: {t.surface}; border: 1px solid {t.border}; border-radius: 10px;
}}

/* -- buttons ------------------------------------------------------------- */
QPushButton {{
    background: {t.surface}; color: {t.text}; border: 1px solid {t.border_strong};
    border-radius: 6px; padding: 6px 14px; min-height: 18px;
}}
QPushButton:hover {{ background: {t.surface_alt}; }}
QPushButton:pressed {{ background: {t.border}; }}
QPushButton:focus {{ border: 1px solid {t.focus}; }}
QPushButton:disabled {{ color: {t.muted}; background: {t.surface_alt}; border-color: {t.border}; }}
QPushButton[role="primary"] {{
    background: {t.accent}; color: {t.on_accent}; border: 1px solid {t.accent}; font-weight: 600;
}}
QPushButton[role="primary"]:hover {{ background: {t.accent_hover}; }}
QDialog QPushButton:default {{
    background: {t.accent}; color: {t.on_accent}; border: 1px solid {t.accent}; font-weight: 600;
}}
QDialog QPushButton:default:hover {{ background: {t.accent_hover}; }}
QPushButton[role="primary"]:focus {{ border: 1px solid {t.focus}; }}
QPushButton[role="danger"] {{
    background: {t.surface}; color: {t.danger}; border: 1px solid {t.danger};
}}
QPushButton[role="danger"]:hover {{ background: {t.danger_fill}; color: {t.on_accent}; }}
QPushButton[role="primary"]:disabled, QPushButton[role="danger"]:disabled {{
    color: {t.muted}; background: {t.surface_alt}; border-color: {t.border};
}}
QToolButton {{
    background: {t.surface}; color: {t.text}; border: 1px solid {t.border_strong};
    border-radius: 6px; padding: 4px;
}}
QToolButton:hover {{ background: {t.surface_alt}; }}
QToolButton:focus {{ border: 1px solid {t.focus}; }}
QToolButton#HelpButton {{
    border-radius: 14px; min-width: 20px; min-height: 20px; padding: 3px;
    color: {t.muted}; font-weight: 700;
}}

/* -- inputs -------------------------------------------------------------- */
QLineEdit, QComboBox, QSpinBox, QDateTimeEdit, QPlainTextEdit, QTextEdit, QTextBrowser {{
    background: {t.surface}; color: {t.text}; border: 1px solid {t.border_strong};
    border-radius: 6px; padding: 5px 8px;
    selection-background-color: {t.accent}; selection-color: {t.on_accent};
}}
QPlainTextEdit, QTextEdit, QTextBrowser {{ padding: 6px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {t.focus};
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{
    color: {t.muted}; background: {t.surface_alt};
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {t.surface}; border: 1px solid {t.border_strong};
    selection-background-color: {t.selection}; selection-color: {t.text}; outline: none;
}}

/* -- lists, tables, trees ------------------------------------------------ */
QAbstractItemView {{
    background: {t.surface}; alternate-background-color: {t.surface_alt};
    border: 1px solid {t.border}; border-radius: 8px; outline: none;
    selection-background-color: {t.selection}; selection-color: {t.text};
}}
QFrame#Card QAbstractItemView, QFrame#Card QTextBrowser, QFrame#Card QPlainTextEdit {{
    border: 1px solid {t.border};
}}
QTableView {{ gridline-color: transparent; }}
QTableView::item, QTreeView::item, QListView::item {{ padding: 0 8px; border: none; }}
QListView::item {{ padding: 6px 8px; border-radius: 6px; }}
QTableView::item:hover, QTreeView::item:hover, QListView::item:hover {{
    background: {t.surface_alt};
}}
QTableView::item:selected, QTreeView::item:selected, QListView::item:selected {{
    background: {t.selection}; color: {t.text};
}}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{
    background: {t.surface_alt}; color: {t.muted}; border: none;
    border-bottom: 1px solid {t.border}; padding: 7px 8px;
}}
QTableCornerButton::section {{ background: {t.surface_alt}; border: none; }}

/* -- misc ---------------------------------------------------------------- */
QTabWidget::pane {{ border: 1px solid {t.border}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{
    background: transparent; color: {t.muted}; border: none;
    border-bottom: 2px solid transparent; padding: 7px 14px;
}}
QTabBar::tab:selected {{ color: {t.accent_text}; border-bottom: 2px solid {t.accent_text}; }}
QTabBar::tab:hover {{ color: {t.text}; }}
QProgressBar {{
    background: {t.surface_alt}; border: none; border-radius: 4px;
    min-height: 8px; max-height: 8px; text-align: center; color: transparent;
}}
QProgressBar::chunk {{ background: {t.accent}; border-radius: 4px; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 10px; }}
QSplitter::handle:vertical {{ height: 10px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {t.border_strong}; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {t.muted}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QMenu {{ background: {t.surface}; border: 1px solid {t.border_strong}; padding: 4px; }}
QMenu::item {{ padding: 5px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: {t.selection}; color: {t.text}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QTreeView::indicator, QListView::indicator, QTableView::indicator {{
    width: 14px; height: 14px; border: 1px solid {t.border_strong}; border-radius: 4px;
    background: {t.surface};
}}
QCheckBox::indicator:hover, QTreeView::indicator:hover {{ border-color: {t.accent_text}; }}
QCheckBox::indicator:checked, QTreeView::indicator:checked, QListView::indicator:checked,
QTableView::indicator:checked {{
    background: {t.accent}; border-color: {t.accent}; image: url({images["check"]});
}}
QCheckBox::indicator:indeterminate, QTreeView::indicator:indeterminate {{
    background: {t.accent}; border-color: {t.accent}; image: url({images["partial"]});
}}
QCheckBox::indicator:disabled {{ background: {t.surface_alt}; border-color: {t.border}; }}
QGroupBox {{ border: 1px solid {t.border}; border-radius: 8px; margin-top: 14px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {t.muted}; }}
"""


def _tint_rules(t: Tokens) -> str:
    rules = []
    for tint in TINTS:
        bg, border, text = (getattr(t, f"{tint}_{part}") for part in ("bg", "border", "text"))
        rules.append(
            f'QFrame[tint="{tint}"] {{ background: {bg}; border: 1px solid {border}; '
            f'border-radius: 10px; }}\n'
            f'QFrame[tint="{tint}"] QLabel {{ background: transparent; border: none; }}\n'
            f'QFrame[tint="{tint}"] QLabel[role="tintlabel"] {{ color: {text}; }}'
        )
    return "\n".join(rules)


def qpalette(t: Tokens) -> QPalette:
    pal = QPalette()
    role = QPalette.ColorRole
    group = QPalette.ColorGroup
    values = {
        role.Window: t.background,
        role.WindowText: t.text,
        role.Base: t.surface,
        role.AlternateBase: t.surface_alt,
        role.Text: t.text,
        role.Button: t.surface,
        role.ButtonText: t.text,
        role.BrightText: t.on_accent,
        role.Highlight: t.accent,
        role.HighlightedText: t.on_accent,
        role.ToolTipBase: t.surface,
        role.ToolTipText: t.text,
        role.PlaceholderText: t.muted,
        role.Link: t.accent_text,
        role.LinkVisited: t.accent_text,
        role.Light: t.surface,
        role.Midlight: t.surface_alt,
        role.Mid: t.border_strong,
        role.Dark: t.border_strong,
        role.Shadow: t.border_strong,
    }
    for r, value in values.items():
        pal.setColor(r, QColor(value))
    for r in (role.WindowText, role.Text, role.ButtonText):
        pal.setColor(group.Disabled, r, QColor(t.muted))
    pal.setColor(group.Disabled, role.Base, QColor(t.surface_alt))
    pal.setColor(group.Disabled, role.Button, QColor(t.surface_alt))
    return pal


# -- theme manager ----------------------------------------------------------


def system_scheme() -> str:
    hints = QGuiApplication.styleHints()
    return DARK if hints.colorScheme() == Qt.ColorScheme.Dark else LIGHT


class ThemeManager(QObject):
    """Holds the chosen mode, applies it to the app and follows the OS in System mode."""

    changed = Signal(object)  # Tokens

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self.app = app
        self.mode = SYSTEM
        self.tokens = LIGHT_TOKENS
        self.installed = False
        self.installed_style = False
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._scheme_changed)

    def resolve(self, mode: str) -> str:
        return system_scheme() if mode not in (LIGHT, DARK) else mode

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in MODES else SYSTEM
        self._apply(self.resolve(self.mode))

    def _scheme_changed(self, _scheme=None) -> None:
        if self.mode == SYSTEM:
            self._apply(system_scheme())

    def _apply(self, name: str) -> None:
        if self.installed and name == self.tokens.name:
            return
        self.tokens = tokens_for(name)
        if not self.installed_style:  # same look on Linux, macOS and Windows
            self.app.setStyle("Fusion")
            self.installed_style = True
        self.app.setPalette(qpalette(self.tokens))
        self.app.setStyleSheet(stylesheet(self.tokens))
        self.installed = True
        self.changed.emit(self.tokens)


_manager: ThemeManager | None = None


def manager() -> ThemeManager:
    """The app's theme manager (created on first use; needs a QApplication)."""
    global _manager
    app = QApplication.instance()
    if _manager is None or _manager.app is not app:
        _manager = ThemeManager(app)
    return _manager


def apply(mode: str) -> ThemeManager:
    """Apply a theme mode (system/light/dark) to the whole application."""
    theme = manager()
    theme.set_mode(mode)
    return theme


def ensure(mode: str) -> ThemeManager:
    """Apply `mode` unless a theme is already installed."""
    theme = manager()
    if not theme.installed:
        theme.set_mode(mode)
    return theme


def current() -> Tokens:
    if _manager is not None and _manager.installed and _manager.app is QApplication.instance():
        return _manager.tokens
    return LIGHT_TOKENS


def color(token: str) -> QColor:
    """A token of the current theme as a QColor, e.g. color("danger")."""
    return QColor(getattr(current(), token))


def set_role(widget: QWidget, role: str | None) -> QWidget:
    """Set the dynamic `role` property the stylesheet styles, and restyle now."""
    return _set_style_property(widget, "role", role)


def set_tint(widget: QWidget, tint: str) -> QWidget:
    """Give a frame one of the :data:`TINTS` (background, border, label colour)."""
    if tint not in TINTS:
        raise ValueError(f"unknown tint {tint!r}")
    return _set_style_property(widget, "tint", tint)


def _set_style_property(widget: QWidget, name: str, value: str | None) -> QWidget:
    if widget.property(name) == value:
        return widget
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()
    return widget


# -- icons ------------------------------------------------------------------

_svg_cache: dict[str, str] = {}


def _svg(name: str) -> str:
    if name not in _svg_cache:
        path = resources.files("yabackup.ui").joinpath("icons", f"{name}.svg")
        _svg_cache[name] = path.read_text(encoding="utf-8")
    return _svg_cache[name]


def icon_names() -> list[str]:
    folder = resources.files("yabackup.ui").joinpath("icons")
    return sorted(p.name[:-4] for p in folder.iterdir() if p.name.endswith(".svg"))


class SvgIconEngine(QIconEngine):
    """Renders a bundled line icon in a theme colour, looked up at paint time.

    Because the colour is resolved on every paint, icons follow theme switches
    without being recreated.
    """

    def __init__(self, name: str, normal: str = "text", checked: str | None = None,
                 disabled: str = "muted") -> None:
        super().__init__()
        self.name = name
        self.roles = {"normal": normal, "checked": checked or normal, "disabled": disabled}

    def _role(self, mode: QIcon.Mode, state: QIcon.State) -> str:
        if mode == QIcon.Mode.Disabled:
            return self.roles["disabled"]
        if state == QIcon.State.On:
            return self.roles["checked"]
        return self.roles["normal"]

    def _renderer(self, mode: QIcon.Mode, state: QIcon.State) -> QSvgRenderer:
        value = getattr(current(), self._role(mode, state))
        data = _svg(self.name).replace("currentColor", value)
        return QSvgRenderer(QByteArray(data.encode("utf-8")))

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode,
              state: QIcon.State) -> None:
        self._renderer(mode, state).render(painter, QRectF(rect))

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        return self.scaledPixmap(size, mode, state, 1.0)

    def scaledPixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State,
                     scale: float) -> QPixmap:
        scale = max(scale, 1.0)
        image = QImage(size * scale, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._renderer(mode, state).render(
            painter, QRectF(QPoint(0, 0), size * scale)
        )
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(scale)
        return pixmap

    def clone(self) -> QIconEngine:
        return SvgIconEngine(self.name, self.roles["normal"], self.roles["checked"],
                             self.roles["disabled"])

    def key(self) -> str:
        return "yabackup-svg"


def icon(name: str, normal: str = "text", checked: str | None = None,
         disabled: str = "muted") -> QIcon:
    """A bundled Lucide icon drawn in theme token colours (see :class:`Tokens`)."""
    _svg(name)  # fail early on a typo
    return QIcon(SvgIconEngine(name, normal, checked, disabled))


def contrast(foreground: str, background: str) -> float:
    """WCAG contrast ratio between two hex colours."""

    def luminance(value: str) -> float:
        c = QColor(value)
        channels = []
        for v in (c.redF(), c.greenF(), c.blueF()):
            channels.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
        r, g, b = channels
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    hi, lo = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def token_names() -> list[str]:
    return [f.name for f in fields(Tokens) if f.name != "name"]


__all__ = [
    "DARK", "LIGHT", "MODES", "SYSTEM", "TINTS", "Tokens", "apply", "color", "contrast", "current",
    "ensure", "icon", "icon_names", "manager", "qpalette", "set_role", "set_tint",
    "stylesheet", "token_names",
]
