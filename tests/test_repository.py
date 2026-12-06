import os

import pytest

from markdown_vault_mcp.repository import (
    LocalMarkdownRepository,
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
    RepositoryPathError,
    _frontmatter,
    _tags,
    patch_markdown,
)


SOURCE = """---
title: Demo
tags: [notes, project]
---
# Overview
Before.
## Log
First.^line-one
# Other
After.
"""


def test_patch_heading_keeps_the_following_section():
    patched = patch_markdown(SOURCE, "append", "heading", "Overview::Log", "Second.")
    assert "First.^line-one\nSecond.\n# Other" in patched


def test_patch_heading_accepts_unique_bare_heading():
    patched = patch_markdown(SOURCE, "replace", "heading", "Overview", "Replaced.\n")
    assert "# Overview\nReplaced.\n# Other" in patched


def test_patch_block_and_frontmatter():
    block = patch_markdown(SOURCE, "replace", "block", "line-one", "Changed.^line-one")
    frontmatter = patch_markdown(block, "replace", "frontmatter", "title", "Updated")
    assert "Changed.^line-one" in frontmatter
    assert "title: Updated" in frontmatter


def test_patch_requires_existing_targets():
    with pytest.raises(RepositoryNotFoundError):
        patch_markdown(SOURCE, "append", "heading", "Missing", "x")


def test_frontmatter_and_tags_are_extracted_without_obsidian():
    assert _frontmatter(SOURCE)["title"] == "Demo"
    assert _tags(SOURCE) == ["notes", "project"]


BLOCK = """---
title: "Livre: chapitre 1"
updated: 2026-12-06
pages: 12
tags:
  - livre
  - "#software-engineering"
aliases: []
nested:
  key: value
---
Corps #inline
"""


def test_frontmatter_is_full_yaml_with_dates_kept_as_text():
    assert _frontmatter(BLOCK) == {
        "title": "Livre: chapitre 1",
        "updated": "2026-12-06",
        "pages": 12,
        "tags": ["livre", "#software-engineering"],
        "aliases": [],
        "nested": {"key": "value"},
    }
    assert _tags(BLOCK) == ["livre", "software-engineering", "inline"]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("---\r\ntags: a, b c\r\n---\r\nx", ["a", "b", "c"]),
        ("---\ntag: seul\n---", ["seul"]),
        ("---\ntags:\n---\n", []),
        ("---\n---\n#vide", ["vide"]),
        ("---\ntags: [z, a]\n---\n#b #z #a", ["z", "a", "b"]),
        ("[lien](#ancre) ${#tableau[@]} (#paren) a#b\n#oui", ["oui"]),
        ("#vrai `#inline` %%#commentaire%% #12 #13/ C#\n```css\ncolor: #fff;\n```\n~~~\n#x\n~~~\n#fin", ["vrai", "13/", "fin"]),
    ],
)
def test_tags_follow_obsidian_forms(source, expected):
    assert _tags(source) == expected


@pytest.mark.parametrize("source", ["---\ntitle: [unclosed\n---\n", "---\nnext: a\nnext: b\n---\n", "---\n- a list\n---\n", "no frontmatter", "---\ntitle: x\n"])
def test_invalid_or_missing_frontmatter_is_empty(source):
    assert _frontmatter(source) == {}


def test_paths_cannot_escape_a_repository():
    from markdown_vault_mcp.repository import _normalise_path

    with pytest.raises(RepositoryPathError):
        _normalise_path("../outside.md")


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "Projects").mkdir()
    (tmp_path / "Projects" / "note.md").write_text(SOURCE, encoding="utf-8")
    (tmp_path / "root.md").write_text("Racine #idee\n", encoding="utf-8")
    (tmp_path / "image.png").write_bytes(b"\x89PNG")
    (tmp_path / ".obsidian").mkdir()
    (tmp_path / ".obsidian" / "workspace.md").write_text("secret", encoding="utf-8")
    return LocalMarkdownRepository("vault", tmp_path)


def test_listing_hides_non_markdown_and_dot_directories(vault):
    assert [entry.path for entry in vault.list_files()] == ["Projects", "Projects/note.md", "root.md"]
    assert [entry.path for entry in vault.list_directory("")] == ["Projects", "root.md"]


def test_hidden_paths_are_not_readable(vault):
    with pytest.raises(RepositoryPathError):
        vault.read(".obsidian/workspace.md")


def test_symlink_pointing_outside_the_vault_is_refused(vault, tmp_path):
    outside = tmp_path.parent / "outside.md"
    outside.write_text("hors coffre", encoding="utf-8")
    os.symlink(outside, tmp_path / "lien.md")
    with pytest.raises(RepositoryPathError):
        vault.read("lien.md")


def test_write_creates_parents_and_leaves_no_temporary_file(vault, tmp_path):
    vault.write("Nouveau/dossier/page.md", "Contenu é\n")
    assert (tmp_path / "Nouveau/dossier/page.md").read_text(encoding="utf-8") == "Contenu é\n"
    assert not list(tmp_path.rglob("*.tmp"))


def test_write_with_a_stale_etag_is_a_conflict(vault, tmp_path):
    first = vault.read("root.md")
    (tmp_path / "root.md").write_text("Modifié ailleurs, plus long\n", encoding="utf-8")
    with pytest.raises(RepositoryConflictError):
        vault.write("root.md", "Mon edition", first.etag)


def test_append_creates_a_missing_file_and_extends_an_existing_one(vault):
    vault.append("journal.md", "un\n")
    vault.append("journal.md", "deux\n")
    assert vault.read("journal.md").content == "un\ndeux\n"


