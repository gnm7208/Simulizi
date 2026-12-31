"""Make the film. Each scene is its own small file, so changing one scene does not mean making the rest again."""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import media
from .story import SHAPES, Shelf, StoryError

RECIPE = 1  # raise this when the way a scene is made changes, so old pieces are not reused
FPS = 30
RATE = 48000
AT_ONCE = 2
NICE = ["nice", "-n", "10"] if os.name == "posix" else []
FONT = "Noto Sans"


def _clock(seconds: float) -> str:
    hundredths = max(0, round(seconds * 100))
    return f"{hundredths // 360000}:{hundredths // 6000 % 60:02}:{hundredths // 100 % 60:02}.{hundredths % 100:02}"


def _safe(text: str) -> str:
    """Words as they are: braces and backslashes would be read as commands."""
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def titles(scene: dict, shape: str, captions: str, placeholder: bool) -> str:
    """The words on the picture, in the format ffmpeg draws."""
    width, height = SHAPES[shape]
    size = round(min(width, height) * 0.06)
    side = round(width * 0.09)
    low = round(height * (0.2 if shape == "tall" else 0.09))
    styles = [
        f"Style: Words,{FONT},{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H90000000,-1,0,0,0,100,100,0,0,1,{size * 0.075:.1f},0,{5 if captions == 'middle' else 2},{side},{side},{0 if captions == 'middle' else low},1",
        f"Style: Title,{FONT},{round(size * 1.45)},&H00FFFFFF,&H00FFFFFF,&H00101010,&H90000000,-1,0,0,0,100,100,1,0,1,{size * 0.1:.1f},0,8,{side},{side},{round(height * 0.13)},1",
        f"Style: Note,{FONT},{round(size * 0.62)},&H00C9C3BD,&H00FFFFFF,&H00101010,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,{side},{side},0,1",
    ]
    events = []
    if placeholder and scene["note"]:
        events.append(f"Dialogue: 0,{_clock(0)},{_clock(scene['length'])},Note,,0,0,0,,{_safe(scene['note'])}")
    if scene["title"].strip():
        events.append(f"Dialogue: 1,{_clock(0.1)},{_clock(min(3.2, scene['length'] - 0.1))},Title,,0,0,0,,{{\\fad(180,260)}}{_safe(scene['title'])}")
    if captions != "off":
        events += [f"Dialogue: 2,{_clock(a)},{_clock(b)},Words,,0,0,0,,{_safe(text)}" for a, b, text in scene["lines"]]
    return "\n".join(
        ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
         "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
         *styles, "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text", *events, ""]
    )


def movement(move: str, frames: int) -> str:
    """A slow camera move over a still picture. The perspective filter moves by parts of a pixel, so it does not shake."""
    if move == "still" or frames < 2:
        return ""
    along = f"(on/{frames - 1})"
    zoom = {"in": f"(1+0.12*{along})", "out": f"(1.12-0.12*{along})"}.get(move, "1.12")
    room_x, room_y = f"(W-W/{zoom})", f"(H-H/{zoom})"
    x = {"left": f"{room_x}*(1-{along})", "right": f"{room_x}*{along}"}.get(move, f"{room_x}/2")
    y = {"up": f"{room_y}*(1-{along})", "down": f"{room_y}*{along}"}.get(move, f"{room_y}/2")
    x2, y2 = f"{x}+W/{zoom}", f"{y}+H/{zoom}"
    return f"perspective=x0='{x}':y0='{y}':x1='{x2}':y1='{y}':x2='{x}':y2='{y2}':x3='{x2}':y3='{y2}':interpolation=cubic:eval=frame"


def framing(fit: str, width: int, height: int) -> str:
    """Fill the frame, or show the whole picture on a blurred copy of itself. Starts at [0:v] and ends open."""
    cover = f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,crop={width}:{height}"
    if fit == "fill":
        return f"[0:v]{cover},setsar=1,format=yuv420p"
    small = f"{max(2, width // 8 * 2)}:{max(2, height // 8 * 2)}"
    return (
        f"[0:v]split[a][b];[a]scale={small}:force_original_aspect_ratio=increase,crop={small},gblur=sigma=9,scale={width}:{height},eq=brightness=-0.12:saturation=0.8[back];"
        f"[b]scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos[front];[back][front]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p"
    )


class Stopped(Exception):
    """The person asked for it to stop."""


