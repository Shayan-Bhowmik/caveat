"""Tests the download function and the speed test's judging, without internet or a model."""

import hashlib
import importlib.util
import json
import os
import subprocess
from pathlib import Path

import pytest
from test_cleanup import find_bash

from caveat.model import text_reply, tool_reply

ROOT = Path(__file__).parents[1]
DATA = bytes(range(256)) * 40

spec = importlib.util.spec_from_file_location("speed_test", ROOT / "scripts" / "speed_test.py")
speed_test = importlib.util.module_from_spec(spec)
spec.loader.exec_module(speed_test)


@pytest.fixture
def source(tmp_path):
    file = tmp_path / "source.bin"
    file.write_bytes(DATA)
    return file


def fetch(source, target, sha256=None):
    sha256 = sha256 or hashlib.sha256(DATA).hexdigest()
    script = 'source "$1"; fetch "$2" "$3" "$4" "$5"'
    library = (ROOT / "scripts" / "fetch.sh").as_posix()
    arguments = [library, source.as_uri(), target.as_posix(), str(len(DATA)), sha256]
    return subprocess.run(
        [find_bash(), "-c", script, "bash", *arguments],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "FETCH_WAIT": "0"},
    )


def test_downloads_once(source, tmp_path):
    target = tmp_path / "new folder" / "file.bin"
    result = fetch(source, target)
    assert result.returncode == 0, result.stdout + result.stderr
    assert target.read_bytes() == DATA
    source.unlink()  # A second download would now fail.
    assert "Already have" in fetch(source, target).stdout


def test_carries_on_from_a_partial_download(source, tmp_path):
    target = tmp_path / "file.bin"
    # A different first byte shows whether the partial file was kept or fetched again.
    kept = b"X" + DATA[1:5000]
    (tmp_path / "file.bin.part").write_bytes(kept)
    whole = kept + DATA[5000:]
    result = fetch(source, target, hashlib.sha256(whole).hexdigest())
    assert result.returncode == 0, result.stdout + result.stderr
    assert target.read_bytes() == whole


def test_wrong_file_is_never_kept(source, tmp_path):
    target = tmp_path / "file.bin"
    result = fetch(source, target, "0" * 64)
    assert result.returncode == 1
    assert "not the expected file" in result.stdout
    assert not target.exists()
    assert not (tmp_path / "file.bin.part").exists()


def test_model_list_is_complete():
    models = json.loads((ROOT / "models.lock.json").read_text(encoding="utf-8"))
    assert list(models) == list(speed_test.server.MODELS)
    for model in models.values():
        assert model["source"].endswith(model["file"])
        assert len(model["sha256"]) == 64


@pytest.mark.parametrize(
    ("reply", "valid"),
    [
        (tool_reply("find_order", order_id="A1"), True),
        (tool_reply("issue_refund", order_id="A1", amount=5), True),
        (text_reply("I can't help"), False),
        (tool_reply("invented_tool", order_id="A1"), False),
        (tool_reply("find_order"), False),
        (tool_reply("find_order", order_id="A1", extra="x"), False),
        (tool_reply("issue_refund", order_id="A1", amount="5"), False),
        (tool_reply("issue_refund", order_id="A1", amount=True), False),
    ],
)
def test_speed_test_judges_tool_calls(reply, valid):
    assert speed_test.is_valid(reply) is valid
