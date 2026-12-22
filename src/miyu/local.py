"""Loopback workbench for operator-approved local PPTX files. No upload or file path API."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import webbrowser
from contextlib import closing
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, quote

import pypdfium2 as pdfium
from pydantic import ValidationError

from .bridge import Page, create_deck
from .package import Package
from .preview import PreviewError, preview_native
from .render import export_pptx

_WEB = Path(__file__).with_name("web")
_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
_FILE = re.compile(
    r"/api/([a-f0-9]{64})/(original|result)/(deck\.pptx|deck\.pdf|[1-9]\d{0,5}\.png)"
)
_RENDER = threading.Lock()  # PDFium is not thread-safe, even across independent documents.


def _pick_native() -> Path | None:
    """Only the person at the Mac can select a file. No caller-supplied paths or scripts."""
    if sys.platform != "darwin":
        raise ValueError("请在终端用 miyu studio 文件.pptx 打开")
    script = (
        'try\nset f to choose file of type {"pptx"} with prompt "仅打开可信的本机 PPTX 文件，秘语会用 LibreOffice 渲染预览。"\n'
        'return POSIX path of f\non error number -128\nreturn ""\nend try'
    )
    try:
        run = subprocess.run(
            ["/usr/bin/osascript", "-e", script], capture_output=True, timeout=180, check=True
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("未能选择文件，请使用 miyu studio 文件.pptx 打开") from None
    name = run.stdout.decode("utf-8").removesuffix("\n")
    return Path(name) if name else None


class _NotFound(Exception):
    pass


def _safe(path: Path) -> bool:
    # Snapshots are read-only. APFS and workspace sync can add a second link.
    # Recheck PPTX content hashes and only publish writes via atomic rename.
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("缓存条目无效，请使用独立的本机缓存目录")
    return path.is_file()


def _save(path: Path, data: dict):
    with TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / "entry.json"
        pending.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(pending, path)


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if _safe(path) else None


def _png(pdf: Path, number: int, path: Path, width: int):
    with _RENDER, pdfium.PdfDocument(pdf) as doc, closing(doc[number - 1]) as page:
        w, h = page.get_size()
        if w <= 0 or h <= 0:
            raise PreviewError("页面尺寸无效")
        scale = min(width / w, width / h)
        with (
            closing(page.render(scale=scale)) as bitmap,
            TemporaryDirectory(dir=path.parent) as tmp,
        ):
            rendered = Path(tmp) / "slide.png"
            bitmap.to_pil().save(rendered)
            os.replace(rendered, path)


class _Store:
    def __init__(self, files: list[Path], root: Path, preset: str | None = None):
        self.root = Path(root).expanduser().resolve() / "miyu-local-v1"
        if self.root.is_symlink():
            raise ValueError("工作台缓存目录不能是符号链接")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.decks = {}
        self.lock = threading.RLock()
        for source in files:
            deck = self._add(Path(source).expanduser())
            if preset and not deck["result"]:
                try:
                    self.relayout(deck["id"], preset)
                except ValueError as exc:
                    # One unsupported layout must not hide the source or other decks.
                    deck["notice"] = str(exc)
                    print(f"未应用预设，保留原稿。{exc}", file=sys.stderr)
        # Only re-open workbench creations. Previously supplied private decks need explicit
        # approval at every launch, even if their cached snapshots still exist on disk.
        for entry in sorted(self.root.glob("*.created.json")):
            key = entry.name.split(".")[0]
            if not re.fullmatch(r"[0-9a-f]{64}", key) or key in self.decks:
                continue
            meta = _load(entry)
            self._add(self._source(key), meta["name"])

    def _source(self, key: str) -> Path:
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError("缓存标识无效")
        path = self.root / f"{key}.pptx"
        if not _safe(path):
            raise ValueError("未找到对应的文稿快照")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != key:
                raise ValueError("文稿快照校验失败")
        return path

    def _snapshot(self, path: Path):
        pack = Package(path)
        key = pack.digest
        target = self.root / f"{key}.pptx"
        if not _safe(target):
            try:
                pack.save(target)
            except FileExistsError:
                pass  # Another local process cached this snapshot. Verify it below.
        self._source(key)
        return key, len(pack.slides)

    def _add(self, path: Path, created_name: str | None = None):
        key, pages = self._snapshot(path)
        if key in self.decks:
            return self.decks[key]
        result = _load(self.root / f"{key}.last.json")
        if result:
            self._source(result["output_sha256"])
        deck = {
            "id": key,
            "name": created_name or path.name,
            "pages": pages,
            "created": created_name is not None,
            "result": result,
        }
        self.decks[key] = deck
        return deck

    def create(self, title: str, pages: list, instruction: str):
        if not isinstance(title, str) or not isinstance(pages, list) or not 1 <= len(pages) <= 40:
            raise ValueError("请提供文稿标题和 1 至 40 张内页")
        deck = create_deck(title, [Page.model_validate(p) for p in pages], instruction)
        name = re.sub(r'[\\/\x00-\x1f:?"<>|*]', "_", deck.title)[:65] + ".pptx"
        with TemporaryDirectory(dir=self.root) as tmp:
            path = export_pptx(deck, Path(tmp) / "new.pptx")
            info = self._add(path, name)
            _save(self.root / f"{info['id']}.created.json", {"name": name})
            return info

    def _get(self, key: str):
        if not isinstance(key, str) or key not in self.decks:
            raise _NotFound
        return self.decks[key]

    @staticmethod
    def _variant(deck, kind):
        if kind == "original":
            return deck["id"]
        if kind == "result" and deck["result"]:
            return deck["result"]["output_sha256"]
        raise _NotFound

    def relayout(self, key: str, instruction: str, base: str = "original"):
        from .restyle import restyle

        deck = self._get(key)
        source = self._source(self._variant(deck, base))
        with TemporaryDirectory(dir=self.root) as tmp:
            target = Path(tmp) / "new.pptx"
            report = restyle(source, target, instruction)
            digest, pages = self._snapshot(target)
            if pages != deck["pages"] or digest != report["output_sha256"]:
                raise ValueError("重排结果与原稿页数或校验记录不符")
        version = (deck["result"] or {}).get("version", 0) + 1
        result = dict(report, version=version, instruction=instruction)
        _save(self.root / f"{key}.last.json", result)
        deck["result"] = result
        deck.pop("notice", None)
        return deck

    def asset(self, key, kind, file, thumb):
        deck = self._get(key)
        digest = self._variant(deck, kind)
        name = Path(deck["name"]).stem + ("·原稿" if kind == "original" else "·重排")
        if file.endswith(".png"):
            number = int(file[:-4])
            if not 1 <= number <= deck["pages"]:
                raise _NotFound
            width = 320 if thumb else 1600
            image = self.root / f"{digest}-{width}-{number}.png"
            if _safe(image):
                return image, "image/png", None
        if file == "deck.pptx":
            return self._source(digest), _PPTX, name + ".pptx"
        pdf = self.root / f"{digest}.pdf"
        if not _safe(pdf):
            preview_native(self._source(digest), pdf, deck["pages"])
        if file == "deck.pdf":
            return pdf, "application/pdf", name + ".pdf"
        _png(pdf, number, image, width)
        return image, "image/png", None


class _Server(ThreadingHTTPServer):
    def __init__(self, files, root, port=0, preset=None):
        self.store = _Store(files, root, preset)
        self.token = secrets.token_urlsafe(32)
        self.session = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), _Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"
        self.cookie = f"miyu_{self.server_port}"
        self.url = f"{self.origin}/#{self.token}"

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(15)
        return sock, address


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def log_message(self, *args):
        pass  # No document names, tokens or query strings in request logs.

    def _reply(
        self, status, payload, mime="application/json; charset=utf-8", name=None, login=False
    ):
        if isinstance(payload, dict):
            payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        length = payload.stat().st_size if isinstance(payload, Path) else len(payload)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; object-src 'none'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; form-action 'self'",
        )
        if login:
            self.send_header(
                "Set-Cookie",
                f"{self.server.cookie}={self.server.session}; "
                "Path=/api/; HttpOnly; SameSite=Strict",
            )
        if name:
            self.send_header(
                "Content-Disposition", f"attachment; filename*=UTF-8''{quote(name, safe='')}"
            )
        self.end_headers()
        if isinstance(payload, Path):
            with payload.open("rb") as stream:
                shutil.copyfileobj(stream, self.wfile)
        else:
            self.wfile.write(payload)

    def _authorized(self):
        try:
            jar = SimpleCookie(self.headers.get("Cookie", ""))
            return secrets.compare_digest(
                jar[self.server.cookie].value.encode(), self.server.session.encode()
            )
        except (KeyError, CookieError):
            return False

    def _body(self):
        sizes = self.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in self.headers
            or self.headers.get_content_type() != "application/json"
            or len(sizes) != 1
            or not re.fullmatch(r"[0-9]{1,7}", sizes[0])
            or int(sizes[0]) > 1_000_000
        ):
            raise ValueError("仅接受 1 MB 以内的 JSON 请求")
        data = json.loads(self.rfile.read(int(sizes[0])).decode("utf-8"))
        if not isinstance(data, dict):
            raise TypeError("需要 JSON 对象")
        return data

    def _route(self):
        path, _, query = self.path.partition("?")
        post = self.command == "POST"
        origins = self.headers.get_all("Origin", [])
        if (
            self.headers.get_all("Host", []) != [self.server.host]
            or ((post or origins) and origins != [self.server.origin])
            or self.headers.get("Sec-Fetch-Site", "none") not in {"none", "same-origin"}
        ):
            return self._reply(403, {"error": "仅允许本工作台同源请求"})
        if not post and path in _STATIC:
            filename, mime = _STATIC[path]
            return self._reply(200, _WEB / filename, mime)
        if post and path == "/api/login":
            token = self._body().get("token")
            if not isinstance(token, str) or not secrets.compare_digest(
                token.encode(), self.server.token.encode()
            ):
                return self._reply(401, {"error": "启动链接无效，请使用终端显示的完整地址"})
            return self._reply(200, {"ok": True}, login=True)
        if not self._authorized():
            return self._reply(401, {"error": "请使用终端显示的完整启动地址"})
        store = self.server.store
        if not post:
            with store.lock:
                if path == "/api/decks":
                    return self._reply(
                        200,
                        {"decks": list(store.decks.values()), "canPick": sys.platform == "darwin"},
                    )
                match = _FILE.fullmatch(path)
                if not match:
                    raise _NotFound
                thumb = parse_qs(query).get("thumb") == ["1"]
                payload = store.asset(*match.groups(), thumb)
            return self._reply(200, *payload)
        body = self._body()
        if path == "/api/open" and not body:
            file = _pick_native()
            with store.lock:
                return self._reply(200, {"deck": store._add(file) if file else None})
        instruction = body.get("instruction", "")
        if not isinstance(instruction, str) or len(instruction) > 2000:
            raise ValueError("重排要求请控制在 2000 字以内")
        with store.lock:
            if path == "/api/restyle" and set(body) <= {"id", "base", "instruction"}:
                deck = store.relayout(body.get("id"), instruction, body.get("base", "original"))
            elif path == "/api/create" and set(body) <= {"title", "pages", "instruction"}:
                deck = store.create(body.get("title"), body.get("pages"), instruction)
            else:
                raise _NotFound
            return self._reply(200, {"deck": deck})

    def _request(self):
        try:
            self._route()
        except _NotFound:
            self._reply(404, {"error": "找不到此文稿、页面或操作"})
        except (UnicodeError, json.JSONDecodeError, ValidationError, RecursionError, TypeError):
            self._reply(400, {"error": "请检查输入格式、标题长度和页面内容"})
        except (ValueError, PreviewError) as exc:
            self._reply(400, {"error": str(exc)})
        except (ConnectionError, TimeoutError):
            return
        except Exception:  # noqa: BLE001 - do not disclose local paths or raw document contents
            self._reply(500, {"error": "本地处理失败，请检查文件、可写空间和 LibreOffice 配置"})

    do_GET = do_POST = _request


def serve(
    files: list[Path],
    root: Path,
    port: int = 0,
    open_browser: bool = False,
    preset: str | None = None,
):
    """Run on IPv4 loopback until interrupted. Authentication expires on server restart."""
    with _Server(files, root, port, preset) as server:
        print(server.url, flush=True)
        if open_browser:
            webbrowser.open(server.url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
