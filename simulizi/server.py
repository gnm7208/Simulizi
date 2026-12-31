"""The page and its requests. Only this computer can reach it."""

from __future__ import annotations

import json
import mimetypes
import re
import tempfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .film import Studio
from .media import MediaError
from .story import SHAPES, Shelf, StoryError, slugify

WEB = Path(__file__).parent / "web"
MOST_JSON = 4_000_000
MOST_FILE = 4_000_000_000
TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml", ".wav": "audio/wav", ".mkv": "video/x-matroska", ".m4a": "audio/mp4", ".webp": "image/webp", ".woff2": "font/woff2"}
POLICY = "default-src 'self'; img-src 'self' blob:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


class Refused(Exception):
    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


class Handler(BaseHTTPRequestHandler):
    server_version = "Simulizi"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 60
    server: Server

    def log_message(self, format: str, *args: object) -> None:
        pass

    # Answers

    def _head(self, status: int, kind: str, length: int, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", POLICY)
        for name, value in {"Cache-Control": "no-store", **(extra or {})}.items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()

    def _json(self, value: object, status: int = 200) -> None:
        body = json.dumps(value, ensure_ascii=False).encode()
        self._head(status, "application/json; charset=utf-8", len(body))
        if self.command != "HEAD":
            self.wfile.write(body)

    def _file(self, path: Path, download: str = "", keep: bool = False) -> None:
        """Send a file, or the part of it a player asks for."""
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        extra = {"Accept-Ranges": "bytes"}
        if keep:
            extra["Cache-Control"] = "private, max-age=86400, immutable"
        if download:
            extra["Content-Disposition"] = f'attachment; filename="{download}"'
        wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        if wanted and any(wanted.groups()) and size:
            first, last = wanted.groups()
            start = int(first) if first else max(0, size - int(last))
            end = min(size - 1, int(last)) if first and last else size - 1
            if start > end:
                self._head(416, "text/plain", 0, {"Content-Range": f"bytes */{size}"})
                return
            status = 206
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
        kind = TYPES.get(path.suffix) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self._head(status, f"{kind}; charset=utf-8" if kind.startswith("text/") else kind, end - start + 1, extra)
        if self.command == "HEAD":
            return
        with path.open("rb") as file:
            file.seek(start)
            left = end - start + 1
            while left > 0 and (part := file.read(min(262_144, left))):
                self.wfile.write(part)
                left -= len(part)

    # Questions

    def _length(self, most: int) -> int:
        length = self.headers.get("Content-Length", "")
        if not length.isdigit():
            raise Refused(HTTPStatus.LENGTH_REQUIRED, "The size of the upload is missing.")
        if int(length) > most:
            raise Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "This file is too big.")
        return int(length)

    def _read_json(self) -> dict:
        body = self.rfile.read(self._length(MOST_JSON))
        self.unread = False
        try:
            value = json.loads(body or b"{}")
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise Refused(HTTPStatus.BAD_REQUEST, "This request could not be read.")
        return value

    def _receive(self, folder: Path) -> Path:
        left = self._length(MOST_FILE)
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".upload-", delete=False) as file:
            try:
                while left > 0:
                    part = self.rfile.read(min(262_144, left))
                    if not part:
                        raise Refused(HTTPStatus.BAD_REQUEST, "The upload stopped half way. Try again.")
                    file.write(part)
                    left -= len(part)
            except BaseException:
                Path(file.name).unlink(missing_ok=True)
                raise
        self.unread = False
        return Path(file.name)

    def _check(self) -> None:
        """Other websites open in the browser must not be able to use this one."""
        host = self.headers.get("Host", "")
        if host not in self.server.hosts:
            raise Refused(HTTPStatus.FORBIDDEN, "Open Simulizi at the address it printed.")
        if self.command in ("GET", "HEAD"):
            return
        origin = self.headers.get("Origin")
        if (origin and origin != f"http://{host}") or self.headers.get("X-Simulizi") != "1":
            raise Refused(HTTPStatus.FORBIDDEN, "This request did not come from Simulizi.")

    def _answer(self) -> None:
        self.unread = self.headers.get("Content-Length", "0") != "0" or "Transfer-Encoding" in self.headers
        try:
            try:
                self._check()
                self._route()
            except Refused as error:
                self._refuse(error.status, str(error))
            except (StoryError, MediaError) as error:
                self._refuse(HTTPStatus.CONFLICT, str(error))
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    def _refuse(self, status: int, message: str) -> None:
        # What was not read would be taken for the next request, so the line is closed.
        self.close_connection = self.close_connection or self.unread
        self._json({"error": message}, status)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = _answer

    def _route(self) -> None:
        url = urlsplit(self.path)
        parts = [unquote(part) for part in url.path.strip("/").split("/") if part]
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        verb = "GET" if self.command == "HEAD" else self.command
        shelf, studio = self.server.shelf, self.server.studio
        if parts[:1] != ["api"]:
            page = parts[0] if len(parts) == 1 else "index.html" if not parts else ""
            if verb != "GET" or not re.fullmatch(r"[a-z]+\.(html|js|css|svg|woff2)", page) or not (WEB / page).is_file():
                raise Refused(HTTPStatus.NOT_FOUND, "This page does not exist.")
            self._file(WEB / page)
            return
        if parts == ["api", "stories"]:
            if verb == "GET":
                return self._json({"stories": shelf.list(), "folder": str(shelf.folder), "shapes": list(SHAPES)})
            if verb == "POST":
                body = self._read_json()
                return self._json({"slug": shelf.create(str(body.get("title") or "")[:80], str(body.get("script") or ""))}, 201)
        if len(parts) >= 3 and parts[1] == "stories":
            slug, rest = parts[2], parts[3:]
            if not rest:
                if verb == "GET":
                    return self._json(shelf.view(slug))
                if verb == "PUT":
                    return self._json(shelf.save(slug, self._read_json()))
                if verb == "DELETE":
                    shelf.remove(slug)
                    return self._json({})
            elif rest == ["files"] and verb == "POST":
                received = self._receive(shelf.path(slug) / "media")
                try:
                    return self._json(shelf.add_file(slug, query.get("name", "")[:200], received, query.get("use", "")), 201)
                finally:
                    received.unlink(missing_ok=True)
            elif len(rest) == 2 and rest[0] == "files" and verb == "GET":
                return self._file(shelf.file(slug, rest[1]), keep=True)
            elif rest == ["job"]:
                if verb == "GET":
                    return self._json(studio.look(slug))
                if verb == "POST":
                    return self._json(studio.start(slug, self._read_json().get("draft") is True), 202)
                if verb == "DELETE":
                    studio.stop(slug)
                    return self._json({})
            elif len(rest) == 1 and rest[0] in ("film.mp4", "draft.mp4") and verb == "GET":
                path = shelf.path(slug) / rest[0]
                if not path.is_file():
                    raise Refused(HTTPStatus.NOT_FOUND, "This film has not been made yet.")
                return self._file(path, f"{slug}.mp4" if "save" in query else "")
            elif rest == ["captions.srt"] and verb == "GET":
                body = shelf.subtitles(slug).encode()
                self._head(200, "application/x-subrip; charset=utf-8", len(body), {"Content-Disposition": f'attachment; filename="{slugify(slug)}.srt"'})
                if self.command != "HEAD":
                    self.wfile.write(body)
                return None
        raise Refused(HTTPStatus.NOT_FOUND, "This does not exist.")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, folder: Path, port: int = 0) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.shelf = Shelf(folder)
        self.studio = Studio(self.shelf)
        self.hosts = {f"{name}:{self.server_port}" for name in ("127.0.0.1", "localhost")}

    def server_close(self) -> None:
        self.studio.close()
        super().server_close()
