"""Splits a change into separate edits, and puts any mix of them back together.

Every edit is a replacement at a place in the old text, and no two overlap. So all edits together
give the new text, none give the old text, and nearby edits can't move each other.

- Prompts and other text: each line.
- Python: each run of changed lines. If only texts and numbers changed, such as the description
  of a tool, each of them. Lines of a long text in the code, such as a prompt, are split like text.
- Settings (TOML, JSON, YAML): each line, unless the lines only work together.
"""

import ast
import io
import json
import re
import tokenize
import tomllib
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from itertools import groupby
from pathlib import PurePosixPath
from typing import Literal

from caveat.settings import Settings, SettingsError
from caveat.versions import Version

# file: one that was added or removed, or isn't text.
# test: the cases or the rules. They judge the agent, so they can't be what broke it.
Kind = Literal["prompt", "tool description", "setting", "model", "code", "file", "test"]

DATA = (".toml", ".json", ".yaml", ".yml", ".ini", ".cfg")
DESCRIPTION = re.compile(r"\bdescription[\"']?\s*[:=]")
ALIKE = 0.5  # Two lines this similar are the same line, edited.
MOST_PAIRS = 2_500  # Comparing more lines than this takes too long. They become one edit.


@dataclass(frozen=True)
class Edit:
    file: str
    kind: Kind
    line: int  # In the new version. For something removed: where it was.
    before: str | None  # None if there was nothing.
    after: str | None  # None if it was removed.
    lines: tuple[int, int] | None = None  # The old lines it replaces. None: the whole file.
    part: tuple[int, int] | None = None  # Only these characters of those lines.

    def __str__(self) -> str:
        return f"{self.file}, line {self.line}" if self.lines else self.file


@dataclass(frozen=True)
class _Lines:
    """The old lines from i1 up to i2 became the new lines from j1 up to j2."""

    i1: int
    i2: int
    j1: int
    j2: int

    def joined(self, other: "_Lines") -> "_Lines":
        return _Lines(self.i1, other.i2, self.j1, other.j2)

    def touches(self, other: "_Lines") -> bool:
        return self.i2 == other.i1 and self.j2 == other.j1


@dataclass(frozen=True)
class Change:
    """Two versions and the edits between them. Both must be copies that nobody edits."""

    old: Version
    new: Version
    edits: list[Edit]

    def content(self, name: str, chosen: Collection[Edit]) -> bytes | None:
        """This file with only the chosen edits. None if it doesn't exist then."""
        here = [edit for edit in self.edits if edit.file == name]
        used = [edit for edit in here if edit in chosen]
        if not used:
            return _read(self.old, name)
        if len(used) == len(here):
            return _read(self.new, name)
        return compose(_text(_read(self.old, name)), used).encode()


def split(old: Version, new: Version) -> Change:
    """All edits between two versions, in the order of the files."""
    if old.config != new.config:
        raise SettingsError(
            f"The settings file moved from {old.config.as_posix()} to {new.config.as_posix()}. "
            "Move it back, or record the working agent again"
        )
    tests = {
        file.as_posix()
        for version in (old, new)
        for file in (version.settings.agent.cases, version.settings.agent.rules)
        if file
    }
    edits = []
    for name in sorted(old.files.keys() | new.files.keys()):
        if old.files.get(name) == new.files.get(name):
            continue
        before, after = _text(_read(old, name)), _text(_read(new, name))
        if name in tests or before is None or after is None:
            edits.append(Edit(name, "test" if name in tests else "file", 1, before, after))
        else:
            edits += split_text(name, before, after, is_config=name == new.config.as_posix())
    return Change(old, new, edits)


