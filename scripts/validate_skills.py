#!/usr/bin/env python3
"""Validate Claude skill and agent definition files.

Checks every ``*/SKILL.md`` and ``agents/*.md`` under a repository root:

* the file starts with a YAML frontmatter block delimited by ``---`` lines;
* ``name`` exists, is lowercase-with-hyphens, and is at most 64 characters;
* for skills, ``name`` matches the containing folder name;
* ``description`` exists, is a non-empty string, and is at most 1024 characters.

Prints one error line per problem and exits 1 if anything failed.

Usage: validate_skills.py [ROOT]   (ROOT defaults to the current directory)
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

NAME_MAX_LEN = 64
DESCRIPTION_MAX_LEN = 1024
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONTMATTER_DELIMITER = "---"


@dataclass(frozen=True)
class ValidationError:
    path: Path
    message: str

    def __str__(self) -> str:
        return f"{self.path.as_posix()}: {self.message}"


class FrontmatterError(Exception):
    """Raised when a file has no parseable YAML frontmatter."""


def parse_frontmatter(text: str) -> dict[str, Any]:
    """Return the YAML frontmatter mapping at the top of ``text``."""
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != FRONTMATTER_DELIMITER:
        raise FrontmatterError("missing YAML frontmatter (file must start with '---')")
    try:
        end = next(
            i for i, line in enumerate(lines[1:], start=1) if line.strip() == FRONTMATTER_DELIMITER
        )
    except StopIteration:
        raise FrontmatterError("unterminated YAML frontmatter (no closing '---')") from None
    try:
        data = yaml.safe_load("\n".join(lines[1:end]))
    except yaml.YAMLError as exc:
        raise FrontmatterError(f"invalid YAML in frontmatter: {exc}") from None
    if not isinstance(data, dict):
        raise FrontmatterError("frontmatter must be a YAML mapping of key: value pairs")
    return data


def check_name(name: object, expected: str | None) -> list[str]:
    """Return problems with ``name``; ``expected`` is the required folder name, if any."""
    if name is None:
        return ["missing required field 'name'"]
    if not isinstance(name, str):
        return [f"'name' must be a string, got {type(name).__name__}"]
    problems: list[str] = []
    if len(name) > NAME_MAX_LEN:
        problems.append(f"'name' is {len(name)} characters; maximum is {NAME_MAX_LEN}")
    if not NAME_PATTERN.fullmatch(name):
        problems.append(
            f"'name' {name!r} must be lowercase letters, digits and single hyphens "
            "(e.g. 'my-skill')"
        )
    if expected is not None and name != expected:
        problems.append(f"'name' {name!r} does not match its folder name {expected!r}")
    return problems


def check_description(description: object) -> list[str]:
    """Return problems with ``description``."""
    if description is None:
        return ["missing required field 'description'"]
    if not isinstance(description, str):
        return [f"'description' must be a string, got {type(description).__name__}"]
    if not description.strip():
        return ["'description' must not be empty"]
    if len(description) > DESCRIPTION_MAX_LEN:
        return [f"'description' is {len(description)} characters; maximum is {DESCRIPTION_MAX_LEN}"]
    return []


def validate_file(path: Path, *, expected_name: str | None, display: Path) -> list[ValidationError]:
    """Validate one file; ``display`` is the path shown in error messages."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [ValidationError(display, f"cannot read file: {exc}")]
    try:
        meta = parse_frontmatter(text)
    except FrontmatterError as exc:
        return [ValidationError(display, str(exc))]
    problems = check_name(meta.get("name"), expected_name) + check_description(
        meta.get("description")
    )
    return [ValidationError(display, p) for p in problems]


def find_targets(root: Path) -> list[tuple[Path, str | None]]:
    """Return ``(path, expected_name)`` for every file to validate under ``root``."""
    skills = [(p, p.parent.name) for p in sorted(root.glob("*/SKILL.md")) if p.is_file()]
    agents: list[tuple[Path, str | None]] = [
        (p, None) for p in sorted((root / "agents").glob("*.md")) if p.is_file()
    ]
    return [*skills, *agents]


def validate_repo(root: Path) -> tuple[int, list[ValidationError]]:
    """Validate all targets under ``root``; return (files checked, errors)."""
    targets = find_targets(root)
    errors: list[ValidationError] = []
    for path, expected in targets:
        errors.extend(validate_file(path, expected_name=expected, display=path.relative_to(root)))
    return len(targets), errors


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("root", nargs="?", default=".", type=Path, help="repository root")
    args = parser.parse_args(argv)
    root: Path = args.root

    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2

    checked, errors = validate_repo(root)
    if checked == 0:
        print("No */SKILL.md or agents/*.md files found; nothing to validate.")
        return 0
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    failed = len({e.path for e in errors})
    if errors:
        print(f"{failed} of {checked} file(s) failed validation.", file=sys.stderr)
        return 1
    print(f"All {checked} file(s) passed validation.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
