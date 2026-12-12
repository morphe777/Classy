"""Index ↔ base comparison: S1 classify, S2 rename, S3 purge (D-07)."""

from __future__ import annotations

from classy.domain.sync import IndexItem, Known, plan


def item(path, h="h1", cat="Personal", src="classifier", to_classify=False):
    return IndexItem(path, h, cat, src, to_classify)


def known(path, h="h1", cat="Personal", src="classifier", status="ok"):
    return Known(path, h, cat, src, status)


def test_S1_new_note_is_classified():
    p = plan([item("a.md")], {})
    assert [i.path for i in p.to_classify] == ["a.md"] and not p.renames and not p.purges


def test_S1_unchanged_note_is_skipped():
    p = plan([item("a.md")], {"a.md": known("a.md")})
    assert p.to_classify == [] and p.unchanged == 1


def test_S1_hash_changed_is_classified():
    p = plan([item("a.md", h="h2")], {"a.md": known("a.md")})
    assert [i.path for i in p.to_classify] == ["a.md"]


def test_S1_kura_to_classify_flag_is_classified():
    p = plan([item("a.md", cat=None, to_classify=True)], {"a.md": known("a.md", cat=None)})
    assert len(p.to_classify) == 1


def test_S1_category_changed_in_kura_is_classified():
    p = plan([item("a.md", cat="Health")], {"a.md": known("a.md", cat="Personal")})
    assert len(p.to_classify) == 1


def test_S1_category_case_change_is_not_a_change():
    p = plan([item("a.md", cat="personal")], {"a.md": known("a.md", cat="Personal")})
    assert p.to_classify == []


def test_S1_source_changed_to_human_is_classified():
    p = plan([item("a.md", src="human")], {"a.md": known("a.md", src="classifier")})
    assert len(p.to_classify) == 1


def test_S1_previous_error_is_retried():
    p = plan([item("a.md")], {"a.md": known("a.md", status="error")})
    assert len(p.to_classify) == 1


def test_S1_reclassify_all_takes_everything():
    p = plan([item("a.md"), item("b.md", h="h2")], {"a.md": known("a.md"), "b.md": known("b.md", h="h2")}, True)
    assert len(p.to_classify) == 2 and p.unchanged == 0


def test_S2_same_hash_under_new_path_is_rename_without_llm():
    p = plan([item("new/a.md")], {"old/a.md": known("old/a.md")})
    assert p.renames == [("old/a.md", "new/a.md")] and p.to_classify == [] and p.purges == []


def test_S2_rename_with_category_change_is_also_classified():
    p = plan([item("new/a.md", cat="Health")], {"old/a.md": known("old/a.md")})
    assert p.renames == [("old/a.md", "new/a.md")] and len(p.to_classify) == 1


def test_S2_hash_of_a_still_present_note_is_not_a_rename():
    # A copy: same hash, original still in the index → the copy is a new note.
    p = plan([item("a.md"), item("copy.md")], {"a.md": known("a.md")})
    assert p.renames == [] and [i.path for i in p.to_classify] == ["copy.md"]


def test_S2_two_copies_of_one_vanished_note_one_rename_one_new():
    p = plan([item("x/a.md"), item("y/a.md")], {"a.md": known("a.md")})
    assert p.renames == [("a.md", "x/a.md")] and [i.path for i in p.to_classify] == ["y/a.md"]


def test_S3_vanished_note_is_purged():
    p = plan([], {"a.md": known("a.md")})
    assert p.purges == ["a.md"]


def test_S3_empty_index_and_base():
    p = plan([], {})
    assert (p.to_classify, p.renames, p.purges, p.unchanged) == ([], [], [], 0)


def test_S4_index_without_hash_is_always_classified():
    p = plan([item("a.md", h="")], {"a.md": known("a.md", h="")})
    assert [i.path for i in p.to_classify] == ["a.md"]


def test_S4_index_without_hash_is_never_a_rename():
    p = plan([item("new.md", h="")], {"old.md": known("old.md", h="")})
    assert p.renames == [] and p.purges == ["old.md"] and len(p.to_classify) == 1


def test_S5_notes_in_error_come_last():
    """R2: a note that failed last time no longer blocks the others (they used to come in path order)."""
    p = plan(
        [item("a.md", h="h2"), item("b.md"), item("c.md")],
        {"a.md": known("a.md"), "b.md": known("b.md", status="error")},
    )
    assert [i.path for i in p.to_classify] == ["a.md", "c.md", "b.md"]
