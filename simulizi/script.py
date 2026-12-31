"""Read a script into scenes, and split narration into captions."""

from __future__ import annotations

import re

LONG = 45  # words in one scene before it is split at a sentence end
CAPTION = 34  # characters in one caption line, so it can be read in one look

_SENTENCE = re.compile(r"(?<=[.!?…])[\"'”’)]*\s+(?=[\"'“‘(]*[A-Z0-9À-Þ])")
_ABBREVIATION = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|St|Prof|Rev|Gen|Capt|No|vs|e\.g|i\.e)\.$")


def plain(text: str) -> str:
    """One line of text without markdown marks."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__|`)", "", text)
    text = re.sub(r"(?<!\w)[*_](\S(?:.*?\S)?)[*_](?!\w)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def sentences(text: str) -> list[str]:
    parts: list[str] = []
    for part in _SENTENCE.split(text.strip()):
        if parts and _ABBREVIATION.search(parts[-1]):
            parts[-1] += " " + part
        elif part:
            parts.append(part)
    return parts


def seconds_of(text: str) -> float | None:
    """'1:07', '0:07.5' or '67' in seconds."""
    match = re.fullmatch(r"(?:(\d+):)?(\d{1,3}(?:\.\d+)?)", text.strip())
    return int(match.group(1) or 0) * 60 + float(match.group(2)) if match else None


def _times(text: str) -> tuple[float, float] | None:
    ends = [seconds_of(part) for part in re.split(r"\s*(?:–|—|-|to)\s*", text.strip())]
    if len(ends) == 2 and ends[0] is not None and ends[1] is not None and ends[1] > ends[0]:
        return ends[0], ends[1]
    return None


_COLUMNS = {
    "words": ("narration", "words", "voice", "voiceover", "voice-over", "line"),
    "time": ("time", "timing"),
    "note": ("picture", "visual", "visuals", "image", "shot"),
    "title": ("on-screen text", "on screen text", "title", "text on screen"),
}


def _cells(line: str) -> list[str]:
    return [plain(cell.replace("\\|", "|")) for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def _table(text: str) -> list[dict]:
    """Scenes from the first markdown table that has a narration column."""
    lines = text.splitlines()
    for index, line in enumerate(lines[:-1]):
        if "|" not in line or not re.fullmatch(r"[\s|:-]*-[\s|:-]*", lines[index + 1]):
            continue
        heads = [cell.lower() for cell in _cells(line)]
        where = {key: next((heads.index(name) for name in names if name in heads), None) for key, names in _COLUMNS.items()}
        if where["words"] is None:
            continue
        scenes = []
        for row in lines[index + 2 :]:
            if "|" not in row:
                break
            cells = _cells(row)
            found = {key: cells[at] if at is not None and at < len(cells) else "" for key, at in where.items()}
            scene: dict = {key: found[key] for key in ("words", "title", "note")}
            # Quote marks around the whole line say that it is spoken. They are not part of the caption.
            if whole := re.fullmatch(r'["“]([^"“”]*)["”]', scene["words"]):
                scene["words"] = whole[1].strip()
            if any(scene.values()):
                if times := _times(found["time"]):
                    scene["from"], scene["to"] = times
                scenes.append(scene)
        return scenes
    return []


def _paragraphs(text: str) -> list[str]:
    """The spoken paragraphs. In a markdown script that is the quoted part, or everything but headings and lists."""
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.DOTALL)
    lines = text.splitlines()
    quoted = [line for line in lines if line.lstrip().startswith(">")]
    if quoted:
        lines = [re.sub(r"^\s*>\s?", "", line) for line in quoted]
    elif re.search(r"^#{1,6} ", text, flags=re.MULTILINE):
        lines = ["" if re.match(r"\s*(#{1,6} |[-*+] |\d+\. |\||---+\s*$)", line) else line for line in lines]
    found = [plain(part) for part in re.split(r"\n\s*\n", "\n".join(lines))]
    return [part for part in found if part]


def _split_long(text: str) -> list[str]:
    if len(text.split()) <= LONG:
        return [text]
    parts = [""]
    for sentence in sentences(text):
        joined = f"{parts[-1]} {sentence}".strip()
        if parts[-1] and len(joined.split()) > LONG * 0.7:
            parts.append(sentence)
        else:
            parts[-1] = joined
    return parts


def read_script(text: str) -> tuple[str, list[dict]]:
    """The title, if the script has one, and its scenes."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\ufeff", "")
    heading = re.search(r"^# (.+)$", text, flags=re.MULTILINE)
    title = re.sub(r":?\s*(pilot )?script( and storyboard)?$", "", plain(heading.group(1)), flags=re.IGNORECASE) if heading else ""
    scenes = _table(text)
    if not scenes:
        scenes = [{"words": part, "title": "", "note": ""} for whole in _paragraphs(text) for part in _split_long(whole)]
    return title, scenes


