"""The website may not keep an invented number from the first design."""

import check_site
import pytest


def test_every_sample_is_really_in_the_mock_up():
    raw = " ".join(file.read_text(encoding="utf-8") for file in check_site.MOCKUP)
    text = check_site.text_of(raw) + " " + raw
    assert [each for each in check_site.SAMPLES if not check_site.has(text, each)] == []


def test_no_sample_is_left_on_the_site():
    files = check_site.pages()
    names = {file.name for file in files}
    assert {"page.tsx", "Playground.tsx", "benchmark.json", "layout.tsx"} <= names
    assert check_site.problems(files) == []


@pytest.mark.parametrize("sample", ["33/40", "late-refund", "2.8 GB"])
def test_a_sample_is_found_even_between_tags(tmp_path, sample):
    file = tmp_path / "page.html"
    half = len(sample) // 2
    file.write_text(f"<p>{sample[:half]}<b>{sample[half:]}</b></p>", encoding="utf-8")
    assert check_site.problems([file]) == [f"page.html: {sample}"]


def test_other_numbers_are_not_mistaken_for_a_sample():
    assert check_site.has("1/20 false alarms", "1/20")
    assert not check_site.has("11/20", "1/20")
    assert not check_site.has("1/200", "1/20")
