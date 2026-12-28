"""Checks that this PC has what Caveat needs."""

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple

from caveat.server import MODELS, find_model, find_server

MIN_FREE_GB = 10  # The two models need about 5 GB, plus room for saved runs.


class Check(NamedTuple):
    name: str
    ok: bool
    detail: str


def project_root() -> Path:
    """The folder that holds models/ and .tools/. env.sh sets CAVEAT."""
    return Path(os.environ.get("CAVEAT") or Path.cwd())


def check_pc(root: Path) -> list[Check]:
    return [
        Check("Python", True, platform.python_version()),
        check_graphics_card(),
        check_disk(root),
        *(check_model(root, name) for name in MODELS),
        check_server(root),
    ]


def check_graphics_card() -> Check:
    name = "Graphics card"
    command = shutil.which("nvidia-smi")
    if command is None:
        return Check(name, False, "nvidia-smi was not found. Install or repair the NVIDIA driver")
    query = [command, "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"]
    try:
        result = subprocess.run(query, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check(name, False, f"nvidia-smi did not answer ({error}). Restart the PC and retry")
    if result.returncode != 0:
        reason = (result.stderr or result.stdout).strip()
        return Check(name, False, f"nvidia-smi failed: {reason}. Check the NVIDIA driver")
    card, used, total = result.stdout.splitlines()[0].rsplit(", ", 2)
    return Check(name, True, f"{card}, {used} of {total} in use")


def check_disk(root: Path) -> Check:
    free_gb = shutil.disk_usage(root).free / 1024**3
    detail = f"{free_gb:.0f} GB free"
    if free_gb < MIN_FREE_GB:
        return Check("Free disk", False, f"{detail}. Free up at least {MIN_FREE_GB} GB")
    return Check("Free disk", True, detail)


def check_model(root: Path, name: str) -> Check:
    file = find_model(root, name)
    if file is None:
        return Check(f"Model {name}", False, "not downloaded. Run: bash scripts/get_model.sh")
    return Check(f"Model {name}", True, file.name)


def check_server(root: Path) -> Check:
    file = find_server(root)
    if file is None:
        return Check("Model server", False, "not downloaded. Run: bash scripts/get_llama.sh")
    return Check("Model server", True, str(file))
