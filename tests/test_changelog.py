"""What's new: the CHANGELOG cut into versions, escaped (skill: footer, clickable version)."""

from __future__ import annotations

from datetime import date

from classy.web import changelog, home

TEXT = """# Changelog

Intro line.

## [Unreleased]
- not yet

## [1.2.0] - 2026-12-13
### Added
- Footer with **status** and `code`.
- <script>alert(1)</script>

### Fixed
Plain paragraph.

## [1.1.0] - 2026-12-12
- older
"""


def test_versions_newest_first_without_unreleased():
    vs = changelog.parse(TEXT, 5)
    assert [(v.version, v.date) for v in vs] == [("1.2.0", "2026-12-13"), ("1.1.0", "2026-12-12")]
    assert changelog.parse(TEXT, 1)[0].version == "1.2.0"


def test_markup_is_escaped_and_formatted():
    html = changelog.parse(TEXT, 1)[0].html
    assert "<h4>Added</h4><ul><li>Footer with <strong>status</strong> and <code>code</code>.</li>" in html
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert html.endswith("<h4>Fixed</h4><p>Plain paragraph.</p>")


def test_day_labels_in_the_user_zone_around_new_year():
    today = date(2026, 12, 31)
    assert home.short_when("2026-12-31T23:30:00+01:00", today) == "today 23:30"
    assert home.short_when("2027-01-01 03:00 CET", today) == "tomorrow 03:00"
    assert home.short_when("2026-12-30T03:00:00+01:00", today) == "yesterday 03:00"
    assert home.short_when("2026-12-28T03:00:00+01:00", today) == "28 Dec 03:00"