def split_text(name: str, before: str, after: str, is_config: bool = False) -> list[Edit]:
    """The edits between two versions of a text file, from top to bottom."""
    old, new = before.split("\n"), after.split("\n")
    matcher = SequenceMatcher(None, old, new, autojunk=False)
    runs = [_Lines(*places) for tag, *places in matcher.get_opcodes() if tag != "equal"]
    if not name.endswith(".py"):
        found = [part for run in runs for part in _split_lines(old, new, run)]
        found = _join_dependent(name, before, after, found, is_config)
        return [
            _line_edit(name, _kind(name, before, after, part, is_config), old, new, part)
            for part in found
        ]
    edits: list[Edit] = []
    old_code, new_code = _tokens(old), _tokens(new)

    def in_text(part: _Lines) -> bool:
        return _in_long_text(old_code, part.i1, part.i2) and _in_long_text(
            new_code, part.j1, part.j2
        )

    for run in runs:
        # A setting and a prompt can be next to each other. Only the prompt is split by line.
        parts: list[_Lines] = []
        for is_text, group in groupby(_split_lines(old, new, run), key=in_text):
            lines = list(group)
            parts += lines if is_text else [lines[0].joined(lines[-1])]
        for part in _join_dependent(name, before, after, parts, False):
            if in_text(part):
                edits.append(_line_edit(name, "prompt", old, new, part))
            else:
                values = _split_values(name, old, new, part, old_code, new_code)
                edits += values or [_line_edit(name, "code", old, new, part)]
    return edits


def compose(text: str, edits: Sequence[Edit]) -> str:
    """The old text with these edits, which must be in the order of `split_text`."""
    old, new, at = text.split("\n"), [], 0
    for (start, end), group in groupby(edits, key=lambda edit: edit.lines):
        new += old[at:start]
        at = end
        if start == end:
            new += [edit.after for edit in group]
            continue
        changed: str | None = "\n".join(old[start:end])
        for edit in reversed(list(group)):  # From the end, so the places stay right.
            if edit.part is None:
                changed = edit.after
            else:
                changed = changed[: edit.part[0]] + edit.after + changed[edit.part[1] :]
        if changed is not None:
            new.append(changed)
    return "\n".join(new + old[at:])


def syntax_problem(name: str, text: str, is_config: bool = False) -> str | None:
    """Why a file can't be read by Python, or as TOML or JSON. None if it can."""
    try:
        if name.endswith(".py"):
            ast.parse(text)
        elif name.endswith(".json"):
            json.loads(text)
        elif is_config:
            Settings.model_validate(tomllib.loads(text))
        elif name.endswith(".toml"):
            tomllib.loads(text)
    except (SyntaxError, ValueError) as error:
        return str(error)
    return None


def _read(version: Version, name: str) -> bytes | None:
    return (version.folder / name).read_bytes() if name in version.files else None


def _text(data: bytes | None) -> str | None:
    """Line endings count as the same, like in the fingerprints. None if it isn't text."""
    try:
        return None if data is None else data.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None


# Lines


def _split_lines(old: list[str], new: list[str], run: _Lines) -> list[_Lines]:
    """Finds which old line became which new line. What is left was added or removed."""
    parts, i, j = [], run.i1, run.j1
    for pair_i, pair_j in [*_pairs(old, new, run), (run.i2, run.j2)]:
        removed, added = pair_i - i, pair_j - j
        if removed == added or not removed or not added:
            # Rewritten one by one, or only added, or only removed.
            for n in range(max(removed, added)):
                a, b = min(i + n, pair_i), min(j + n, pair_j)
                parts.append(_Lines(a, min(a + 1, pair_i), b, min(b + 1, pair_j)))
        else:
            parts.append(_Lines(i, pair_i, j, pair_j))
        if pair_i < run.i2 and pair_j < run.j2:
            parts.append(_Lines(pair_i, pair_i + 1, pair_j, pair_j + 1))
        i, j = pair_i + 1, pair_j + 1
    return _join_blank(old, new, parts)


