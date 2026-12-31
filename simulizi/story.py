"""The saved story: one folder for each, holding story.json, its pictures and recordings, and the finished film."""

from __future__ import annotations

import json
import math
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from pathlib import Path

from . import media
from .script import read_script, reading_time, srt, time_captions

SHAPES = {"tall": (1080, 1920), "square": (1080, 1080), "wide": (1920, 1080)}
MOVES = ("in", "out", "left", "right", "up", "down", "still")
GAP = 0.45  # quiet after each line, in seconds
SHORTEST, LONGEST = 1.0, 120.0
FILE = re.compile(r"[a-z0-9][a-z0-9-]{0,60}\.[a-z0-9]{2,5}")
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")


class StoryError(Exception):
    """A request that cannot be done, said so the person can act on it."""


def slugify(text: str, spare: str = "story") -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48].strip("-") or spare


def _text(value: object, length: int) -> str:
    return value.replace("\x00", "")[:length] if isinstance(value, str) else ""


def _number(value: object, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return round(min(high, max(low, float(value))), 3)


def _file(value: object) -> str:
    return value if isinstance(value, str) and FILE.fullmatch(value) else ""


def clean_scene(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    start, end = _number(value.get("from"), 0, 86400), _number(value.get("to"), 0, 86400)
    if start is None or end is None or end - start < 0.1:
        start = end = None
    return {
        "id": value["id"] if isinstance(value.get("id"), str) and re.fullmatch(r"[a-z0-9]{4,16}", value["id"]) else secrets.token_hex(4),
        "words": _text(value.get("words"), 2000),
        "title": _text(value.get("title"), 80),
        "note": _text(value.get("note"), 600),
        "picture": _file(value.get("picture")),
        "from": start,
        "to": end,
        "move": value.get("move") if value.get("move") in MOVES else "in",
        "fit": "whole" if value.get("fit") == "whole" else "fill",
        "voice": _file(value.get("voice")),
        "seconds": _number(value.get("seconds"), SHORTEST, LONGEST),
        "own_sound": value.get("own_sound") is True,
    }


def clean_story(value: object) -> dict:
    """Anything read from a file or a page. What does not make sense is left out."""
    found = value if isinstance(value, dict) else {}
    scenes, seen = [], set()
    for item in found.get("scenes") if isinstance(found.get("scenes"), list) else []:
        scene = clean_scene(item)
        if scene is None or len(scenes) >= 300:
            continue
        if scene["id"] in seen:
            scene["id"] = secrets.token_hex(4)
        seen.add(scene["id"])
        scenes.append(scene)
    volume = _number(found.get("music_volume"), 0, 1)
    version = found.get("version")
    return {
        "title": _text(found.get("title"), 80).strip() or "Untitled story",
        "shape": found.get("shape") if found.get("shape") in SHAPES else "tall",
        "captions": found.get("captions") if found.get("captions") in ("low", "middle", "off") else "low",
        "fade": found.get("fade") is True,
        "music": _file(found.get("music")),
        "music_volume": 0.25 if volume is None else volume,
        "version": version if isinstance(version, int) and not isinstance(version, bool) and version > 0 else 1,
        "scenes": scenes,
    }


def write_whole(path: Path, text: str) -> None:
    """Replace a file in one step, so a crash leaves the old one."""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".save-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _read(path: Path) -> object:
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


class Shelf:
    """All the stories in one folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder.expanduser().resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def path(self, slug: str) -> Path:
        if not SLUG.fullmatch(slug) or not (self.folder / slug / "story.json").is_file():
            raise StoryError("This story is not here any more.")
        return self.folder / slug

    def list(self) -> list[dict]:
        out = []
        for file in self.folder.glob("*/story.json"):
            if not SLUG.fullmatch(file.parent.name):
                continue
            view = self.view(file.parent.name)
            done = [s for s in view["scenes"] if s["voice"]]
            cover = next((s["picture"] for s in view["scenes"] if s["picture"]), "")
            out.append({"slug": view["slug"], "title": view["title"], "scenes": len(view["scenes"]), "voiced": len(done), "seconds": view["seconds"], "cover": cover, "changed": file.stat().st_mtime, "film": view["film"]})
        return sorted(out, key=lambda item: -item["changed"])

    def create(self, title: str, script: str) -> str:
        found, scenes = read_script(script[:200_000])
        if not scenes:
            raise StoryError("Write or paste the story first. A blank line starts a new scene.")
        title = title.strip() or found or "Untitled story"
        moves = ("in", "out", "right", "left")
        for index, scene in enumerate(scenes):
            scene["move"] = moves[index % len(moves)]
        with self.lock:
            base = slug = slugify(title)
            number = 2
            while slug == "removed" or (self.folder / slug).exists():
                slug, number = f"{base}-{number}", number + 1
            (self.folder / slug / "media").mkdir(parents=True)
            write_whole(self.folder / slug / "script.md", script)
            self._save(slug, clean_story({"title": title, "scenes": scenes}))
        return slug

    def _save(self, slug: str, story: dict) -> None:
        write_whole(self.folder / slug / "story.json", json.dumps(story, ensure_ascii=False, indent=1))

    def load(self, slug: str) -> dict:
        return clean_story(_read(self.path(slug) / "story.json"))

    def save(self, slug: str, value: object) -> dict:
        """Save what the page sends. A page that is behind another one is told so and changes nothing."""
        story = clean_story(value)
        with self.lock:
            current = self.load(slug)
            if story["version"] != current["version"]:
                raise StoryError("This story was changed in another window. Reload the page to go on from there.")
            story["version"] += 1
            self._save(slug, story)
        return self.view(slug)

    def remove(self, slug: str) -> None:
        """Move a story to the removed folder. Nothing is erased."""
        with self.lock:
            source = self.path(slug)
            away = self.folder / "removed"
            away.mkdir(exist_ok=True)
            shutil.move(str(source), str(away / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}"))

    # Files. A name is never used twice, so what is known about a file never goes out of date.

    def new_name(self, slug: str, original: str) -> str:
        stem, _, ending = original.rpartition(".")
        return f"{slugify(stem, 'file')[:40].strip('-')}-{secrets.token_hex(3)}.{re.sub('[^a-z0-9]', '', ending.lower())[:5] or 'bin'}"

    def file(self, slug: str, name: str) -> Path:
        path = self.path(slug) / "media" / name
        if not FILE.fullmatch(name) or not path.is_file():
            raise StoryError("This file is not here any more.")
        return path

    def facts(self, slug: str, name: str) -> dict:
        """What is known about a file: its size, its length, and for a voice, its pauses."""
        folder = self.path(slug) / "media"
        if not name or not (folder / name).is_file():
            return {}
        with self.lock:
            known = _read(folder / "facts.json")
            known = known if isinstance(known, dict) else {}
            if not isinstance(known.get(name), dict):
                try:
                    known[name] = media.probe(folder / name)
                except media.MediaError as error:
                    known[name] = {"error": str(error), "seconds": 0}
                write_whole(folder / "facts.json", json.dumps(known, indent=1))
            return known[name]

    def learn(self, slug: str, name: str, facts: dict) -> None:
        folder = self.path(slug) / "media"
        with self.lock:
            known = _read(folder / "facts.json")
            write_whole(folder / "facts.json", json.dumps({**(known if isinstance(known, dict) else {}), name: facts}, indent=1))

    def add_file(self, slug: str, original: str, received: Path, use: str) -> dict:
        """Take in an uploaded picture, film, recording or piece of music."""
        ending = Path(original).suffix.lower()
        folder = self.path(slug) / "media"
        allowed = {"picture": media.PICTURES | media.FILMS, "voice": media.SOUNDS | media.FILMS, "music": media.SOUNDS}.get(use, set())
        if ending not in allowed:
            raise StoryError(f"{ending or 'This kind of file'} cannot be used here. Use one of these: {', '.join(sorted(allowed))}.")
        name = self.new_name(slug, original)
        facts = media.probe(received)
        if use == "picture" and not facts["width"]:
            raise StoryError("There is no picture in this file.")
        if use != "picture" and not facts["sound"]:
            raise StoryError("There is no sound in this file.")
        shutil.move(str(received), str(folder / name))
        (folder / name).chmod(0o644)
        self.learn(slug, name, facts)
        if use != "voice":
            return {"name": name, **facts}
        voice = f"{name.rpartition('.')[0]}-voice.wav"
        found = media.tidy_voice(folder / name, folder / voice)
        self.learn(slug, voice, found)
        return {"name": voice, **found}

    # Timing

    def scene_seconds(self, slug: str, scene: dict) -> float:
        """A recording sets the length. Without one it is the length asked for, then a calm reading, then the film's own."""
        voice = self.facts(slug, scene["voice"]).get("seconds", 0)
        if voice:
            return round(max(voice + GAP, scene["seconds"] or 0), 3)
        if scene["seconds"]:
            return scene["seconds"]
        if scene["words"].strip():
            return round(max(1.5, reading_time(scene["words"]) + GAP), 3)
        clip = scene["to"] - scene["from"] if scene["to"] else self.facts(slug, scene["picture"]).get("seconds", 0)
        return round(min(LONGEST, max(SHORTEST, clip or 3.0)), 3)

    def scene_captions(self, slug: str, scene: dict) -> list[tuple[float, float, str]]:
        voice = self.facts(slug, scene["voice"])
        spoken = voice.get("seconds", 0)
        if spoken:
            return time_captions(scene["words"], 0.05, spoken, voice.get("pauses"))
        return time_captions(scene["words"], 0.1, self.scene_seconds(slug, scene) - GAP / 2)

    def view(self, slug: str) -> dict:
        """The story with everything that is worked out from it."""
        story = self.load(slug)
        at = 0.0
        for scene in story["scenes"]:
            for key in ("picture", "voice"):
                if scene[key] and not (self.folder / slug / "media" / scene[key]).is_file():
                    scene[key] = ""
            scene["starts"] = round(at, 3)
            scene["length"] = self.scene_seconds(slug, scene)
            scene["lines"] = self.scene_captions(slug, scene)
            scene["film"] = Path(scene["picture"]).suffix in media.FILMS
            at += scene["length"]
        film = self.folder / slug / "film.mp4"
        return {**story, "slug": slug, "seconds": round(at, 3), "film": film.stat().st_mtime if film.is_file() else 0}

    def subtitles(self, slug: str) -> str:
        view = self.view(slug)
        return srt([(scene["starts"] + a, scene["starts"] + b, text) for scene in view["scenes"] for a, b, text in scene["lines"]])
