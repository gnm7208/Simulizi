from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from simulizi.film import Studio, movement, titles
from simulizi.story import Shelf


def look(path: Path) -> dict:
    found = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,duration,nb_frames", "-of", "json", str(path)], capture_output=True, check=True).stdout)
    return {stream["codec_type"]: stream for stream in found["streams"]}


def loudness(path: Path) -> float:
    said = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
    return float(said.rsplit("I:", 1)[1].split("LUFS")[0])


def make(shelf: Shelf, slug: str, draft: bool = True) -> dict:
    studio = Studio(shelf)
    studio.start(slug, draft)
    studio.jobs[slug].thread.join(60)
    return studio.look(slug)


def test_a_film_with_everything_in_it(shelf: Shelf, slug: str, put):
    story = shelf.load(slug)
    clip = put(slug, "clip.mp4", "picture")["name"]
    first, second = story["scenes"]
    first.update(picture=put(slug, "picture.png", "picture")["name"], voice=put(slug, "voice.wav", "voice")["name"], title="Braces {\\b0} here", fit="whole")
    second.update(picture=clip, own_sound=True, **{"from": 1, "to": 3})
    second["words"] = "It's 100% true: [a, b]; \\N 'quoted' {\\fs200}"
    story.update(shape="wide", fade=True, music=put(slug, "tune.wav", "music")["name"])
    view = shelf.save(slug, story)

    job = make(shelf, slug)
    assert job["state"] == "ready", job["message"]
    film = shelf.path(slug) / "draft.mp4"
    streams = look(film)
    assert (streams["video"]["width"], streams["video"]["height"]) == (960, 540)
    assert int(streams["video"]["nb_frames"]) == round(view["seconds"] * 30)
    assert float(streams["audio"]["duration"]) == pytest.approx(view["seconds"], abs=0.15)
    assert loudness(film) == pytest.approx(-14, abs=2)


def test_a_scene_is_made_again_only_when_it_changes(shelf: Shelf, slug: str):
    assert make(shelf, slug)["state"] == "ready"
    work = shelf.path(slug) / "work"
    before = {piece.name for piece in work.glob("*.mkv")}
    story = shelf.load(slug)
    story["scenes"][0]["title"] = "New"
    shelf.save(slug, story)
    assert make(shelf, slug)["state"] == "ready"
    assert len(before) == 2
    assert len({piece.name for piece in work.glob("*.mkv")} - before) == 1


def test_stopping_leaves_no_half_made_film(shelf: Shelf, slug: str):
    studio = Studio(shelf)
    studio.start(slug, False)
    studio.stop(slug)
    studio.jobs[slug].thread.join(20)
    assert studio.look(slug)["state"] == "stopped"
    assert not (shelf.path(slug) / "film.mp4").exists()
    assert not list(shelf.path(slug).rglob("*making*"))


@pytest.mark.parametrize("move", ["in", "out", "left", "right", "up", "down"])
def test_a_move_never_shows_outside_the_picture(move: str):
    frames = 40
    parts = dict(part.split("=", 1) for part in movement(move, frames).replace("perspective=", "").split(":"))
    for on in (0, 13, frames - 1):
        at = {key: eval(parts[key].strip("'"), {"W": 1080, "H": 1920, "on": on}) for key in ("x0", "y0", "x1", "y1", "x2", "y2", "x3", "y3")}
        assert all(-1e-6 <= at[f"x{n}"] <= 1080 + 1e-6 and -1e-6 <= at[f"y{n}"] <= 1920 + 1e-6 for n in range(4))
    assert movement("still", frames) == ""


def test_words_cannot_give_commands():
    scene = {"title": "{\\fs200}Big", "note": "", "length": 4, "lines": [(0, 1, "a\nDialogue: x {\\p1}")]}
    events = titles(scene, "tall", "low", False).split("[Events]")[1]
    assert "\\fs200" not in events
    assert "\\p1" not in events
    assert events.count("\nDialogue:") == 2
