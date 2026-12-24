# Decisions

Earlier choices are in "Decisions so far" in `PLAN.md`.

| Date | Ticket | Decision | Why |
| --- | --- | --- | --- |
| 24 Dec 2026 | T00 | `env.sh` tries `py -3.12`, then `py -V:Astral/CPython3.12` | `py -3.12` finds nothing on this PC. Its only 3.12 was installed by uv, under that name. `.venv` needs that Python to stay installed |
| 24 Dec 2026 | T00 | Deleting is tested by `tests/test_cleanup.py` on throwaway projects in the temp folder, which `env.sh` puts in `.cache/tmp` | T00 asks for the test, but only Shayan may run `cleanup.sh --delete` on the real project. The script can only delete the folder it sits in |
| 24 Dec 2026 | T00 | Claude Code may run the deletion tests on throwaway projects | Shayan allowed it. `cleanup.sh --delete` on the real project stays blocked and is only for Shayan |
| 24 Dec 2026 | T00 | `CLAUDE.md`, `PRD.md`, `PLAN.md` and `TICKETS.md` are not in the public repo | Shayan added them to `.gitignore`. They exist only on this PC, so they need their own backup |
| 24 Dec 2026 | T00 | Clean-up warns about unpushed work but doesn't refuse | The typed confirmation comes after the warning, so the choice stays with Shayan |
| 24 Dec 2026 | T00 | The footprint stores names only, never the values of environment variables | Values can be secrets |
| 24 Dec 2026 | T00 | Only Typer is a dependency so far | Pydantic, httpx and SciPy are added by the tickets that use them |
