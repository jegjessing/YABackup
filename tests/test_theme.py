"""Theme system, sidebar and page chrome (offscreen)."""

import json

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QApplication

from yabackup.config import ConfigStore
from yabackup.history import HistoryStore
from yabackup.models import AppSettings, BackupJob, Repository, Schedule
from yabackup.restic.installer import ResticStatus
from yabackup.scheduler import SystemdScheduler
from yabackup.ui import theme
from yabackup.ui.main_window import MainWindow
from yabackup.ui.shell import COLLAPSED_WIDTH, EXPANDED_WIDTH
from yabackup.ui.state import AppState
from yabackup.ui.widgets import PageHeader


@pytest.fixture
def state(qtbot, secrets, tmp_path):
    state = AppState(ConfigStore(), HistoryStore(), secrets,
                     SystemdScheduler(tmp_path / "units", dry_run=True))
    yield state
    state.tasks.cancel_all()
    state.tasks.wait(10000)


@pytest.fixture(autouse=True)
def reset_theme(qapp):
    yield
    theme.apply(theme.LIGHT)


def window_color() -> str:
    return QApplication.instance().palette().color(QPalette.ColorRole.Window).name()


# -- settings ---------------------------------------------------------------


def test_theme_setting_defaults_and_old_configs_load():
    assert AppSettings().theme == "system"
    assert AppSettings().sidebar_collapsed is False
    old = AppSettings.from_dict({"notifications": False})  # config from before themes
    assert old.theme == "system" and old.notifications is False
    assert AppSettings.from_dict({"theme": "purple"}).theme == "system"


