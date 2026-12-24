# Decisions

Earlier choices are in "Decisions so far" in `PLAN.md`.

| Date | Ticket | Decision | Why |
| --- | --- | --- | --- |
| 24 Dec 2026 | T00 | `env.sh` tries `py -3.12`, then `py -V:Astral/CPython3.12` | `py -3.12` finds nothing on this PC. Its only 3.12 was installed by uv, under that name. `.venv` needs that Python to stay installed |
| 24 Dec 2026 | T00 | Deleting is tested by `tests/test_cleanup.py` on throwaway projects in the temp folder, which `env.sh` puts in `.cache/tmp` | T00 asks for the test, but only Shayan may run `cleanup.sh --delete` on the real project. The script can only delete the folder it sits in |
| 24 Dec 2026 | T00 | Claude Code doesn't run the deletion tests until Shayan says it may | `.claude/settings.json` blocks `cleanup.sh --delete`, and running it through pytest would get around that |
| 24 Dec 2026 | T00 | Clean-up warns about unpushed work but doesn't refuse | The typed confirmation comes after the warning, so the choice stays with Shayan |
| 24 Dec 2026 | T00 | The footprint stores names only, never the values of environment variables | Values can be secrets |
| 24 Dec 2026 | T00 | Only Typer is a dependency so far | Pydantic, httpx and SciPy are added by the tickets that use them |