def _pairs(old: list[str], new: list[str], run: _Lines) -> list[tuple[int, int]]:
    """The old and new lines that belong together, so that the total likeness is the highest."""
    rows, columns = run.i2 - run.i1, run.j2 - run.j1
    if not rows or not columns or rows * columns > MOST_PAIRS:
        return []
    like = [
        [SequenceMatcher(None, a, b, autojunk=False).ratio() for b in new[run.j1 : run.j2]]
        for a in old[run.i1 : run.i2]
    ]
    best = [[0.0] * (columns + 1) for _ in range(rows + 1)]  # From this row and column on.
    for i in reversed(range(rows)):
        for j in reversed(range(columns)):
            together = like[i][j] + best[i + 1][j + 1] if like[i][j] >= ALIKE else 0
            best[i][j] = max(together, best[i + 1][j], best[i][j + 1])
    pairs, i, j = [], 0, 0
    while i < rows and j < columns:
        if best[i][j] == best[i + 1][j]:
            i += 1
        elif best[i][j] == best[i][j + 1]:
            j += 1
        else:
            pairs.append((run.i1 + i, run.j1 + j))
            i, j = i + 1, j + 1
    return pairs


def _join_blank(old: list[str], new: list[str], parts: list[_Lines]) -> list[_Lines]:
    """An added or removed empty line belongs to the edit next to it."""
    joined: list[_Lines] = []
    blank_before = False
    for part in parts:
        blank = not any(line.strip() for line in old[part.i1 : part.i2] + new[part.j1 : part.j2])
        if joined and joined[-1].touches(part) and (blank or blank_before):
            joined[-1] = joined[-1].joined(part)
            blank_before = blank_before and blank
        else:
            joined.append(part)
            blank_before = blank
    return joined


def _join_dependent(
    name: str, before: str, after: str, parts: list[_Lines], is_config: bool
) -> list[_Lines]:
    """Joins edits that touch if one of them can't be read without the others."""
    if len(parts) < 2 or any(syntax_problem(name, t, is_config) for t in (before, after)):
        return parts
    old, new = before.split("\n"), after.split("\n")

    def works_alone(parts: list[_Lines], n: int) -> bool:
        edits = [_line_edit(name, "code", old, new, part) for part in parts]
        mixes = ([edits[n]], edits[:n] + edits[n + 1 :])
        return not any(syntax_problem(name, compose(before, mix), is_config) for mix in mixes)

    # First only neighbours that both fail alone. If that isn't enough, all neighbours of one.
    for both in (True, False):
        fails = [not works_alone(parts, n) for n in range(len(parts))]
        joined: list[_Lines] = []
        for n, part in enumerate(parts):
            needed = fails[n - 1] and fails[n] if both else fails[n - 1] or fails[n]
            if joined and joined[-1].touches(part) and needed:
                joined[-1] = joined[-1].joined(part)
            else:
                joined.append(part)
        parts = joined
    return parts


def _line_edit(name: str, kind: Kind, old: list[str], new: list[str], part: _Lines) -> Edit:
    return Edit(
        file=name,
        kind=kind,
        line=min(part.j1 + 1, len(new)),
        before="\n".join(old[part.i1 : part.i2]) if part.i1 < part.i2 else None,
        after="\n".join(new[part.j1 : part.j2]) if part.j1 < part.j2 else None,
        lines=(part.i1, part.i2),
    )


def _kind(name: str, before: str, after: str, part: _Lines, is_config: bool) -> Kind:
    if PurePosixPath(name).suffix not in DATA:
        return "prompt"
    old, new = before.split("\n"), after.split("\n")
    if is_config:
        alone = compose(before, [_line_edit(name, "setting", old, new, part)])
        return "model" if _model(alone) not in (None, _model(before)) else "setting"
    changed = "\n".join(old[part.i1 : part.i2] + new[part.j1 : part.j2])
    return "tool description" if DESCRIPTION.search(changed) else "setting"


def _model(config: str) -> str | None:
    try:
        return Settings.model_validate(tomllib.loads(config)).model.name
    except ValueError:
        return None


# Python


@dataclass(frozen=True)
class _Token:
    type: int
    text: str
    start: tuple[int, int]  # Line, counted from 0, and character.
    end: tuple[int, int]