def test_patch_updates_the_file_on_disk(vault):
    vault.patch("Projects/note.md", "replace", "frontmatter", "title", "Autre")
    assert vault.get_frontmatter("Projects/note.md")["title"] == "Autre"


def test_search_and_tags_cover_nested_files(vault):
    assert [hit["filename"] for hit in vault.search("first")] == ["Projects/note.md"]
    assert vault.search_by_tag("#idee") == ["root.md"]
    assert vault.search_by_tag("notes", "Projects") == ["Projects/note.md"]


def test_delete_removes_the_file_and_reports_a_missing_one(vault, tmp_path):
    vault.delete("root.md")
    assert not (tmp_path / "root.md").exists()
    with pytest.raises(RepositoryNotFoundError):
        vault.delete("root.md")


def test_recent_changes_lists_files_by_modification_time(vault):
    names = [change["filename"] for change in vault.recent_changes(10, 1)]
    assert set(names) == {"Projects/note.md", "root.md"}


def test_search_reads_files_side_by_side(tmp_path, monkeypatch):
    import threading
    import time

    for number in range(12):
        (tmp_path / f"note-{number:02}.md").write_text(f"needle {number}\n", encoding="utf-8")
    repository = LocalMarkdownRepository("vault", tmp_path)
    original, lock, state = repository.read, threading.Lock(), {"active": 0, "peak": 0}

    def slow_read(path):
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
        time.sleep(0.05)
        try:
            return original(path)
        finally:
            with lock:
                state["active"] -= 1

    monkeypatch.setattr(repository, "read", slow_read)
    hits = repository.search("needle")
    assert state["peak"] > 1
    assert [hit["filename"] for hit in hits] == [f"note-{number:02}.md" for number in range(12)]
    assert repository.search_by_tag("absent") == []


def test_search_keeps_the_real_count_but_few_matches(tmp_path):
    (tmp_path / "many.md").write_text("ab " * 12, encoding="utf-8")
    repository = LocalMarkdownRepository("vault", tmp_path)
    [hit] = repository.search("ab", matches_per_file=3)
    assert hit["score"] == 12 and len(hit["matches"]) == 3
    [full] = repository.search("ab")
    assert len(full["matches"]) == 12


def test_concurrent_appends_do_not_lose_lines(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    repository = LocalMarkdownRepository("vault", tmp_path)
    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(lambda number: repository.append("log.md", f"line {number}\n"), range(60)))
    lines = repository.read("log.md").content.splitlines()
    assert sorted(lines) == sorted(f"line {number}" for number in range(60))


def test_complex_search_sees_the_obsidian_note_view(vault):
    rule = {"and": [{"in": ["project", {"var": "tags"}]}, {"==": [{"var": "frontmatter.title"}, "Demo"]}]}
    assert vault.complex_search(rule) == [{"filename": "Projects/note.md", "result": True}]
    [hit] = vault.complex_search({"if": [{"in": ["idee", {"var": "tags"}]}, {"var": "stat.size"}, False]})
    assert hit == {"filename": "root.md", "result": len("Racine #idee\n")}
    assert vault.complex_search({"glob": [".obsidian/*", {"var": "path"}]}) == []


def test_complex_search_reports_an_invalid_rule(vault):
    with pytest.raises(RepositoryError, match="Unrecognized"):
        vault.complex_search({"nope": []})


def test_periodic_notes_follow_the_vault_settings(tmp_path):
    import json
    from datetime import date

    (tmp_path / ".obsidian" / "plugins" / "periodic-notes").mkdir(parents=True)
    (tmp_path / ".obsidian" / "daily-notes.json").write_text(json.dumps({"folder": "Daily"}), encoding="utf-8")
    (tmp_path / ".obsidian" / "plugins" / "periodic-notes" / "data.json").write_text(
        json.dumps({"weekly": {"enabled": True, "folder": "Weeks", "format": "gggg-[W]ww"}}), encoding="utf-8"
    )
    (tmp_path / "Daily").mkdir()
    for day in ("2026-12-01", "2026-12-05", "2026-12-06", "2026-12-24"):
        (tmp_path / "Daily" / f"{day}.md").write_text(f"---\ntags: [daily]\n---\n{day}\n", encoding="utf-8")
    (tmp_path / "Daily" / "index.md").write_text("not a day", encoding="utf-8")
    (tmp_path / "Weeks").mkdir()
    (tmp_path / "Weeks" / "2026-W50.md").write_text("week", encoding="utf-8")
    repository = LocalMarkdownRepository("vault", tmp_path)
    today = date(2026, 12, 6)

    note = repository.periodic_note("daily", today)
    assert note["path"] == "Daily/2026-12-06.md" and note["tags"] == ["daily"] and "stat" in note
    assert repository.periodic_note("weekly", date(2026, 12, 9))["content"] == "week"
    with pytest.raises(RepositoryNotFoundError, match="Daily/2026-12-07.md"):
        repository.periodic_note("daily", date(2026, 12, 7))

    recent = repository.recent_periodic_notes("daily", 2, False, today)
    assert recent == [{"path": "Daily/2026-12-06.md", "date": "2026-12-06"}, {"path": "Daily/2026-12-05.md", "date": "2026-12-05"}]
    [first] = repository.recent_periodic_notes("daily", 1, True, date(2026, 12, 2))
    assert first["path"] == "Daily/2026-12-01.md" and first["content"].endswith("2026-12-01\n")
    assert repository.recent_periodic_notes("monthly", 5, False, today) == []
