import re
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl

from yabackup.guides import all_guides, guide, linked_slugs, parse_guide

SOURCE = Path(__file__).resolve().parent.parent / "src" / "yabackup"


def test_all_guides_load_with_levels():
    guides = all_guides()
    assert len(guides) >= 15
    assert guides[0].slug == "getting-started"
    assert {g.level for g in guides} >= {"Beginner", "Intermediate", "Advanced"}


def test_links_between_guides_resolve():
    slugs = {g.slug for g in all_guides()}
    for item in all_guides():
        for target in linked_slugs(item.body):
            assert target in slugs, f"{item.slug} links to missing guide {target}"


def test_every_guide_referenced_in_code_exists():
    code = "\n".join(p.read_text() for p in SOURCE.rglob("*.py"))
    call = r'(?:help_button|show_guide|page_header)\((?:"[^"]*", )?"([a-z-]+)"'
    referenced = set(re.findall(call, code))
    referenced |= set(re.findall(r'"([a-z]+(?:-[a-z]+)+)"', _mapping_blocks(code)))
    slugs = {g.slug for g in all_guides()}
    assert referenced, "expected help references in the UI code"
    assert referenced <= slugs, referenced - slugs


def _mapping_blocks(code: str) -> str:
    blocks = re.findall(r"(?:BACKEND_GUIDES|TAB_GUIDES) = [\[{].*?[\]}]", code, re.DOTALL)
    return "\n".join(blocks)


def test_guides_contain_no_personal_details():
    text = "\n".join(g.body for g in all_guides())
    assert "jarl" not in text.lower()
    assert "192.168.0.27" not in text


def test_parse_guide_metadata_and_errors():
    parsed = parse_guide("x", "# Title\n<!-- level: Advanced; order: 3; keywords: a, b -->\nBody")
    assert (parsed.title, parsed.level, parsed.order, parsed.keywords) == (
        "Title", "Advanced", 3, ("a", "b")
    )
    assert parsed.body == "Body"
    with pytest.raises(ValueError):
        parse_guide("x", "no title")
    with pytest.raises(ValueError):
        parse_guide("x", "# T\n<!-- level: Expert -->")


def test_search_matches_all_words():
    sftp = guide("synology-sftp")
    assert sftp.matches("synology path")
    assert not sftp.matches("synology kubernetes")


def test_browser_search_level_and_links(qtbot):
    from yabackup.ui.guides import GuideBrowser, show_guide

    browser = GuideBrowser()
    qtbot.addWidget(browser)
    assert browser.current_slug() == "getting-started"
    assert "first backup" in browser.text.toPlainText().lower()

    browser.search.setText("append-only")
    slugs = {browser.topics.item(i).data(0x0100) for i in range(browser.topics.count())}
    assert "synology-rest-server" in slugs and "getting-started" not in slugs

    browser.level.setCurrentIndex(browser.level.findData("Beginner"))
    browser._link_clicked(QUrl("guide:ssh-keys"))  # clears filters to show it
    assert browser.current_slug() == "ssh-keys"
    assert browser.search.text() == ""

    window = show_guide("retention")
    qtbot.addWidget(window)
    assert window.browser.current_slug() == "retention"
