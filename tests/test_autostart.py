"""XDG autostart entry for starting YABackup on login."""

from yabackup import __main__ as cli
from yabackup import autostart


def test_enable_writes_minimized_entry():
    autostart.enable()

    text = autostart.entry_path().read_text(encoding="utf-8")
    assert autostart.is_enabled()
    assert '"-m" "yabackup" "--minimized"' in text
    assert "X-GNOME-Autostart-enabled=true" in text


def test_disable_removes_entry_and_is_idempotent():
    autostart.enable()
    autostart.disable()
    autostart.disable()

    assert not autostart.is_enabled()
    assert not autostart.entry_path().exists()


def test_exec_line_escapes_reserved_characters():
    text = autostart.render_entry(python='/opt/my "py"/100%/$bin')

    assert 'Exec="/opt/my \\\\"py\\\\"/100%%/\\\\$bin" "-m"' in text


def test_minimized_flag_reaches_gui(monkeypatch):
    calls = []

    def fake_run_gui(argv, minimized=False):
        calls.append(minimized)
        return 0

    monkeypatch.setattr("yabackup.app.run_gui", fake_run_gui)

    assert cli.main(["--minimized"]) == 0
    assert calls == [True]
