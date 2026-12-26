"""The page of the program, for this computer only."""
from __future__ import annotations

import json
import mimetypes
import re
import secrets
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from .desk import Desk
from .register import Register

WEB = Path(__file__).parent / "web"
KINDS = {".woff2": "font/woff2", ".js": "text/javascript", ".flac": "audio/flac", ".mp3": "audio/mpeg"}  # Windows guesses some of these wrong
LARGEST = 20 << 30


def language(body: dict) -> str:
    if not re.fullmatch(r"[a-z]{2,3}", str(body["language"])):
        raise ValueError("This language is not known")
    return body["language"]


def make(register: Register, desk: Desk, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def head(self, kind: str, size: int, status: int = 200, **headers: str) -> None:
            self.send_response(status)
            for key, value in {"Content-Type": kind, "Content-Length": str(size), "X-Content-Type-Options": "nosniff",
                               "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'",
                               **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
                self.send_header(key, value)
            self.end_headers()

        def send(self, data: bytes, kind: str, status: int = 200, **headers: str) -> None:
            self.head(kind, len(data), status, **headers)
            self.wfile.write(data)

        def reply(self, value: object, status: int = 200) -> None:
            self.send(json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8", status, Cache_Control="no-store")

        def trusted(self) -> bool:
            """Other websites open in the same browser must not read or change the register."""
            own = {f"{host}:{self.server.server_port}" for host in ("127.0.0.1", "localhost")}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in own and (not origin or origin.removeprefix("http://") in own) and self.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin")

        def answer(self, action) -> None:
            if not self.trusted():
                self.close_connection = True
                return self.reply({"error": "This page is not allowed to ask"}, 403)
            try:
                action()
            except KeyError:
                self.reply({"error": "This recording is no longer here"}, 404)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True  # the page stopped listening
            except (ValueError, OSError) as error:
                self.reply({"error": str(error)}, 400)
            return None

        def do_GET(self) -> None:
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            if not url.path.startswith("/api/"):
                file = (WEB / (url.path.lstrip("/") or "index.html")).resolve()
                if not file.is_file() or WEB.resolve() not in file.parents:
                    return self.reply({"error": "Not found"}, 404)
                return self.send(file.read_bytes(), KINDS.get(file.suffix) or mimetypes.guess_type(file.name)[0] or "application/octet-stream", Cache_Control="no-cache")

            def go() -> None:
                if url.path == "/api/state":
                    self.reply(register.state() | {"work": desk.state()})
                elif url.path == "/api/work":
                    self.reply(desk.state())
                elif url.path == "/api/sound":
                    self.sound(Path(register.recording(query["recording"])["audio"]))
                elif url.path == "/api/export":
                    title, text = register.export(query["recording"])
                    name = quote(re.sub(r'[\\/:*?"<>|]+', " ", title).strip() or "recording")
                    self.send(text.encode(), "text/markdown; charset=utf-8", Content_Disposition=f"attachment; filename*=UTF-8''{name}.md")
                else:
                    self.reply({"error": "Not found"}, 404)
            return self.answer(go)

        def sound(self, path: Path) -> None:
            """Browsers ask for the part they are about to play."""
            size = path.stat().st_size
            asked = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
            first = int(asked[1]) if asked else 0
            last = min(size - 1, int(asked[2])) if asked and asked[2] else size - 1
            if first > last:
                return self.head("text/plain", 0, 416, Content_Range=f"bytes */{size}")
            extra = {"Content_Range": f"bytes {first}-{last}/{size}"} if asked else {}
            self.head(KINDS.get(path.suffix, "application/octet-stream"), last - first + 1, 206 if asked else 200, Accept_Ranges="bytes", Cache_Control="no-store", **extra)
            with path.open("rb") as f:
                f.seek(first)
                left = last - first + 1
                while left and (block := f.read(min(left, 1 << 18))):
                    self.wfile.write(block)
                    left -= len(block)
            return None

        def do_POST(self) -> None:
            def go() -> None:
                size = int(self.headers.get("Content-Length") or 0)
                kind = self.headers.get("Content-Type") or ""
                if self.path == "/api/upload" and kind.startswith("application/octet-stream") and 0 < size <= LARGEST:
                    return self.reply({"upload": self.receive(size)})
                if size > 20_000_000 or not kind.startswith("application/json"):
                    self.close_connection = True
                    raise ValueError("This file could not be added")
                body = json.loads(self.rfile.read(size) or b"{}")
                match self.path:
                    case "/api/add":
                        source = desk.inbox / re.sub(r"\W", "", str(body["upload"]))
                        if not source.is_file():
                            raise ValueError("This file did not arrive. Please add it again")
                        day = datetime.fromtimestamp(float(body["modified"]) / 1000).isoformat(timespec="minutes")
                        desk.add(source, Path(str(body["file"])).name, body.get("transcript"), day, ours=True)
                    case "/api/name":
                        only = (int(body["only"][0]), int(body["only"][1])) if body.get("only") else None
                        return self.reply({"learned": register.name(body["recording"], body["who"], str(body["person"]), bool(body.get("remember", True)), only)})
                    case "/api/refuse":
                        register.refuse(body["recording"], body["who"], body["person"])
                    case "/api/forget":
                        register.forget(body["person"])
                    case "/api/rename":
                        register.rename(body["recording"], str(body["title"]))
                    case "/api/again":
                        desk.again(body["recording"], language(body))
                    case "/api/speaks":
                        register.speaks(language(body) if body["language"] else "")
                    case "/api/remove":
                        register.remove(body["recording"])
                    case "/api/dismiss":
                        desk.dismiss(int(body["number"]))
                    case _:
                        return self.reply({"error": "Not found"}, 404)
                return self.reply({})
            self.answer(go)

        def receive(self, size: int) -> str:
            name = secrets.token_hex(12)
            path = desk.inbox / name
            with path.open("wb") as out:
                while size and (block := self.rfile.read(min(size, 1 << 20))):
                    out.write(block)
                    size -= len(block)
            if size:
                path.unlink()
                raise ValueError("This file did not arrive whole. Please add it again")
            return name

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
