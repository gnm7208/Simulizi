from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from simulizi.story import Shelf

STORY = """# The Lake

The lake was wide and quiet. Nobody crossed it at night.

One evening a light moved over the water. Atieno saw it first.
"""


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, stdin=subprocess.DEVNULL)


@pytest.fixture
def shelf(tmp_path: Path) -> Shelf:
    return Shelf(tmp_path / "stories")


@pytest.fixture
def slug(shelf: Shelf) -> str:
    return shelf.create("", STORY)


@pytest.fixture(scope="session")
def files(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """One picture, one short film, and one recording with a pause in the middle and silence around it."""
    folder = tmp_path_factory.mktemp("files")
    made = {name: folder / name for name in ("picture.png", "clip.mp4", "voice.wav", "tune.wav", "notes.png")}
    ffmpeg("-f", "lavfi", "-i", "color=c=orange:s=300x200", "-frames:v", "1", str(made["picture.png"]))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=4", "-f", "lavfi", "-i", "sine=500:d=4", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(made["clip.mp4"]))
    ffmpeg("-f", "lavfi", "-i", "sine=300:d=5,volume='if(between(t,1,2)+between(t,2.6,4),0.4,0)':eval=frame", str(made["voice.wav"]))
    ffmpeg("-f", "lavfi", "-i", "sine=200:d=1", str(made["tune.wav"]))
    made["notes.png"].write_text("this is not a picture")
    return made


@pytest.fixture
def put(shelf: Shelf, files: dict[str, Path], tmp_path: Path):
    """Add a copy of a file to a story, the way an upload does."""

    def add(slug: str, name: str, use: str) -> dict:
        received = tmp_path / "received"
        received.write_bytes(files[name].read_bytes())
        return shelf.add_file(slug, name, received, use)

    return add
