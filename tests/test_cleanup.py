"""Runs a copy of cleanup.sh inside a throwaway project. The script deletes only its own folder."""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "cleanup.sh"


def find_bash() -> str:
    git = shutil.which("git")
    assert git, "Git is needed for this test"
    # On Windows, plain "bash" can mean WSL, so use the one that comes with Git.
    for folder in Path(git).resolve().parents:
        if (folder / "bin" / "bash.exe").exists():
            return str(folder / "bin" / "bash.exe")
    bash = shutil.which("bash")
    assert bash, "bash is needed for this test"
    return bash


@pytest.fixture
def dummy(tmp_path):
    project = tmp_path / "dummy project"
    (project / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPT, project / "scripts")
    (project / ".caveat-root").touch()
    (project / "CLAUDE.md").write_text("# Caveat\n", encoding="utf-8")
    (project / "work.txt").write_text("keep me", encoding="utf-8")
    (tmp_path / "neighbour.txt").write_text("not part of the project", encoding="utf-8")
    return project


def clean(project, *args, typed="", cwd=None):
    script = (project / "scripts" / "cleanup.sh").as_posix()
    return subprocess.run(
        [find_bash(), script, *args],
        input=typed.encode(),
        cwd=cwd or project.parent,
        capture_output=True,
        timeout=60,
    )


def test_preview_deletes_nothing(dummy):
    result = clean(dummy, typed="DELETE CAVEAT\n")
    assert result.returncode == 0
    assert b"work.txt" in result.stdout
    assert b"Preview only" in result.stdout
    assert (dummy / "work.txt").exists()


@pytest.mark.parametrize("missing", [".caveat-root", "CLAUDE.md"])
def test_refuses_a_folder_without_both_files(dummy, missing):
    (dummy / missing).unlink()
    result = clean(dummy, "--delete", typed="DELETE CAVEAT\n")
    assert result.returncode == 1
    assert b"Refused" in result.stdout
    assert (dummy / "work.txt").exists()


def test_refuses_another_projects_claude_md(dummy):
    (dummy / "CLAUDE.md").write_text("# Another project\n", encoding="utf-8")
    result = clean(dummy, "--delete", typed="DELETE CAVEAT\n")
    assert b"Refused" in result.stdout
    assert (dummy / "work.txt").exists()


@pytest.mark.parametrize("typed", ["", "\n", "yes\n", "delete caveat\n", "DELETE\n"])
def test_wrong_words_cancel(dummy, typed):
    result = clean(dummy, "--delete", typed=typed)
    assert result.returncode == 1
    assert b"Cancelled" in result.stdout
    assert (dummy / "work.txt").exists()


def test_refuses_from_inside_the_folder(dummy):
    result = clean(dummy, "--delete", typed="DELETE CAVEAT\n", cwd=dummy / "scripts")
    assert b"inside the folder" in result.stdout
    assert (dummy / "work.txt").exists()


def test_right_words_delete_only_that_folder(dummy):
    result = clean(dummy, "--delete", typed="DELETE CAVEAT\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not dummy.exists()
    assert (dummy.parent / "neighbour.txt").exists()


def test_warns_about_uncommitted_work(dummy):
    subprocess.run(["git", "init", "-q", str(dummy)], check=True)
    result = clean(dummy)
    # A repo with no commits yet can't be fully checked, which must also be a warning.
    assert b"WARNING" in result.stdout
    assert b"None found" not in result.stdout
