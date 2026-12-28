"""Creates a starter project with the refund agent."""

from pathlib import Path

from caveat.settings import SettingsError

AGENT = "agents/refund"
FILES = ("agent.py", "cases.json", "prompt.txt", "record.py", "rules.toml", "tools.py")
CONFIG = "caveat.toml"
IGNORED = ("runs/", ".caveat/", ".cache/", ".tools/", "models/", "__pycache__/")


def _source() -> Path:
    """In the installed package, the agent is in caveat/starter. In Caveat's own repo, it isn't."""
    here = Path(__file__).resolve()
    places = [here.with_name("starter"), here.parents[2] / AGENT]
    return next(place for place in places if (place / CONFIG).is_file())


def create(folder: Path) -> list[Path]:
    """Never replaces a file. Only .gitignore gets missing lines added."""
    source = _source()
    targets = {folder / AGENT / name: source / name for name in FILES}
    targets[folder / CONFIG] = source / CONFIG
    if taken := [str(file) for file in targets if file.exists()]:
        raise SettingsError(f"These files already exist: {', '.join(taken)}. Use an empty folder")
    for target, file in targets.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(file.read_bytes())

    ignore = folder / ".gitignore"
    text = ignore.read_text(encoding="utf-8") if ignore.exists() else ""
    if missing := [line for line in IGNORED if line not in text.splitlines()]:
        start = text if not text or text.endswith("\n") else text + "\n"
        ignore.write_text(start + "\n".join(missing) + "\n", encoding="utf-8", newline="\n")
    return [*targets, ignore]
