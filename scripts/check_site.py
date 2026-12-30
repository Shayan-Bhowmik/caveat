"""Fails if a sample from the first design is still on the website.

    python scripts/check_site.py    after `npm run build` it also reads the finished pages

The mock-up in docs/design showed invented numbers, runs and commands. The real ones come from
web/data, which scripts/site_data.py makes from bench/results/.
"""

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOCKUP = [ROOT / "docs" / "design" / name for name in ("index.html", "app.js")]
SITE = ROOT / "web"
# Each one is really in the mock-up, which the tests check. Tags count as nothing.
SAMPLES = (
    "33/40", "1/20", "15/20", "2.8 GB", "2400", "2,400", "late-refund", "check_policy",
    "send_refund", "refuse_refund", "Line 14", "line 14", "lines 3, 9, 18, 22, 27",
    "10 of 10 correct", "1 of 10 correct", "1 of 12 tests", "45 days old", "after 30 days",
    "2 of 20 runs", "Installed caveat 0.1.0", "agent.py --runs 10",
    "12 tasks, 120 runs saved", "split at step 2", "Sample numbers", "Simulated for this mock-up",
    "Nothing has been measured yet", "Ten runs before",
)  # fmt: skip


def text_of(source: str) -> str:
    """Without tags and scripts, and with every run of spaces as one."""
    source = re.sub(r"<(script|style)\b.*?</\1>", " ", source, flags=re.DOTALL)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", "", source)))


def pages() -> list[Path]:
    """What people write, and the finished pages if the website is built."""
    written = [
        file
        for folder in ("app", "components", "lib", "data")
        for file in sorted((SITE / folder).rglob("*"))
        if file.suffix in (".ts", ".tsx", ".json", ".txt")
    ]
    return written + sorted((SITE / ".next" / "server" / "app").glob("*.html"))


def problems(files: list[Path], samples: tuple[str, ...] = SAMPLES) -> list[str]:
    found = []
    for file in files:
        raw = file.read_text(encoding="utf-8")
        text = text_of(raw) if file.suffix == ".html" else re.sub(r"\s+", " ", raw)
        found += [f"{file.name}: {each}" for each in samples if has(text, each)]
    return found


def has(text: str, sample: str) -> bool:
    """Whole numbers only: 1/20 is not in 11/20 or 1/200."""
    return bool(re.search(rf"(?<![\d.,]){re.escape(sample)}(?!\d)", text))


def main() -> None:
    files = pages()
    if found := problems(files):
        sys.exit("Samples from the mock-up are on the site:\n  " + "\n  ".join(found))
    built = sum(file.suffix == ".html" for file in files)
    print(f"No sample from the mock-up in {len(files)} files, {built} of them finished pages")


if __name__ == "__main__":
    main()
