from __future__ import annotations

from pathlib import Path

import pytest

import validate_skills as vs


def write(root: Path, relpath: str, content: str) -> Path:
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def doc(name: str | None = "my-skill", description: str | None = "Does a thing.") -> str:
    lines = ["---"]
    if name is not None:
        lines.append(f"name: {name}")
    if description is not None:
        lines.append(f"description: {description}")
    lines += ["---", "", "# Body", ""]
    return "\n".join(lines)


# --- parse_frontmatter ---------------------------------------------------------


def test_parse_frontmatter_returns_mapping() -> None:
    assert vs.parse_frontmatter("---\nname: a\ndescription: b\n---\nbody") == {
        "name": "a",
        "description": "b",
    }


def test_parse_frontmatter_tolerates_bom() -> None:
    assert vs.parse_frontmatter("﻿---\nname: a\n---\n") == {"name": "a"}


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("", "missing YAML frontmatter"),
        ("# Title\n---\nname: a\n---\n", "missing YAML frontmatter"),
        ("---\nname: a\n", "unterminated"),
        ("---\nname: [unclosed\n---\n", "invalid YAML"),
        ("---\n- a\n- b\n---\n", "must be a YAML mapping"),
        ("---\n---\n", "must be a YAML mapping"),
    ],
)
def test_parse_frontmatter_errors(text: str, fragment: str) -> None:
    with pytest.raises(vs.FrontmatterError, match=fragment):
        vs.parse_frontmatter(text)


# --- check_name ----------------------------------------------------------------


@pytest.mark.parametrize("name", ["a", "my-skill", "skill2", "a1-b2-c3", "x" * 64])
def test_check_name_valid(name: str) -> None:
    assert vs.check_name(name, None) == []


@pytest.mark.parametrize(
    "name", ["My-Skill", "my_skill", "my skill", "-lead", "trail-", "dou--ble", "ünïcode", ""]
)
def test_check_name_bad_format(name: str) -> None:
    (problem,) = vs.check_name(name, None)
    assert "lowercase" in problem


def test_check_name_too_long() -> None:
    (problem,) = vs.check_name("x" * 65, None)
    assert "65 characters; maximum is 64" in problem


def test_check_name_missing() -> None:
    assert vs.check_name(None, None) == ["missing required field 'name'"]


def test_check_name_not_string() -> None:
    assert vs.check_name(123, None) == ["'name' must be a string, got int"]


def test_check_name_folder_mismatch() -> None:
    (problem,) = vs.check_name("other", "my-skill")
    assert "does not match its folder name 'my-skill'" in problem


def test_check_name_reports_all_problems() -> None:
    assert len(vs.check_name("Bad_" + "x" * 64, "folder")) == 3


# --- check_description ---------------------------------------------------------


def test_check_description_valid() -> None:
    assert vs.check_description("x" * 1024) == []


def test_check_description_missing() -> None:
    assert vs.check_description(None) == ["missing required field 'description'"]


def test_check_description_not_string() -> None:
    assert vs.check_description(["a"]) == ["'description' must be a string, got list"]


def test_check_description_empty() -> None:
    assert vs.check_description("   ") == ["'description' must not be empty"]


def test_check_description_too_long() -> None:
    (problem,) = vs.check_description("x" * 1025)
    assert "1025 characters; maximum is 1024" in problem


# --- discovery and repo validation ---------------------------------------------


def test_find_targets(tmp_path: Path) -> None:
    write(tmp_path, "b-skill/SKILL.md", doc("b-skill"))
    write(tmp_path, "a-skill/SKILL.md", doc("a-skill"))
    write(tmp_path, "agents/helper.md", doc("helper"))
    write(tmp_path, "nested/deep/SKILL.md", doc("deep"))  # only one level deep counts
    write(tmp_path, "agents/sub/ignored.md", doc("ignored"))
    write(tmp_path, "a-skill/README.md", "not a skill")

    targets = [(p.relative_to(tmp_path).as_posix(), exp) for p, exp in vs.find_targets(tmp_path)]
    assert targets == [
        ("a-skill/SKILL.md", "a-skill"),
        ("b-skill/SKILL.md", "b-skill"),
        ("agents/helper.md", None),
    ]


def test_validate_repo_all_valid(tmp_path: Path) -> None:
    write(tmp_path, "my-skill/SKILL.md", doc("my-skill"))
    write(tmp_path, "agents/reviewer.md", doc("reviewer"))
    assert vs.validate_repo(tmp_path) == (2, [])


def test_agent_name_need_not_match_filename(tmp_path: Path) -> None:
    write(tmp_path, "agents/file-name.md", doc("other-name"))
    assert vs.validate_repo(tmp_path) == (1, [])


def test_validate_repo_reports_relative_paths(tmp_path: Path) -> None:
    write(tmp_path, "my-skill/SKILL.md", doc("wrong"))
    write(tmp_path, "agents/bad.md", doc("Bad", description=None))
    checked, errors = vs.validate_repo(tmp_path)
    assert checked == 2
    assert [str(e) for e in errors] == [
        "my-skill/SKILL.md: 'name' 'wrong' does not match its folder name 'my-skill'",
        "agents/bad.md: 'name' 'Bad' must be lowercase letters, digits and single hyphens "
        "(e.g. 'my-skill')",
        "agents/bad.md: missing required field 'description'",
    ]


def test_validate_file_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "x" / "SKILL.md"
    path.parent.mkdir()
    path.write_bytes(b"\xff\xfe\x00bad")
    (error,) = vs.validate_file(path, expected_name="x", display=Path("x/SKILL.md"))
    assert "cannot read file" in error.message


# --- CLI -----------------------------------------------------------------------


def test_main_success(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tmp_path, "my-skill/SKILL.md", doc("my-skill"))
    assert vs.main([str(tmp_path)]) == 0
    assert "All 1 file(s) passed validation." in capsys.readouterr().out


def test_main_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tmp_path, "good/SKILL.md", doc("good"))
    write(tmp_path, "bad/SKILL.md", "no frontmatter here")
    assert vs.main([str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "error: bad/SKILL.md: missing YAML frontmatter" in err
    assert "1 of 2 file(s) failed validation." in err


def test_main_nothing_to_validate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert vs.main([str(tmp_path)]) == 0
    assert "nothing to validate" in capsys.readouterr().out


def test_main_not_a_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert vs.main([str(tmp_path / "missing")]) == 2
    assert "is not a directory" in capsys.readouterr().err


def test_main_defaults_to_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path, "my-skill/SKILL.md", doc("my-skill"))
    monkeypatch.chdir(tmp_path)
    assert vs.main([]) == 0
    assert "All 1 file(s) passed validation." in capsys.readouterr().out
