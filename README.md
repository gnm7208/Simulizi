# Simulizi

Turn a written story into a narrated, captioned film, on your own computer.

Paste a script. Each part becomes a scene. Give it a picture or a piece of film, read the line into the microphone, and Simulizi makes the film: the length of each scene follows your voice, and the captions change where you pause.

*Simulizi* is Swahili for a story that is told.

## Start it

You need Python 3.8 or newer and [ffmpeg](https://ffmpeg.org). There is nothing else to install.

```bash
sudo apt install ffmpeg
```

```bash
git clone https://github.com/gnm7208/Simulizi.git
```

```bash
cd Simulizi && python3 -m simulizi
```

The page opens at `http://localhost:5230`. Stories are kept in `~/Simulizi`, one folder each. Use `--folder` to keep them somewhere else.

## A second look

Press **Pinboard look** at the top of the page to redraw it as a cork pinboard: each scene is a pinned card, its picture is taped on, and a red string joins the cards. Press **Classic look** to go back. The
classic look is the one you start with, and your choice is kept in the browser. It lives in `simulizi/web/looks.css` and `look.js`, and was
designed with Google Stitch.

## What it does

- **Reads scripts.** Plain paragraphs, or a markdown storyboard table with columns such as Time, Narration, Picture and On-screen text.
- **Records.** One line at a time in large letters. The space bar starts, stops and keeps a take. It warns when a take is too quiet or too loud. Recordings made elsewhere can be added too.
- **Tidies the voice.** Silence at both ends is cut and every line is brought to the same loudness.
- **Times the captions** from the pauses in the recording. No speech recognition is used, so it works for any language, Dholuo and Kikuyu included.
- **Moves the camera** slowly over still pictures, or uses film. A chosen part of a film is slowed down or sped up to fit the voice, between half and double speed.
- **Fits one finished film to a new voice.** When the script has times, the film can be cut to them and each part stretched to its line.
- **Adds music** that steps back while someone speaks.
- **Saves** a tall, square or wide film at full size, ready for TikTok, Shorts or YouTube, and the captions as an `.srt` file.

Only scenes that changed are made again, so a small fix takes seconds.

## Private

Simulizi answers only to the computer it runs on and sends nothing anywhere. Other websites open in the same browser cannot use it. Removing a story moves it to a `removed` folder; nothing is erased.

## For developers

```bash
python3 -m pip install pytest ruff
```

```bash
python3 -m pytest
```

[CLAUDE.md](CLAUDE.md) explains how it is put together, and [ROADMAP.md](ROADMAP.md) lists what may come next.

MIT licence. The [Literata](https://github.com/googlefonts/literata) typeface is under the SIL Open Font License.