class Job:
    """One film being made."""

    def __init__(self, shelf: Shelf, slug: str, draft: bool) -> None:
        self.shelf, self.slug, self.draft = shelf, slug, draft
        self.state, self.message, self.done, self.total = "working", "", 0, 1
        self.stopping = threading.Event()
        self.processes: set[subprocess.Popen] = set()
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._work, daemon=True)

    def look(self) -> dict:
        return {"state": self.state, "message": self.message, "done": self.done, "total": self.total, "draft": self.draft}

    def stop(self) -> None:
        self.stopping.set()
        with self.lock:
            for process in self.processes:
                process.kill()  # a request to end is not heard by an ffmpeg that is stuck

    def _work(self) -> None:
        try:
            self._make()
            self.state = "ready"
        except Stopped:
            self.state = "stopped"
        except (StoryError, media.MediaError) as error:
            self.state, self.message = "failed", str(error)
        except Exception as error:  # noqa: BLE001 - the page must always hear how it ended
            self.state, self.message = "failed", f"Something went wrong: {error}"

    def _run(self, args: list[str], cwd: Path, what: str, longest: float) -> None:
        with self.lock:
            if self.stopping.is_set():
                raise Stopped
            process = subprocess.Popen([*NICE, *args], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
            self.processes.add(process)
        try:
            _, errors = process.communicate(timeout=longest)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise StoryError(f"{what} took too long, so it was stopped. Try again when the computer is less busy.") from None
        finally:
            with self.lock:
                self.processes.discard(process)
        if self.stopping.is_set():
            raise Stopped
        if process.returncode:
            raise StoryError(f"{what} could not be made. ffmpeg said: {errors.strip()[-300:] or 'nothing'}")

    def _piece(self, story: dict, scene: dict, index: int, work: Path) -> str:
        """One scene: picture, words and sound, exactly as long as it should be. Gives the name of its file."""
        width, height = SHAPES[story["shape"]]
        if self.draft:
            width, height = width // 2, height // 2
        frames = round((scene["starts"] + scene["length"]) * FPS) - round(scene["starts"] * FPS)
        words = titles(scene, story["shape"], story["captions"], self.draft and not scene["picture"])
        facts = self.shelf.facts(self.slug, scene["picture"])
        recipe = [RECIPE, width, height, frames, words, story["fade"], [scene[key] for key in ("picture", "from", "to", "move", "fit", "voice", "own_sound")]]
        name = hashlib.sha256(json.dumps(recipe).encode()).hexdigest()[:20]
        piece = work / f"{name}.mkv"
        if piece.is_file():
            os.utime(piece)
            return piece.name
        (work / f"{name}.ass").write_text(words, "utf-8")

        what = f"Scene {index + 1}"
        source: list[str] = []
        sound = ""
        length = frames / FPS
        if not scene["picture"]:
            source = ["-f", "lavfi", "-i", f"color=c=0x1b1d2a:s={width}x{height}:r={FPS}"]
            chain = "[0:v]format=yuv420p"
        elif scene["film"]:
            whole = facts.get("seconds", 0)
            part = scene["to"] and scene["from"] < whole - 0.1  # a part past the end of the film is not used
            start = scene["from"] if part else 0
            clip = max(0.1, (min(scene["to"], whole) if part else whole) - start)
            # A chosen part is slowed down or sped up to fit the voice, but never so much that it looks wrong.
            pace = min(2.0, max(0.5, length / clip)) if part else 1.0
            source = ["-ss", f"{start:.3f}", "-t", f"{clip:.3f}", "-i", f"../media/{scene['picture']}"]
            chain = f"{framing(scene['fit'], width, height)},setpts=(PTS-STARTPTS)*{pace:.5f},fps={FPS},tpad=stop=-1:stop_mode=clone"
            if scene["own_sound"] and facts.get("sound"):
                sound = f"[0:a]asetpts=PTS-STARTPTS,atempo={1 / pace:.5f},volume={0.35 if scene['voice'] else 1}"
        else:
            source = ["-i", f"../media/{scene['picture']}"]
            move = movement(scene["move"], frames)
            chain = f"{framing(scene['fit'], width, height)},loop=-1:1,setpts=N/{FPS}/TB{',' + move if move else ''}"
        chain += f",ass={name}.ass"
        if story["fade"]:
            chain += f",fade=in:st=0:d=0.3,fade=out:st={max(0, length - 0.3):.3f}:d=0.3"
        # Both streams must end by themselves. A repeated picture next to a recording never does.
        chain += f",trim=end_frame={frames},format=yuv420p[v]"

        end = f"aresample={RATE},aformat=sample_fmts=s16:channel_layouts=stereo,apad,atrim=end_sample={frames * RATE // FPS}[a]"
        if scene["voice"]:
            source += ["-i", f"../media/{scene['voice']}"]
        else:
            source += ["-f", "lavfi", "-i", f"anullsrc=r={RATE}:cl=stereo"]
        chain += f";{sound}[own];[own][1:a]amix=inputs=2:duration=longest:normalize=0,{end}" if sound else f";[1:a]{end}"
        quality = ["-preset", "ultrafast", "-crf", "27"] if self.draft else ["-preset", "veryfast", "-crf", "18"]
        making = work / f"{name}.making.mkv"
        try:
            self._run(
                ["ffmpeg", "-v", "error", "-y", *source, "-filter_complex", chain, "-map", "[v]", "-map", "[a]", "-frames:v", str(frames), "-r", str(FPS),
                 "-threads", "4", "-c:v", "libx264", *quality, "-g", str(FPS * 2), "-c:a", "pcm_s16le", making.name], work, what, 120 + length * 60,
            )
            os.replace(making, piece)
        finally:
            making.unlink(missing_ok=True)
        return piece.name

    def _make(self) -> None:
        story = self.shelf.view(self.slug)
        if not story["scenes"]:
            raise StoryError("There are no scenes to film yet.")
        folder = self.shelf.path(self.slug)
        work = folder / "work"
        work.mkdir(exist_ok=True)
        self.total = len(story["scenes"]) + 1
        with ThreadPoolExecutor(AT_ONCE) as pool:
            waiting = []
            for index, scene in enumerate(story["scenes"]):
                future = pool.submit(self._piece, story, scene, index, work)
                future.add_done_callback(lambda _: setattr(self, "done", self.done + 1))
                waiting.append(future)
            try:
                pieces = [future.result() for future in waiting]
            except BaseException:
                self.stop()
                raise
        self._join(story, pieces, folder, work)
        self.done = self.total
        for old in work.iterdir():
            if time.time() - old.stat().st_mtime > 14 * 86400:
                old.unlink(missing_ok=True)

    def _join(self, story: dict, pieces: list[str], folder: Path, work: Path) -> None:
        name = "draft.mp4" if self.draft else "film.mp4"
        listing = work / f"{name}.txt"
        listing.write_text("".join(f"file '{piece}'\n" for piece in pieces), "utf-8")
        args = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing.name]
        heard = any(scene["voice"] or scene["own_sound"] for scene in story["scenes"])
        music = story["music"] if self.shelf.facts(self.slug, story["music"]).get("sound") else ""
        level = f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample={RATE}"
        if music:
            args += ["-stream_loop", "-1", "-i", f"../media/{music}"]
            end = max(0.0, story["seconds"] - 2.5)
            tune = f"[1:a]aresample={RATE},aformat=channel_layouts=stereo,loudnorm=I=-16:TP=-2,aresample={RATE},volume={story['music_volume']:.2f},atrim=0:{story['seconds']:.3f},afade=in:d=1,afade=out:st={end:.3f}:d=2.5"
            if heard:
                # The music steps back while someone speaks.
                mix = f"[0:a]asplit[voice][key];{tune}[tune];[tune][key]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=500[under];[voice][under]amix=inputs=2:duration=first:normalize=0,{level}[a]"
            else:
                mix = f"{tune},apad,atrim=0:{story['seconds']:.3f}[a]"
            args += ["-filter_complex", mix, "-map", "0:v", "-map", "[a]"]
        elif heard:
            args += ["-map", "0:v", "-map", "0:a", "-af", level]
        making = folder / f".making-{name}"
        try:
            self._run([*args, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-metadata", f"title={story['title']}", "-movflags", "+faststart", "-f", "mp4", str(making)], work, "The film", 120 + story["seconds"] * 5)
            os.replace(making, folder / name)
        finally:
            making.unlink(missing_ok=True)


class Studio:
    """Makes films, one at a time for each story."""

    def __init__(self, shelf: Shelf) -> None:
        self.shelf = shelf
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        atexit.register(self.close)

    def start(self, slug: str, draft: bool) -> dict:
        self.shelf.path(slug)
        with self.lock:
            job = self.jobs.get(slug)
            if job and job.state == "working":
                raise StoryError("A film of this story is being made already.")
            if sum(other.state == "working" for other in self.jobs.values()) >= 1:
                raise StoryError("Another film is being made. Wait for it, or stop it first.")
            job = self.jobs[slug] = Job(self.shelf, slug, draft)
            job.thread.start()
        return job.look()

    def look(self, slug: str) -> dict:
        job = self.jobs.get(slug)
        return job.look() if job else {"state": "none"}

    def stop(self, slug: str) -> None:
        if job := self.jobs.get(slug):
            job.stop()

    def close(self) -> None:
        for job in self.jobs.values():
            job.stop()
