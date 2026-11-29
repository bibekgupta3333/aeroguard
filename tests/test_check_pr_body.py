"""Tests for the PR-body hard gate (TC-PR-01..06)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from check_pr_body import REQUIRED_SECTIONS, find_problems, is_substantive, split_sections
from conftest import PROJECT_ROOT

MERMAID = "```mermaid\nflowchart LR\n  A --> B\n```"


def body(**overrides: str) -> str:
    content = {
        name: MERMAID if "Diagram" in name or name == "Architecture" else "text"
        for name in REQUIRED_SECTIONS
    }
    content["File Changelog"] = "| File | Change | Why |\n|---|---|---|\n| a.py | A | new |"
    content.update(overrides)
    return "\n\n".join(f"## {k}\n\n{v}" for k, v in content.items())


def test_complete_body_passes():
    """TC-PR-01"""
    assert find_problems(body()) == []


@pytest.mark.parametrize("missing", REQUIRED_SECTIONS)
def test_each_missing_section_is_reported(missing):
    """TC-PR-02: every required section is enforced."""
    md = "\n".join(ln for ln in body().splitlines() if ln != f"## {missing}")
    assert any(missing in p for p in find_problems(md))


def test_template_comments_and_empty_table_count_as_empty():
    """TC-PR-03: an unedited template fails."""
    template = (PROJECT_ROOT / ".github/pull_request_template.md").read_text()
    problems = find_problems(template)
    assert len(problems) == len(REQUIRED_SECTIONS)
    assert all(p.startswith("empty section") for p in problems)


def test_diagram_sections_require_mermaid():
    """TC-PR-04"""
    assert find_problems(body(Architecture="just prose")) == [
        "section needs a ```mermaid diagram: ## Architecture"
    ]


def test_split_sections_case_insensitive_and_is_substantive():
    """TC-PR-05"""
    assert split_sections("## INTRODUCTION\nhi\n## conclusion\nbye") == {
        "introduction": "hi",
        "conclusion": "bye",
    }
    assert not is_substantive("| File | Change | Why |\n| --- | --- | --- |")
    assert is_substantive("| x.py | M | fix |")


@pytest.mark.e2e
def test_cli_exit_codes(tmp_path):
    """TC-PR-06: CLI exits 0 on a valid body and 1 on an invalid one."""
    good, bad = tmp_path / "good.md", tmp_path / "bad.md"
    good.write_text(body())
    bad.write_text("## Introduction\nonly this")
    script = str(PROJECT_ROOT / "scripts/check_pr_body.py")
    assert subprocess.run([sys.executable, "-I", script, str(good)]).returncode == 0
    res = subprocess.run([sys.executable, "-I", script, str(bad)], capture_output=True, text=True)
    assert res.returncode == 1 and "missing section: ## Conclusion" in res.stdout
