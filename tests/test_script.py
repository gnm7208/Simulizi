from __future__ import annotations

import pytest

from simulizi.script import captions, read_script, srt, time_captions

TABLE = """# 02. Luanda Magere

Notes for the editor that are not narration.

| # | Time | Narration | Picture | On-screen text |
|---|------|-----------|---------|----------------|
| 1 | 0:00-0:05 | "No spear could **pierce** him." | A giant on a hill | HOW DID HE FALL? |
| 2 | 0:05-0:12 | The Luo of Kano tell of him. | The plain \\| at dusk | |
"""


def test_reads_a_storyboard():
    title, scenes = read_script(TABLE)
    assert "Luanda Magere" in title
    assert [scene["words"] for scene in scenes] == ["No spear could pierce him.", "The Luo of Kano tell of him."]
    assert scenes[0]["title"] == "HOW DID HE FALL?"
    assert scenes[0]["note"] == "A giant on a hill"
    assert (scenes[1]["from"], scenes[1]["to"]) == (5, 12)


def test_reads_plain_paragraphs():
    title, scenes = read_script("# The Lake\n\nIt was quiet.\n\nA light moved.")
    assert title == "The Lake"
    assert [scene["words"] for scene in scenes] == ["It was quiet.", "A light moved."]


@pytest.mark.parametrize("text", ["", "   \n\n ", "# Only a title"])
def test_nothing_to_read(text: str):
    assert read_script(text)[1] == []


def test_captions_keep_every_word_and_stay_short():
    text = "The people of the lake tell of a warrior whose body was made of stone, and no enemy could wound him. He laughed."
    lines = captions(text)
    assert " ".join(lines) == text
    assert max(map(len, lines)) <= 42
    assert not any(line.split()[-1] in {"a", "the", "of", "and"} for line in lines)


def test_caption_times_are_in_order_and_inside_the_voice():
    timed = time_captions("No spear could pierce him. No arrow could cut him. So how did he fall?", 10, 15, [])
    assert timed[0][0] == 10
    assert timed[-1][1] == pytest.approx(15)
    assert all(a < b for a, b, _ in timed)
    assert all(first[1] <= second[0] + 1e-6 for first, second in zip(timed, timed[1:]))


def test_captions_change_in_the_pauses():
    timed = time_captions("No spear could pierce him. No arrow could cut him.", 0, 5, [(2.0, 2.6)])
    assert 2.0 <= timed[0][1] <= 2.6


def test_srt():
    text = srt([(0, 1.5, "One"), (3661.25, 3662, "Two")])
    assert "00:00:00,000 --> 00:00:01,500\nOne" in text
    assert "01:01:01,250 --> 01:01:02,000\nTwo" in text
