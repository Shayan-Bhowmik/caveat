import subprocess
from importlib.metadata import version

import pytest
from typer.testing import CliRunner

from caveat import doctor
from caveat.cli import app


def run(*args):
    return CliRunner().invoke(app, list(args))


@pytest.fixture
def fake_card(monkeypatch):
    """Pretend nvidia-smi exists and gives this answer."""

    def set_answer(stdout="", stderr="", returncode=0):
        monkeypatch.setattr(doctor.shutil, "which", lambda name: name)
        answer = subprocess.CompletedProcess([], returncode, stdout, stderr)
        monkeypatch.setattr(doctor.subprocess, "run", lambda *a, **k: answer)

    return set_answer


def test_version():
    result = run("--version")
    assert result.exit_code == 0
    assert result.output.strip() == f"caveat {version('caveat')}"


def test_doctor_reports_everything_missing_without_crashing(tmp_path, monkeypatch):
    monkeypatch.setenv("CAVEAT", str(tmp_path))
    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    result = run("doctor")
    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    missing = [line for line in result.output.splitlines() if line.startswith("MISSING")]
    names = [line.split("  ")[1].split(":")[0] for line in missing]
    assert names[0] == "Graphics card"
    assert names[-3:] == ["Model Qwen3.5-4B", "Model Qwen3.5-2B", "Model server"]


def test_doctor_is_ready_when_everything_is_there(tmp_path, monkeypatch, fake_card):
    monkeypatch.setenv("CAVEAT", str(tmp_path))
    monkeypatch.setattr(doctor, "MIN_FREE_GB", 0)
    fake_card("Some GPU, 100 MiB, 6141 MiB\n")
    server = tmp_path / ".tools" / "llama" / "bin" / "llama-server.exe"
    models = [tmp_path / "models" / f"{name}-Q4_K_M.gguf" for name in doctor.MODELS]
    for file in [server, *models]:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    result = run("doctor")
    assert result.exit_code == 0
    assert "Some GPU, 100 MiB of 6141 MiB in use" in result.output
    assert "MISSING" not in result.output


def test_broken_driver_is_reported(fake_card):
    fake_card(stderr="driver not loaded", returncode=9)
    check = doctor.check_graphics_card()
    assert not check.ok
    assert "driver not loaded" in check.detail


def test_low_disk_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "MIN_FREE_GB", 10**9)
    assert not doctor.check_disk(tmp_path).ok
