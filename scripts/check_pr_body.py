"""Hard gate: the PR description must contain all required sections, each non-empty.

Usage:  python scripts/check_pr_body.py <file>     (or PR body on stdin)
Exit 0 if valid, 1 with a list of problems otherwise. Used by CI on every PR.

Rules: headings must be exactly `## <Section>` (case-insensitive; trailing #'s allowed).
Headings inside fenced code blocks (``` or ~~~) are ignored. A diagram section needs a
non-empty ```mermaid (or ~~~mermaid) fence. Duplicate section headings are rejected.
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

FENCE_RE = re.compile(r"^\s*(```|~~~)\s*([\w-]*)")
HEADING_RE = re.compile(r"^##\s+(.+?)\s*#*\s*$")


@dataclass(frozen=True)
class Section:
    text: str
    has_mermaid: bool
    occurrences: int


# ---------- pure functions ----------


def strip_comments(md: str) -> str:
    return re.sub(r"<!--.*?-->", "", md, flags=re.DOTALL)


def parse_sections(md: str) -> dict[str, Section]:
    """Fence-aware parse of '## Heading' sections (first occurrence wins)."""
    texts: dict[str, list[str]] = {}
    mermaid: dict[str, bool] = {}
    counts: dict[str, int] = {}
    current: str | None = None
    fence: str | None = None
    fence_lang, fence_body = "", []

    def append(line: str) -> None:
        if current is not None and counts[current] == 1:
            texts[current].append(line)

    for line in strip_comments(md).splitlines():
        m = FENCE_RE.match(line)
        if fence:
            if m and m.group(1) == fence and not m.group(2):
                has_content = any(b.strip() for b in fence_body)
                if fence_lang == "mermaid" and has_content and current is not None:
                    mermaid[current] = mermaid[current] or counts[current] == 1
                fence = None
            else:
                fence_body.append(line)
            append(line)
            continue
        if m:
            fence, fence_lang, fence_body = m.group(1), m.group(2).lower(), []
            append(line)
            continue
        h = HEADING_RE.match(line)
        if h:
            current = h.group(1).strip().lower()
            counts[current] = counts.get(current, 0) + 1
            texts.setdefault(current, [])
            mermaid.setdefault(current, False)
            continue
        append(line)

    return {
        name: Section("\n".join(texts[name]).strip(), mermaid[name], counts[name])
        for name in counts
    }


def split_sections(md: str) -> dict[str, str]:
    """Map each '## Heading' (lower-cased) to its body text."""
    return {name: s.text for name, s in parse_sections(md).items()}


def is_substantive(body: str) -> bool:
    """True if the body has content beyond an empty table header."""
    lines = [
        ln
        for ln in body.splitlines()
        if ln.strip() and not re.fullmatch(r"[|\s:-]*|\|\s*File\s*\|.*", ln.strip())
    ]
    return bool(lines)


def find_problems(md: str, required: tuple[str, ...] = REQUIRED_SECTIONS) -> list[str]:
    sections = parse_sections(md)
    problems = []
    for name in required:
        sec = sections.get(name.lower())
        if sec is None:
            problems.append(f"missing section: ## {name} (heading must be exactly '## {name}')")
        elif sec.occurrences > 1:
            problems.append(f"duplicate section: ## {name} appears {sec.occurrences} times")
        elif not is_substantive(sec.text):
            problems.append(f"empty section: ## {name}")
        elif name in DIAGRAM_SECTIONS and not sec.has_mermaid:
            problems.append(f"section needs a non-empty ```mermaid diagram: ## {name}")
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
