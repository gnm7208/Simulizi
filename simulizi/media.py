"""Look inside pictures, films and recordings, with ffprobe and ffmpeg."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
FILMS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
SOUNDS = {".wav", ".mp3", ".m4a", ".ogg", ".opus", ".flac", ".aac", ".webm"}


class MediaError(Exception):
    """Something is wrong with a file, said so its owner can act on it."""


def missing_tools() -> list[str]:
    return [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]


def run(args: list[str], cwd: Path | None = None, seconds: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=seconds, stdin=subprocess.DEVNULL, check=False)


def probe(path: Path) -> dict:
    """The kind of file, its size on screen and its length in seconds."""
    done = run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,duration:stream_disposition=attached_pic:format=duration", "-of", "json", str(path)], seconds=30)
    try:
        found = json.loads(done.stdout or "{}")
    except ValueError:
        found = {}
    streams = found.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    audio = any(s.get("codec_type") == "audio" for s in streams)
    lengths = [found.get("format", {}).get("duration"), *(s.get("duration") for s in streams)]
    length = max((float(x) for x in lengths if x and re.fullmatch(r"[\d.]+", str(x))), default=0.0)
    if not video and not audio:
        raise MediaError("This file could not be read. It may be damaged, or not a picture, film or recording.")
    return {"width": video["width"] if video else 0, "height": video["height"] if video else 0, "seconds": round(length, 3), "sound": audio}


def silences(path: Path, quiet: str = "-38dB", least: float = 0.16) -> list[tuple[float, float]]:
    done = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", f"silencedetect=noise={quiet}:d={least}", "-f", "null", "-"], seconds=120)
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", done.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", done.stderr)]
    return [(max(0.0, a), b) for a, b in zip(starts, ends + [float("inf")] * (len(starts) - len(ends)))]


def tidy_voice(source: Path, target: Path) -> dict:
    """Turn any recording into an even, trimmed voice track, and note where it pauses. The source is not changed."""
    level = "highpass=f=70,loudnorm=I=-18:TP=-2:LRA=11,aresample=48000"
    draft = target.with_suffix(".tmp.wav")
    try:
        done = run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-vn", "-af", level, "-ac", "1", "-c:a", "pcm_s16le", str(draft)], seconds=300)
        if done.returncode or not draft.exists():
            raise MediaError("This recording could not be read.")
        length = probe(draft)["seconds"]
        quiet = silences(draft)
        start = quiet[0][1] if quiet and quiet[0][0] <= 0.05 else 0.0
        end = quiet[-1][0] if quiet and quiet[-1][1] >= length - 0.05 else length
        if start == float("inf") or end - start < 0.2:
            raise MediaError("Nothing can be heard in this recording. Check the microphone and try again.")
        # Leave a breath on both sides so no word is clipped.
        start, end = max(0.0, start - 0.12), min(length, end + 0.18)
        done = run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(draft), "-c:a", "pcm_s16le", str(target)], seconds=120)
        if done.returncode:
            raise MediaError("This recording could not be saved.")
    finally:
        draft.unlink(missing_ok=True)
    inside = [(round(a - start, 3), round(b - start, 3)) for a, b in quiet if a > start + 0.13 and b < end - 0.19]
    return {"seconds": probe(target)["seconds"], "pauses": inside}