_WEAK = frozenset(
    "a an the of to in on at by for from with and or but as his her their its my your our no this that was is he she they it who".split()  # noqa: SIM905
)


def _break(text: str, room: int) -> list[str]:
    """Split a phrase that is too long into even lines, and keep small words such as "the" with what follows them."""
    if len(text) <= room:
        return [text]
    words = text.split()
    goal = len(text) / -(-len(text) // room)
    # best[n] is the lowest cost of setting the first n words, and where its last line begins.
    best: list[tuple[float, int]] = [(0.0, 0)]
    for end in range(1, len(words) + 1):
        options = []
        for start in range(end):
            line = " ".join(words[start:end])
            if len(line) > room and end - start > 1:
                continue
            weak = end < len(words) and words[end - 1].lower() in _WEAK
            options.append((best[start][0] + (len(line) - goal) ** 2 + (90 if weak else 0) + 20, start))
        best.append(min(options))
    lines, end = [], len(words)
    while end:
        start = best[end][1]
        lines.append(" ".join(words[start:end]))
        end = start
    return lines[::-1]


def captions(text: str, room: int = CAPTION) -> list[str]:
    """Short captions that follow the sentences and commas."""
    out: list[str] = []
    for sentence in sentences(plain(text)):
        line = ""
        for phrase in re.split(r"(?<=[,;:–—])\s+", sentence):
            joined = f"{line} {phrase}".strip()
            if len(joined) <= room:
                line = joined
                continue
            if line:
                out.append(line)
            *whole, line = _break(phrase, room)
            out.extend(whole)
        if line:
            out.append(line)
    return out


def weight(caption: str) -> float:
    """How long a caption takes to say, next to the others: its letters, and a pause at the end of a phrase."""
    pause = 7 if caption[-1:] in ".!?…" else 3 if caption[-1:] in ",;:–—" else 0
    return len(caption) + pause


def reading_time(text: str) -> float:
    """A calm reading, in seconds. Used until there is a recording."""
    words = plain(text)
    return sum(weight(line) for line in captions(words)) / 14.0 if words else 0.0


def time_captions(text: str, start: float, end: float, pauses: list[tuple[float, float]] | None = None) -> list[tuple[float, float, str]]:
    """Share a stretch of speech between its captions. A change that falls near a real pause moves to it."""
    lines = captions(text)
    if not lines or end <= start:
        return []
    total = sum(weight(line) for line in lines)
    marks, at = [start], start
    for line in lines[:-1]:
        at += (end - start) * weight(line) / total
        marks.append(at)
    marks.append(end)
    free = [(a + b) / 2 for a, b in pauses or [] if start < (a + b) / 2 < end]
    for index in range(1, len(marks) - 1):
        near = min(free, key=lambda spot: abs(spot - marks[index]), default=None)
        if near is None or abs(near - marks[index]) > 0.6:
            continue
        if marks[index - 1] + 0.3 < near < marks[index + 1] - 0.3:
            marks[index] = near
            free.remove(near)
    return [(round(a, 3), round(b, 3), line) for a, b, line in zip(marks, marks[1:], lines)]


def _stamp(seconds: float) -> str:
    whole = max(0, round(seconds * 1000))
    return f"{whole // 3600000:02}:{whole // 60000 % 60:02}:{whole // 1000 % 60:02},{whole % 1000:03}"


def srt(lines: list[tuple[float, float, str]]) -> str:
    return "\n".join(f"{index}\n{_stamp(a)} --> {_stamp(b)}\n{text}\n" for index, (a, b, text) in enumerate(lines, 1))
