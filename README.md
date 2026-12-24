# Caveat

A testing tool for AI agents. It tells you whether a change broke your agent, at which step, and which exact edit caused it.

**Status:** early development. Nothing here is ready to use yet, and accuracy is not measured yet.

## Working on it (Windows, Git Bash)

```bash
source env.sh                  # keeps everything inside this folder, prints Ready
pip install -e ".[dev]"
caveat doctor
pytest
```

Apache 2.0 licence.
