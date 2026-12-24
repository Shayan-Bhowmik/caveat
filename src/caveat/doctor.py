"""Checks that this PC has what Caveat needs."""

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import NamedTuple

MODELS = ("Qwen3.5-4B", "Qwen3.5-2B")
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
    files = sorted((root / "models").glob(f"*{name}*.gguf"))
    if not files:
        return Check(f"Model {name}", False, f"no {name} .gguf file in {root / 'models'}")
    return Check(f"Model {name}", True, files[0].name)


def check_server(root: Path) -> Check:
    folder = root / ".tools" / "llama"
    files = [path for path in folder.rglob("llama-server*") if path.stem == "llama-server"]
    if not files:
        return Check("Model server", False, f"llama-server was not found in {folder}")
    return Check("Model server", True, str(files[0]))
