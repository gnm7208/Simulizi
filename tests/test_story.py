from __future__ import annotations

import pytest

from simulizi.media import MediaError
from simulizi.story import GAP, Shelf, StoryError


def test_a_story_is_kept_and_listed(shelf: Shelf, slug: str):
    story = shelf.load(slug)
    assert story["title"] == "The Lake"
    assert len(story["scenes"]) == 2
    assert [found["slug"] for found in shelf.list()] == [slug]


def test_two_stories_with_one_name(shelf: Shelf):
    assert shelf.create("Same", "One.") != shelf.create("Same", "Two.")


def test_an_empty_script_is_refused(shelf: Shelf):
    with pytest.raises(StoryError):
        shelf.create("Nothing", "  ")


def test_an_old_copy_does_not_overwrite_a_new_one(shelf: Shelf, slug: str):
    mine, theirs = shelf.load(slug), shelf.load(slug)
    mine["title"] = "Mine"
    shelf.save(slug, mine)
    with pytest.raises(StoryError):
        shelf.save(slug, theirs)
    assert shelf.load(slug)["title"] == "Mine"


@pytest.mark.parametrize("name", ["..", "../..", "a/../../b", "/etc", "", "removed"])
def test_a_name_cannot_leave_the_folder(shelf: Shelf, name: str):
    with pytest.raises(StoryError):
        shelf.load(name)


@pytest.mark.parametrize("name", ["../story.json", "../../x", "/etc/passwd", "story.json", ""])
def test_a_file_name_cannot_leave_the_media_folder(shelf: Shelf, slug: str, name: str):
    with pytest.raises(StoryError):
        shelf.file(slug, name)


def test_a_scene_cannot_point_outside(shelf: Shelf, slug: str):
    story = shelf.load(slug)
    story["scenes"][0].update(picture="../../secret.png", move="'; rm", from_=1, seconds=float("nan"))
    saved = shelf.save(slug, story)["scenes"][0]
    assert saved["picture"] == ""
    assert saved["move"] == "in"
    assert saved["seconds"] is None


def test_removing_keeps_the_files(shelf: Shelf, slug: str):
    shelf.remove(slug)
    assert shelf.list() == []
    assert list((shelf.folder / "removed").glob("*/story.json"))


def test_a_recording_is_trimmed_and_sets_the_length(shelf: Shelf, slug: str, put):
    added = put(slug, "voice.wav", "voice")
    assert 2.7 < added["seconds"] < 3.7  # five seconds, with one second of silence at each end
    story = shelf.load(slug)
    story["scenes"][0]["voice"] = added["name"]
    scene = shelf.save(slug, story)["scenes"][0]
    assert scene["length"] == pytest.approx(added["seconds"] + GAP, abs=0.01)
    assert scene["lines"][-1][1] <= scene["length"]


def test_a_file_that_is_not_a_picture(shelf: Shelf, slug: str, put):
    with pytest.raises((StoryError, MediaError)):
        put(slug, "notes.png", "picture")
    assert not list((shelf.path(slug) / "media").glob("*.png"))


def test_subtitles_follow_the_scenes(shelf: Shelf, slug: str):
    text = shelf.subtitles(slug)
    assert "The lake was wide and quiet." in text
    assert text.count("-->") >= 4