def test_theme_and_sidebar_state_round_trip(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    config = store.load()
    config.settings.theme = "dark"
    config.settings.sidebar_collapsed = True
    store.save(config)
    saved = json.loads((tmp_path / "config.json").read_text())["settings"]
    assert saved["theme"] == "dark"
    loaded = store.load().settings
    assert (loaded.theme, loaded.sidebar_collapsed) == ("dark", True)


# -- theme manager ----------------------------------------------------------


def test_apply_installs_fusion_palette_and_sheet(qapp):
    manager = theme.apply(theme.DARK)
    assert manager.installed_style
    sheet = qapp.styleSheet()
    qapp.setStyleSheet("")  # the sheet wraps the style; look underneath it
    assert qapp.style().name().lower() == "fusion"
    qapp.setStyleSheet(sheet)
    assert window_color() == theme.DARK_TOKENS.background
    assert theme.DARK_TOKENS.surface in qapp.styleSheet()
    assert theme.color("danger").name() == theme.DARK_TOKENS.danger
    theme.apply(theme.LIGHT)
    assert window_color() == theme.LIGHT_TOKENS.background


def test_system_mode_follows_os_changes_live(qapp, monkeypatch):
    scheme = {"value": theme.LIGHT}
    monkeypatch.setattr(theme, "system_scheme", lambda: scheme["value"])
    manager = theme.apply(theme.SYSTEM)
    assert manager.tokens.name == theme.LIGHT
    seen = []
    manager.changed.connect(lambda tokens: seen.append(tokens.name))

    scheme["value"] = theme.DARK
    QApplication.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert manager.tokens.name == theme.DARK
    assert window_color() == theme.DARK_TOKENS.background
    assert seen == [theme.DARK]

    # An explicit choice ignores the OS.
    theme.apply(theme.LIGHT)
    QApplication.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert manager.tokens.name == theme.LIGHT


def test_text_colours_meet_wcag_aa():
    pairs = [
        ("text", "surface"), ("text", "background"), ("muted", "surface"),
        ("muted", "background"), ("muted", "surface_alt"), ("on_accent", "accent"),
        ("accent_text", "surface"), ("success", "surface"), ("warning", "surface"),
        ("danger", "surface"), ("on_accent", "danger_fill"), ("sidebar_text", "sidebar"),
        ("sidebar_muted", "sidebar"), ("sidebar_active_text", "sidebar_active"),
        ("text", "selection"), ("text", "danger_soft"),
    ]
    for tint in theme.TINTS:  # stat cards: value, detail and label on the tinted background
        pairs += [("text", f"{tint}_bg"), ("muted", f"{tint}_bg"), (f"{tint}_text", f"{tint}_bg")]
    pairs += [("accent_text", "blue_bg")]  # step numbers
    for tokens in (theme.LIGHT_TOKENS, theme.DARK_TOKENS):
        for fg, bg in pairs:
            ratio = theme.contrast(getattr(tokens, fg), getattr(tokens, bg))
            assert ratio >= 4.5, f"{tokens.name}: {fg} on {bg} is {ratio:.2f}"


def test_every_bundled_icon_renders_in_theme_colour(qapp):
    theme.apply(theme.DARK)
    names = theme.icon_names()
    assert {"database", "settings", "panel-left-close", "circle-question-mark"} <= set(names)
    for name in names:
        image = theme.icon(name, "text").pixmap(QSize(24, 24)).toImage()
        assert not image.isNull()
        colours = {image.pixelColor(x, y).name() for x in range(24) for y in range(24)
                   if image.pixelColor(x, y).alpha() == 255}
        assert theme.DARK_TOKENS.text in colours, name
    with pytest.raises(FileNotFoundError):
        theme.icon("no-such-icon")


def test_icons_follow_theme_switch(qapp):
    icon = theme.icon("database", "text")
    for tokens in (theme.LIGHT_TOKENS, theme.DARK_TOKENS):
        theme.apply(tokens.name)
        image = icon.pixmap(QSize(24, 24), QIcon.Mode.Normal).toImage()
        solid = {image.pixelColor(x, y).name() for x in range(24) for y in range(24)
                 if image.pixelColor(x, y).alpha() == 255}
        assert solid == {tokens.text}


def test_settings_theme_choice_applies_and_saves(qtbot, state):
    window = MainWindow(state)
    qtbot.addWidget(window)
    combo = window.settings_page.theme
    combo.setCurrentIndex(combo.findData(theme.DARK))
    assert window_color() == theme.DARK_TOKENS.background
    assert ConfigStore().load().settings.theme == "dark"


# -- shell ------------------------------------------------------------------


def test_sidebar_collapse_is_remembered(qtbot, state):
    window = MainWindow(state)
    qtbot.addWidget(window)
    sidebar = window.sidebar
    assert not sidebar.collapsed and sidebar.width() == EXPANDED_WIDTH
    qtbot.mouseClick(sidebar.collapse_button, Qt.MouseButton.LeftButton)
    assert sidebar.collapsed and sidebar.width() == COLLAPSED_WIDTH
    assert sidebar.buttons[0].toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert sidebar.brand.isHidden() and sidebar.footer.isHidden()
    assert ConfigStore().load().settings.sidebar_collapsed is True

    state2 = AppState(ConfigStore(), HistoryStore(), state.secrets, state.scheduler)
    again = MainWindow(state2)
    qtbot.addWidget(again)
    assert again.sidebar.collapsed


def test_sidebar_navigation_keyboard_and_names(qtbot, state):
    window = MainWindow(state)
    qtbot.addWidget(window)
    sidebar = window.sidebar
    names = [b.accessibleName() for b in sidebar.buttons]
    assert names == ["Overview", "Jobs", "Repositories", "Snapshots & Restore", "History",
                     "Guides", "Settings"]
    sidebar.setCurrentRow(2)
    assert window.stack.currentWidget() is window.repositories_page
    qtbot.keyClick(sidebar, Qt.Key.Key_Down)
    assert window.stack.currentWidget() is window.snapshots_page
    qtbot.keyClick(sidebar, Qt.Key.Key_Up)
    assert sidebar.currentRow() == 2


def test_every_page_has_a_header(qtbot, state):
    window = MainWindow(state)
    qtbot.addWidget(window)
    for index in range(window.stack.count()):
        page = window.stack.widget(index)
        headers = page.findChildren(PageHeader)
        assert len(headers) == 1, type(page).__name__
        assert headers[0].title.text() and headers[0].subtitle.text()


def test_sidebar_shows_versions_and_status_line(qtbot, state):
    window = MainWindow(state)
    qtbot.addWidget(window)
    window.sidebar.show_restic(ResticStatus("/bin/restic", "restic 0.18.1 compiled with go"))
    assert window.sidebar.restic_version.text() == "restic 0.18.1"
    window.sidebar.show_restic(ResticStatus(problem="restic was not found"))
    assert window.sidebar.restic_version.text() == "restic not found"

    window.status_line.set_restic_ok(False)
    assert "restic missing" in window.status_line.text()
    window.status_line.set_restic_ok(True)
    repo = Repository("Disk")
    state.save_repository(repo)
    state.save_job(BackupJob("Docs", repo.id, schedule=Schedule(enabled=True)))
    assert "1 job scheduled" in window.status_line.text()
    assert "no backup yet" in window.status_line.text()


def test_snapshot_tree_keeps_deep_names_readable(qtbot, state):
    from yabackup.ui.snapshots_page import SnapshotsPage

    page = SnapshotsPage(state)
    qtbot.addWidget(page)
    page.resize(700, 500)
    page.show()
    parent = page.tree.invisibleRootItem()
    path = ""
    for depth in range(12):
        name = f"a-rather-long-folder-name-{depth}"
        path += "/" + name
        parent = page._add_node(parent, name, path, True)
        parent.setExpanded(True)
    page._fit_name_column()
    tree = page.tree
    text_width = tree.fontMetrics().horizontalAdvance(parent.text(0))
    assert tree.columnWidth(0) >= 12 * tree.indentation() + text_width  # not cut off
    assert tree.columnWidth(0) > tree.viewport().width()  # scrolls sideways instead
    assert parent.toolTip(0) == path


@pytest.mark.parametrize("platform, expected", [
    ("IS_WINDOWS", r"%LOCALAPPDATA%\restic"),
    ("IS_MACOS", "~/Library/Caches/restic"),
    ("IS_LINUX", "~/.cache/restic"),
])
def test_restic_cache_hint_matches_the_platform(monkeypatch, platform, expected):
    from yabackup import system

    for flag in ("IS_WINDOWS", "IS_MACOS", "IS_LINUX"):
        monkeypatch.setattr(system, flag, flag == platform)
    assert expected in system.restic_cache_hint()


def test_settings_cache_placeholder_uses_platform_hint(qtbot, state):
    from yabackup import system
    from yabackup.ui.settings_page import SettingsPage

    page = SettingsPage(state)
    qtbot.addWidget(page)
    assert system.restic_cache_hint() in page.cache_dir.edit.placeholderText()


def test_schedule_problem_uses_danger_role(qtbot, state):
    from yabackup.models import Frequency
    from yabackup.ui.job_dialog import JobDialog

    repo = Repository("Disk", settings={"path": "/mnt/a"})
    state.save_repository(repo)
    job = BackupJob("Home", repo.id, sources=["/home/me"])
    job.schedule.enabled = True
    job.schedule.frequency = Frequency.WEEKLY
    job.schedule.weekdays = [0]
    dialog = JobDialog(state, job)
    qtbot.addWidget(dialog)
    assert dialog.next_run.property("role") is None
    dialog.weekday_boxes[0].setChecked(False)
    assert dialog.next_run.property("role") == "danger"
    assert "<span" not in dialog.next_run.text()
    dialog.weekday_boxes[2].setChecked(True)
    assert dialog.next_run.property("role") is None
