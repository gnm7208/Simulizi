from __future__ import annotations

import http.client
import json
import threading
from pathlib import Path

import pytest

from simulizi.server import Server


@pytest.fixture
def server(tmp_path: Path):
    made = Server(tmp_path / "stories")
    threading.Thread(target=made.serve_forever, daemon=True).start()
    yield made
    made.shutdown()
    made.server_close()


@pytest.fixture
def ask(server: Server):
    def send(method: str, path: str, body: object = None, headers: dict | None = None, raw: bytes | None = None):
        line = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        line.request(method, path, data, {"X-Simulizi": "1", **(headers or {})})
        answer = line.getresponse()
        found = answer.read()
        line.close()
        return answer, json.loads(found) if "json" in answer.headers["Content-Type"] else found

    return send


@pytest.fixture
def slug(ask) -> str:
    answer, found = ask("POST", "/api/stories", {"title": "", "script": "# The Lake\n\nIt was quiet.\n\nA light moved."})
    assert answer.status == 201
    return found["slug"]


def test_the_page_and_its_parts(ask):
    for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css"), ("/look.js", "text/javascript"), ("/looks.css", "text/css"), ("/icon.svg", "image/svg+xml"), ("/literata.woff2", "font/woff2")):
        answer, _ = ask("GET", path)
        assert answer.status == 200
        assert answer.headers["Content-Type"].startswith(kind)
        assert "default-src 'self'" in answer.headers["Content-Security-Policy"]


@pytest.mark.parametrize("path", ["/../server.py", "/%2e%2e/server.py", "/..%2fserver.py", "/server.py", "/api", "/api/stories/..", "/api/stories/%2e%2e%2f%2e%2e"])
def test_nothing_else_is_served(ask, path: str):
    assert ask("GET", path)[0].status in (404, 409)


def test_change_and_read_back(ask, slug: str):
    story = ask("GET", f"/api/stories/{slug}")[1]
    story["title"] = "Ziwa"
    assert ask("PUT", f"/api/stories/{slug}", story)[0].status == 200
    assert ask("GET", f"/api/stories/{slug}")[1]["title"] == "Ziwa"
    answer, found = ask("PUT", f"/api/stories/{slug}", story)
    assert answer.status == 409
    assert found["error"]


def test_other_websites_are_refused(ask, server: Server, slug: str):
    path = f"/api/stories/{slug}"
    assert ask("DELETE", path, headers={"X-Simulizi": ""})[0].status == 403
    assert ask("DELETE", path, headers={"Origin": "https://example.com"})[0].status == 403
    assert ask("GET", path, headers={"Host": f"example.com:{server.server_port}"})[0].status == 403
    assert ask("GET", path)[0].status == 200


def test_upload_and_play_a_part(ask, slug: str, files: dict[str, Path]):
    answer, added = ask("POST", f"/api/stories/{slug}/files?use=picture&name=My%20clip.mp4", raw=files["clip.mp4"].read_bytes())
    assert answer.status == 201
    path = f"/api/stories/{slug}/files/{added['name']}"
    whole = files["clip.mp4"].read_bytes()
    answer, part = ask("GET", path, headers={"Range": "bytes=10-19"})
    assert (answer.status, part) == (206, whole[10:20])
    assert answer.headers["Content-Range"] == f"bytes 10-19/{len(whole)}"
    assert ask("GET", path, headers={"Range": "bytes=-5"})[1] == whole[-5:]
    assert ask("GET", path, headers={"Range": f"bytes={len(whole)}-"})[0].status == 416
    assert ask("GET", path)[1] == whole


def test_a_bad_upload_leaves_nothing(ask, server: Server, slug: str, files: dict[str, Path]):
    answer, found = ask("POST", f"/api/stories/{slug}/files?use=picture&name=x.png", raw=files["notes.png"].read_bytes())
    assert answer.status == 409
    assert found["error"]
    assert not list((server.shelf.path(slug) / "media").iterdir())


@pytest.mark.parametrize("raw", [b"not json", b"[1]", b"\xff"])
def test_a_bad_request_is_explained(ask, raw: bytes):
    answer, found = ask("POST", "/api/stories", raw=raw)
    assert answer.status == 400
    assert found["error"]


def test_captions_can_be_saved(ask, slug: str):
    answer, text = ask("GET", f"/api/stories/{slug}/captions.srt")
    assert answer.status == 200
    assert b"It was quiet." in text


def test_a_film_not_made_yet(ask, slug: str):
    assert ask("GET", f"/api/stories/{slug}/film.mp4")[0].status == 404
    assert ask("GET", f"/api/stories/{slug}/job")[1] == {"state": "none"}
