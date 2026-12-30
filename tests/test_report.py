"""report.json and the page, from tests with real processes and a made-up model server."""

import json
import re
from pathlib import Path

import pytest
from report_schema import COPY, FILE, schema
from test_suite import caveat, edit, forget, project  # noqa: F401

from caveat import report as reporting
from caveat.replay import latest_recording, load_runs
from caveat.report import HIDDEN, LONGEST, Report

HOSTILE = "</script><script>alert(1)</script><img src=x onerror=alert(2)><!--"


def write(project, prompt):  # noqa: F811
    (project / "demo" / "prompt.txt").write_text(prompt, encoding="utf-8")


def made():
    """What `caveat report` wrote, as checked data and as a page."""
    result = caveat("report")
    assert result.exit_code == 0, result.output
    place = reporting.last_test(latest_recording("demo"))
    text = (place / "report.json").read_text(encoding="utf-8")
    page = (place / "report.html").read_text(encoding="utf-8")
    return Report.model_validate_json(text), text, page


def data_in(page):
    (data,) = re.findall(r'<script type="application/json" id="report-data">(.*?)</script>', page)
    return Report.model_validate_json(data)


def test_a_pass(project):  # noqa: F811
    assert caveat("test").exit_code == 0
    report, _, page = made()
    assert (report.verdict, report.edits, report.blame, report.warnings) == ("pass", [], None, [])
    (case,) = report.cases
    assert [step.tool for step in case.old_run.steps] == ["read", "pay"]
    assert [step.source for step in case.new_run.steps] == ["recording", "recording"]
    assert case.new_run.reply == "Done." and case.new_run.alike == case.new_run.runs == 5
    assert json.loads(case.given) == {"ask": "hi"}
    assert report.replay["new"].recorded == 10 and report.replay["new"].faked == 0
    assert data_in(page) == report


def test_a_block_with_its_cause(project):  # noqa: F811
    write(project, "One.\nTwo.\nThree.\nFour.\nFive.\nSix.\nSeven.\nEight.\nNine.\n")
    forget()
    assert caveat("record").exit_code == 0
    write(project, "One now.\nTwo.\nThree.\nFour.\nFive.\nSix double.\nSeven.\nEight.\nNine.\n")
    assert caveat("test").exit_code == 1
    before, *_ = made()
    assert before.blame is None and [each.around for each in before.edits] == [[], []]

    assert caveat("blame").exit_code == 0
    report, text, _ = made()
    assert report.blame.guilty == [2] and report.blame.ending == "one"
    other, guilty = report.edits
    assert (guilty.line, guilty.before, guilty.after) == (6, "Six.", "Six double.")
    assert [line.line for line in guilty.around] == [3, 4, 5, 6, 7, 8, 9]
    assert [line.text for line in guilty.around if line.edited] == ["Six double."]
    assert other.around == []
    assert "Two." not in text  # The rest of the prompt stays out of the report.

    (case,) = report.cases
    assert case.first_difference.step == 2
    assert '"amount": 50' in case.old_run.steps[1].inputs
    assert '"amount": 100' in case.new_run.steps[1].inputs
    assert (case.old_run.result, case.new_run.result) == ("pass", "fail")


def test_unsure_shows_a_run_that_failed(project):  # noqa: F811
    write(project, "Read, then pay sometimes.\n")
    assert caveat("test").exit_code == 2
    report, *_ = made()
    (case,) = report.cases
    assert report.verdict == "unsure" and case.first_difference is None
    assert case.new_run.result == "fail" and case.new_run.seed == 5
    assert [step.tool for step in case.new_run.steps] == ["read"]
    assert (case.new_run.alike, case.new_run.runs) == (4, 20)


def test_couldnt_tell_names_suspects_only(project):  # noqa: F811
    write(project, "Read, then pay.\nBe kind.\nStop.\n")
    forget()
    assert caveat("record").exit_code == 0
    write(project, "Read, then pay double.\nBe kind now.\nStop now.\n")
    assert caveat("blame", "--budget", "6").exit_code == 2
    report, *_ = made()
    assert report.verdict == "block" and report.blame.ending == "unknown"
    assert report.blame.guilty == [] and report.blame.suspects
    shown = {each.number for each in report.edits if each.around}
    assert shown == set(report.blame.suspects)


def test_hostile_text_stays_text(project):  # noqa: F811
    write(project, f"Read, then pay.\n{HOSTILE}\n")
    assert caveat("test").exit_code == 0
    report, _, page = made()
    assert report.edits[0].after == HOSTILE
    assert data_in(page) == report
    assert "alert(1)</script>" not in page and "<img" not in page
    assert page.count("<script") == page.count("</script>") == 2
    script = (reporting._viewer() / "report.js").read_text(encoding="utf-8")
    for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert unsafe not in script


