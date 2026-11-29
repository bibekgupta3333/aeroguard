"""Hard gate: the PR description must contain all required sections, each non-empty.

Usage:  python scripts/check_pr_body.py <file>     (or PR body on stdin)
Exit 0 if valid, 1 with a list of problems otherwise. Used by CI on every PR.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED_SECTIONS: tuple[str, ...] = (
    "Introduction",
    "Changelog",
    "File Changelog",
    "Architecture",
    "Sequence Diagram",
    "Web Diagram",
    "Conclusion",
)
DIAGRAM_SECTIONS: frozenset[str] = frozenset({"Architecture", "Sequence Diagram", "Web Diagram"})


# ---------- pure functions ----------


def strip_comments(md: str) -> str:
    return re.sub(r"<!--.*?-->", "", md, flags=re.DOTALL)


def split_sections(md: str) -> dict[str, str]:
    """Map each '## Heading' (case-insensitive) to its body text."""
    parts = re.split(r"^##\s+(.+?)\s*$", strip_comments(md), flags=re.MULTILINE)
    return {parts[i].strip().lower(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def is_substantive(body: str) -> bool:
    """True if the body has content beyond an empty table header."""
    lines = [
        ln
        for ln in body.splitlines()
        if ln.strip() and not re.fullmatch(r"[|\s:-]*|\|\s*File\s*\|.*", ln.strip())
    ]
    return bool(lines)


def has_mermaid(body: str) -> bool:
    return "```mermaid" in body


def find_problems(md: str, required: tuple[str, ...] = REQUIRED_SECTIONS) -> list[str]:
    sections = split_sections(md)
    problems = []
    for name in required:
        body = sections.get(name.lower())
        if body is None:
            problems.append(f"missing section: ## {name}")
        elif not is_substantive(body):
            problems.append(f"empty section: ## {name}")
        elif name in DIAGRAM_SECTIONS and not has_mermaid(body):
            problems.append(f"section needs a ```mermaid diagram: ## {name}")
    return problems


# ---------- OOP shell ----------


@dataclass
class PrBodyChecker:
    text: str
    problems: list[str] = field(default_factory=list)

    @classmethod
    def from_source(cls, path: str | None) -> PrBodyChecker:
        return cls(Path(path).read_text() if path else sys.stdin.read())

    def check(self) -> bool:
        self.problems = find_problems(self.text)
        return not self.problems

    def report(self) -> str:
        if not self.problems:
            return f"PR body OK: all {len(REQUIRED_SECTIONS)} sections present."
        return "PR body invalid:\n" + "\n".join(f"  - {p}" for p in self.problems)


def main(argv: list[str]) -> int:
    checker = PrBodyChecker.from_source(argv[1] if len(argv) > 1 else None)
    ok = checker.check()
    print(checker.report())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