def _tokens(lines: list[str]) -> list[_Token]:
    """The words of a Python file, without comments. Empty if Python can't read it."""
    source = io.StringIO("\n".join(lines) + "\n", newline="\n")
    skipped = (tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER)
    found: list[_Token] = []
    open_texts: list[tuple[int, int]] = []  # An f-string has several parts, and can hold others.
    try:
        for token in tokenize.generate_tokens(source.readline):
            start, end = (token.start[0] - 1, token.start[1]), (token.end[0] - 1, token.end[1])
            if token.type == tokenize.FSTRING_START:
                open_texts.append(start)
            elif token.type == tokenize.FSTRING_END:
                start = open_texts.pop()
                if not open_texts:
                    found.append(_Token(tokenize.STRING, "", start, end))
            elif not open_texts and token.type not in skipped:
                found.append(_Token(token.type, token.string, start, end))
    except (tokenize.TokenError, SyntaxError):
        return []
    return found


def _in_long_text(tokens: list[_Token], first: int, last: int) -> bool:
    """Whether these lines, or the place between two lines, are in one text of several lines."""
    for token in tokens:
        start, end = token.start[0], token.end[0]
        if token.type == tokenize.STRING and start < end:
            if start <= first and last - 1 <= end if first < last else start < first <= end:
                return True
    return False


@dataclass(frozen=True)
class _Word:
    """A token, or several texts in a row, which Python joins into one."""

    shape: str  # The same for every text, and for every number.
    text: str
    start: int  # Characters from the start of the run.
    end: int
    field: str  # The name in front of it, such as description. Empty if there is none.


def _words(lines: list[str], tokens: list[_Token], first: int, last: int) -> list[_Word] | None:
    """None if a text goes on outside these lines."""
    source = "\n".join(lines[first:last])
    starts = [0]
    for line in lines[first:last]:
        starts.append(starts[-1] + len(line) + 1)
    words: list[_Word] = []
    previous = None
    for n, token in enumerate(tokens):
        if token.end[0] < first or token.start[0] >= last:
            continue
        if token.start[0] < first or token.end[0] >= last:
            return None
        if token.type == tokenize.NEWLINE:
            previous = None
            continue
        start = starts[token.start[0] - first] + token.start[1]
        end = starts[token.end[0] - first] + token.end[1]
        if token.type == previous == tokenize.STRING:
            start = words.pop().start
        value = token.type in (tokenize.STRING, tokenize.NUMBER)
        words.append(
            _Word(
                shape=tokenize.tok_name[token.type] if value else token.text,
                text=source[start:end],
                start=start,
                end=end,
                field=_field(tokens, n) if value else "",
            )
        )
        previous = token.type
    return words


def _field(tokens: list[_Token], n: int) -> str:
    """The name of a value: in `"description": "..."`, `description="..."` and `LIMIT = 5`."""
    while n and tokens[n - 1].type == tokenize.STRING:
        n -= 1
    if n < 2 or tokens[n - 1].text not in (":", "="):
        return ""
    return tokens[n - 2].text.strip("\"'")


def _split_values(
    name: str,
    old: list[str],
    new: list[str],
    run: _Lines,
    old_tokens: list[_Token],
    new_tokens: list[_Token],
) -> list[Edit]:
    """One edit for each changed text or number. Empty if anything else changed too."""
    before = _words(old, old_tokens, run.i1, run.i2)
    after = _words(new, new_tokens, run.j1, run.j2)
    if not before or not after or [w.shape for w in before] != [w.shape for w in after]:
        return []
    source, target = "\n".join(old[run.i1 : run.i2]), "\n".join(new[run.j1 : run.j2])
    edits = [
        Edit(
            file=name,
            kind=_value_kind(b.field),
            line=run.j1 + 1 + target.count("\n", 0, b.start),
            before=a.text,
            after=b.text,
            lines=(run.i1, run.i2),
            part=(a.start, a.end),
        )
        for a, b in zip(before, after, strict=True)
        if a.text != b.text
    ]
    # A comment or a space can be different too. Then the lines stay together.
    alone = [replace(edit, lines=(0, run.i2 - run.i1)) for edit in edits]
    return edits if compose(source, alone) == target else []


def _value_kind(field: str) -> Kind:
    if field == "description":
        return "tool description"
    if field.lower() in ("model", "model_name"):
        return "model"
    return "setting" if field else "code"
