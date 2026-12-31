# Working on Simulizi

A local web tool: Python standard library only, ffmpeg, and a page in plain JavaScript with no build step. Keep it that way. It must run on Python 3.8, so every module starts with `from __future__ import annotations`.

| File | Job |
|---|---|
| `simulizi/script.py` | Script text to scenes; words to captions; caption times |
| `simulizi/media.py` | Everything that asks ffmpeg about a file, and voice tidying |
| `simulizi/story.py` | Stories on disk. All input is cleaned in `clean_story` |
| `simulizi/film.py` | Making films |
| `simulizi/server.py` | The local server |
| `simulizi/web/` | The page: `app.js`, `booth.js` (recording), `tools.js` |

## Things that are easy to break

- **Every stream must end by itself.** A looped picture beside a recording made ffmpeg run for ever; `trim=end_frame` in `_piece` stops that.
- **Scene lengths come from rounded frame positions**, not rounded lengths, so sound and picture do not drift apart.
- **Raise `RECIPE` in `film.py`** when the way a scene is made changes. Pieces are reused by a hash of what went into them.
- **Camera moves use the `perspective` filter**, not `zoompan`, which moves by whole pixels and shakes.
- **Words go through `_safe`** before they reach the caption file, where braces and backslashes are commands.
- **The server checks `Host`, `Origin` and the `X-Simulizi` header.** Without these any website could read or change stories. It binds to 127.0.0.1 only.
- **Saves carry a version number.** An old copy is refused. The page sends saves one at a time.

## Check

```bash
ruff check . && python3 -m pytest
```

The film tests make real, tiny films and need ffmpeg.
