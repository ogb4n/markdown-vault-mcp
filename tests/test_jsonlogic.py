import pytest

from markdown_vault_mcp.jsonlogic import JsonLogicError, apply, truthy


NOTE = {
    "path": "Projects/Demo/Demo.md",
    "content": "Meeting with Keaton about 1221.",
    "frontmatter": {"type": "pivot", "tags": ["python"]},
    "tags": ["python", "docker"],
    "stat": {"mtime": 1700000000000, "size": 31},
}


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ({"glob": ["*.md", {"var": "path"}]}, True),
        ({"glob": ["Projects/*/Demo.md", {"var": "path"}]}, True),
        ({"glob": ["Notes/*", {"var": "path"}]}, False),
        ({"regexp": [".*1221.*", {"var": "content"}]}, True),
        ({"regexp": ["^Keaton", {"var": "content"}]}, False),
        ({"in": ["docker", {"var": "tags"}]}, True),
        ({"in": ["dock", {"var": "tags"}]}, False),
        ({"in": ["Keaton", {"var": "content"}]}, True),
        ({"==": [{"var": "frontmatter.type"}, "pivot"]}, True),
        ({"var": "frontmatter.missing"}, None),
        ({"var": ["frontmatter.missing", "fallback"]}, "fallback"),
        ({"var": "tags.1"}, "docker"),
        ({">": [{"var": "stat.size"}, 30]}, True),
        ({"<": [1, {"var": "stat.size"}, 40]}, True),
        ({"and": [{"glob": ["*.md", {"var": "path"}]}, {"regexp": ["Work", {"var": "path"}]}]}, False),
        ({"or": [False, 0, "x"]}, "x"),
        ({"if": [{"var": "frontmatter.missing"}, "a", {"in": ["python", {"var": "tags"}]}, "b", "c"]}, "b"),
        ({"!": [{"var": "frontmatter.missing"}]}, True),
        ({"missing": ["path", "nope", "frontmatter.type"]}, ["nope"]),
        ({"some": [{"var": "tags"}, {"==": [{"var": ""}, "docker"]}]}, True),
        ({"all": [[], {"var": ""}]}, False),
        ({"filter": [{"var": "tags"}, {"!=": [{"var": ""}, "python"]}]}, ["docker"]),
        ({"map": [[1, 2], {"*": [{"var": ""}, 2]}]}, [2, 4]),
        ({"reduce": [[1, 2, 3], {"+": [{"var": "current"}, {"var": "accumulator"}]}, 0]}, 6),
        ({"cat": ["a", 1, None, [1, 2]]}, "a11,2"),
        ({"substr": ["Obsidian", -4]}, "dian"),
        ({"merge": [[1], 2, [3]]}, [1, 2, 3]),
        ({"==": [1, "1"]}, True),
        ({"===": [1, "1"]}, False),
        ({"==": [[], ""]}, True),
        ({"/": [7, 2]}, 3.5),
        ({"%": [7, 2]}, 1),
    ],
)
def test_rules_evaluate_like_json_logic_js(rule, expected):
    assert apply(rule, NOTE) == expected


def test_javascript_truthiness():
    assert not truthy([]) and truthy({}) and truthy("0") and not truthy("") and not truthy(None)


def test_unknown_operator_and_bad_regexp_are_errors():
    with pytest.raises(JsonLogicError, match="Unrecognized"):
        apply({"dataview": ["x"]}, NOTE)
    with pytest.raises(JsonLogicError, match="regular expression"):
        apply({"regexp": ["(", {"var": "content"}]}, NOTE)
