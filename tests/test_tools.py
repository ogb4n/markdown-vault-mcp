import json

import pytest

from markdown_vault_mcp import tools
from markdown_vault_mcp.repository import RepositoryError


class Repository:
    def __init__(self) -> None:
        self.calls = []

    def read(self, path):
        self.calls.append(("read", path))
        return type("File", (), {"content": "# Note"})()

    def write(self, path, content):
        self.calls.append(("write", path, content))

    def append(self, path, content):
        self.calls.append(("append", path, content))

    def delete(self, path):
        self.calls.append(("delete", path))

    def patch(self, *args):
        self.calls.append(("patch", *args))

    def list_files(self):
        return []

    def list_directory(self, path):
        return []

    def search(self, query, context_length, matches_per_file=None):
        self.calls.append(("search", query, context_length, matches_per_file))
        return [{"filename": f"note-{n}.md", "score": 1, "matches": []} for n in range(30)]

    def search_by_tag(self, tag, directory):
        return ["note.md"]

    def get_frontmatter(self, path):
        return {"tags": ["notes"]}

    def recent_changes(self, limit, days):
        return []


@pytest.fixture
def repository(monkeypatch):
    value = Repository()
    monkeypatch.setattr(tools, "_repository", lambda args: value)
    return value


def text(result):
    return result[0].text


def test_tools_are_markdown_namespaced():
    assert {tool.name for tool in tools.list_tools()} >= {
        "markdown_list_repositories",
        "markdown_get_file",
        "markdown_search",
        "markdown_patch",
        "markdown_delete",
    }


def test_get_file_reads_repository(repository):
    assert json.loads(text(tools.get_file({"path": "note.md"}))) == "# Note"
    assert repository.calls == [("read", "note.md")]


def test_write_and_append_delegate_to_repository(repository):
    tools.write({"path": "note.md", "content": "one"})
    tools.append({"path": "note.md", "content": "two"})
    assert repository.calls == [("write", "note.md", "one"), ("append", "note.md", "two")]


def test_delete_requires_explicit_confirmation(repository):
    with pytest.raises(RepositoryError, match="confirm"):
        tools.delete({"path": "note.md", "confirm": False})
    tools.delete({"path": "note.md", "confirm": True})
    assert repository.calls == [("delete", "note.md")]


def test_patch_validates_required_arguments(repository):
    with pytest.raises(RepositoryError, match="target"):
        tools.patch({"path": "note.md", "operation": "append", "target_type": "heading"})

    tools.patch(
        {
            "path": "note.md",
            "operation": "append",
            "target_type": "heading",
            "target": "Log",
            "content": "entry",
        }
    )
    assert repository.calls == [("patch", "note.md", "append", "heading", "Log", "entry")]


def test_search_is_capped_and_says_so(repository):
    hits = json.loads(text(tools.search({"query": "x"})))
    assert len(hits) == tools.SEARCH_FILE_LIMIT + 1
    assert hits[-1] == {"truncated": True, "omitted_files": 5, "hint": "raise limit or narrow the query"}
    assert repository.calls == [("search", "x", 100, tools.SEARCH_MATCH_LIMIT)]


def test_search_limit_can_be_raised(repository):
    hits = json.loads(text(tools.search({"query": "x", "limit": 30, "max_matches_per_file": 2})))
    assert len(hits) == 30 and all("truncated" not in hit for hit in hits)
    assert repository.calls == [("search", "x", 100, 2)]


def test_new_tools_validate_their_arguments(repository):
    with pytest.raises(RepositoryError, match="JsonLogic"):
        tools.complex_search({"query": "glob"})
    with pytest.raises(RepositoryError, match="period"):
        tools.periodic_note({"period": "hourly"})
    with pytest.raises(RepositoryError, match="date"):
        tools.periodic_note({"period": "daily", "date": "06/12/2026"})
    with pytest.raises(RepositoryError, match="limit"):
        tools.recent_periodic_notes({"period": "daily", "limit": 51})
    with pytest.raises(RepositoryError, match="include_content"):
        tools.recent_periodic_notes({"period": "daily", "include_content": "yes"})


def test_periodic_note_returns_content_or_metadata(repository, monkeypatch):
    from datetime import date

    note = {"path": "2026-12-06.md", "content": "# Day", "frontmatter": {}, "tags": [], "stat": {}}
    monkeypatch.setattr(repository, "periodic_note", lambda period, day: note | {"asked": [period, day.isoformat()]}, raising=False)
    assert text(tools.periodic_note({"period": "daily", "date": "2026-12-06"})) == "# Day"
    metadata = json.loads(text(tools.periodic_note({"period": "weekly", "type": "metadata", "date": "2026-12-06"})))
    assert metadata["asked"] == ["weekly", "2026-12-06"] and metadata["path"] == "2026-12-06.md"
