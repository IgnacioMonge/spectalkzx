"""Check that every translated README keeps the English README's payload.

usage: check_readme_i18n.py [README...]

Prose and placeholders may differ (`/nick YourNick` may become `/nick TuNick`);
these may not: the command, key or setting that starts each code span and
each line of a code block, link and image targets, explicit anchors, table
rows and images. Each guide must link the other six languages, and every
#anchor link must resolve in its own file.
"""

import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDES = [
    "README.md",
    "READMEsp.md",
    "READMEfr.md",
    "READMEde.md",
    "READMEzh.md",
    "READMEja.md",
    "READMEpl.md",
]


def head(code):
    """The command, key or setting a span or line starts with; '#' for a
    comment or a channel placeholder such as #pattern."""
    word = re.match(r"[^\s=]*=?", code.strip()).group()
    return "#" if word.startswith("#") else word


def payload(text):
    fences = [
        [head(line) for line in block.splitlines()]
        for block in re.findall(r"^```.*?^```", text, re.S | re.M)
    ]
    prose = re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)
    code = [head(c) for c in re.findall(r"`([^`\n]+)`", prose)]
    code += re.findall(r"<code>.*?</code>", prose)
    targets = re.findall(r"\]\(([^)\s]+)\)", prose) + re.findall(
        r'(?:href|src|srcset)="([^"]+)"', prose
    )
    return {
        "fenced blocks": fences,
        "code spans": Counter(code),
        "targets": Counter(t for t in targets if not re.fullmatch(r"README\w*\.md", t)),
        "anchors": re.findall(r'<a id="([^"]+)"></a>', prose),
        "table rows": sum(1 for line in prose.splitlines() if line.startswith("|")),
        "images": prose.count("<img "),
        "details": prose.count("<details>"),
    }


def main():
    names = sys.argv[1:] or GUIDES
    base = payload((ROOT / "README.md").read_text(encoding="utf-8"))
    failed = False
    for name in names:
        text = (ROOT / name).read_text(encoding="utf-8")
        got = payload(text)
        problems = [key for key in base if got[key] != base[key]]
        for key in problems:
            if isinstance(base[key], Counter):
                print(
                    f"{name}: {key}: missing {dict(base[key] - got[key])}, extra {dict(got[key] - base[key])}"
                )
            else:
                print(f"{name}: {key} differ")
        others = set(GUIDES) - {name}
        linked = set(re.findall(r'href="(README\w*\.md)"', text))
        if linked != others:
            problems.append("languages")
            print(f"{name}: language links {sorted(linked)}")
        for anchor in re.findall(r'(?:\]\(|href=")#([^)"]+)', text):
            if anchor not in got["anchors"]:
                problems.append("anchor")
                print(f"{name}: #{anchor} has no <a id>")
        print(f"{name}: {'FAIL' if problems else 'OK'}")
        failed |= bool(problems)
    sys.exit(failed)


if __name__ == "__main__":
    main()