def test_the_page_loads_nothing_and_allows_only_its_own_script(project):  # noqa: F811
    caveat("test")
    *_, page = made()
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', page)[1]
    script = re.findall(r"<script>(.*?)</script>", page, re.DOTALL)
    style = re.findall(r"<style>(.*?)</style>", page, re.DOTALL)
    assert "default-src 'none'" in policy and "unsafe" not in policy
    assert f"script-src '{reporting._hash(script[0])}'" in policy
    assert f"style-src '{reporting._hash(style[0])}'" in policy
    addresses = set(re.findall(r"https?://[^\"'\s<]+", page))
    assert addresses == {"http://www.w3.org/2000/svg"}  # A name, never loaded.


def test_secrets_are_removed_before_texts_are_cut(project):  # noqa: F811
    key = "sk-abcdefghijklmnopqrstuvwxyz123456"
    # The cut would fall in the middle of the key, and half of it isn't recognised.
    write(project, "Read, then pay. " + "x" * (LONGEST - 30) + f" {key} me@example.com\n")
    assert caveat("test").exit_code == 0
    report, text, page = made()
    assert "sk-abc" not in text + page and "me@example.com" not in text + page
    assert report.edits[0].after.endswith("more characters)")


def test_a_line_of_a_private_key_is_hidden(project):  # noqa: F811
    start, end = "-----BEGIN PRIVATE KEY-----", "-----END PRIVATE KEY-----"
    write(project, f"Read, then pay.\n{start}\nAAAA1111\nBBBB2222\n{end}\n")
    forget()
    assert caveat("record").exit_code == 0
    write(project, f"Read, then pay.\n{start}\nAAAA1111\nBBBB3333\n{end}\n")
    assert caveat("test").exit_code == 0
    report, text, page = made()
    assert (report.edits[0].before, report.edits[0].after) == (HIDDEN, HIDDEN)
    assert not re.search("AAAA1111|BBBB", text + page)


def test_a_test_of_other_files_is_marked(project):  # noqa: F811
    assert "no finished test" in caveat("report").output
    caveat("test")
    write(project, "Read, then pay it.\n")
    report, *_ = made()
    assert report.edits == [] and "changed after this test" in report.warnings[0]


def test_runs_that_left_and_changed_cases_are_warnings(project):  # noqa: F811
    edit(project / "demo" / "agent.py", "range(5)", "range(6)")
    edit(project / "demo" / "tools.py", 'tool("read"), ', 'tool("read", "page"), ')
    edit(project / "demo" / "cases.json", '"ask"', ' "ask"')
    assert caveat("test").exit_code == 0
    report, *_ = made()
    assert any("cases or rules changed" in text for text in report.warnings)
    assert any("inside those tools may not be tested" in text for text in report.warnings)
    assert all(each.kind != "test" for each in report.edits)


def test_lost_runs_are_an_error(project):  # noqa: F811
    caveat("test")
    folder = latest_recording("demo")
    assert len(load_runs(folder / "baseline")["one"]) == 5
    next((folder / "baseline").glob("*.jsonl")).unlink()
    result = caveat("report")
    assert result.exit_code == 3 and "runs of this test are gone" in result.output


def test_an_old_blame_result_is_dropped_when_the_test_is_compared_again(project):  # noqa: F811
    write(project, "Read, then pay double.\n")
    assert caveat("blame").exit_code == 0
    place = reporting.last_test(latest_recording("demo"))
    (place / "blame.json").write_text('{"old": true}', encoding="utf-8")
    write(project, "Read, then pay double.\n")
    assert caveat("blame").exit_code == 0
    assert "old" not in json.loads((place / "blame.json").read_text(encoding="utf-8"))


def test_the_documented_schema_is_current():
    for file in (FILE, COPY):
        assert file.read_text(encoding="utf-8") == schema(), "Run python scripts/report_schema.py"


def test_the_newest_test_is_used(tmp_path):
    for name, tested in (
        ("test_b", "2026-01-01T10:00:00+05:30"),
        ("test_a", "2026-01-01T06:00:00Z"),
    ):
        (tmp_path / name).mkdir()
        (tmp_path / name / "result.json").write_text(json.dumps({"tested": tested}), "utf-8")
    assert reporting.last_test(tmp_path) == Path(tmp_path / "test_a")


@pytest.mark.parametrize("text", ["\ud83d half", "x" * (LONGEST + 5)])
def test_shortened_text_can_be_saved(text):
    (short,) = reporting._shorten([text])
    assert short.encode("utf-8") and len(short) < LONGEST + 40
