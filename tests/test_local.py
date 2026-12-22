"""Real loopback, synthetic local packages. No browser, external sources or model needed."""

import json
import threading
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation

from miyu import compose, export_pptx, local
from miyu.preview import PreviewError, _office, preview, preview_native


@contextmanager
def _run(root, files=(), preset=None):
    with local._Server(files, root, preset=preset) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=5)


def _call(server, path, body=None, cookie="", headers=None, expected=200):
    extra = {"Cookie": cookie}
    if body is not None:
        extra.update({"Origin": server.origin, "Content-Type": "application/json"})
    data = json.dumps(body).encode() if body is not None else None
    with closing(HTTPConnection(server.host, timeout=60)) as conn:
        conn.request("GET" if data is None else "POST", path, data, {**extra, **(headers or {})})
        response = conn.getresponse()
        content = response.read()
        assert response.status == expected, content[:200]
        assert response.getheader("Cache-Control") == "no-store"
        if response.headers.get_content_type() == "application/json":
            content = json.loads(content)
        return content, response.headers


def _login(server):
    body, headers = _call(server, "/api/login", {"token": server.url.split("#")[1]})
    assert body["ok"] and headers["Set-Cookie"]
    assert "SameSite=Strict" in headers["Set-Cookie"] and "HttpOnly" in headers["Set-Cookie"]
    return headers["Set-Cookie"].split(";")[0]


@pytest.fixture
def draft(tmp_path):
    return export_pptx(
        compose("# 本地测试\n\n## 数据\n只展示核对过的记录。"), tmp_path / "输入.pptx"
    )


def test_loopback_session_and_origin(monkeypatch, tmp_path):
    files = tmp_path / "static"
    files.mkdir()
    (files / "index.html").write_text("<h1>Studio</h1>")
    monkeypatch.setattr(local, "_WEB", files)
    with _run(tmp_path) as server:
        assert server.server_address[0] == "127.0.0.1"
        content, headers = _call(server, "/")
        assert server.token.encode() not in content
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        _call(server, "/api/decks", expected=401)
        _call(server, "/api/login", {"token": "wrong"}, expected=401)
        _call(server, "/api/login", {"token": server.token}, headers={"Origin": ""}, expected=403)
        token = _login(server)
        for bad in [
            {"Host": "other.example"},
            {"Origin": "http://other.example"},
            {"Sec-Fetch-Site": "cross-site"},
        ]:
            _call(server, "/api/decks", cookie=token, headers=bad, expected=403)
        _call(server, "/api/create", {}, token, {"Content-Type": "text/plain"}, 400)
        _call(server, "/api/create", [], token, expected=400)
        _call(server, "/api/create", {"title": "x", "pages": []}, token, expected=400)
        _call(server, "/api/create", {"path": "/tmp/in.pptx"}, token, expected=404)
        _call(server, "/api/restyle", {"id": "../../etc/passwd"}, token, expected=404)
        _call(server, "/api/decks", cookie=token)
    with _run(tmp_path) as restarted:
        _call(restarted, "/api/decks", cookie=token, expected=401)
        _call(restarted, "/api/login", {"token": server.token}, expected=401)


def test_explicit_only_snapshot_and_paths(draft, tmp_path):
    original = draft.read_bytes()
    with _run(tmp_path, [draft, draft]) as server:
        token = _login(server)
        docs, _ = _call(server, "/api/decks", cookie=token)
        (deck,) = docs["decks"]
        assert str(tmp_path) not in json.dumps(deck)
        assert deck["name"] == draft.name and deck["pages"] == 2
        assert not deck["created"] and deck["result"] is None
        url = f"/api/{deck['id']}"
        for suffix in [
            "result/deck.pptx",
            "original/3.png",
            "original/0.png",
            "../input.pptx",
            "original/..%2finput.pptx",
        ]:
            _call(server, f"{url}/{suffix}", cookie=token, expected=404)
        draft.write_bytes(b"modified after launch")
        data, headers = _call(server, url + "/original/deck.pptx", cookie=token)
        assert data == original and headers["Content-Disposition"].startswith("attachment;")
        snapshot = server.store.root / f"{deck['id']}.pptx"
        snapshot.write_bytes(b"unexpected")
        _call(server, url + "/original/deck.pptx", cookie=token, expected=400)
    with _run(tmp_path) as next_session:
        assert not next_session.store.decks


def test_open_must_use_native_selection(tmp_path, draft, monkeypatch):
    with _run(tmp_path) as server:
        login = _login(server)
        monkeypatch.setattr(local, "_pick_native", lambda: None)
        response, _ = _call(server, "/api/open", {}, login)
        assert response == {"deck": None}
        _call(server, "/api/open", {"filename": str(draft)}, login, expected=404)
        monkeypatch.setattr(local, "_pick_native", lambda: draft)
        response, _ = _call(server, "/api/open", {}, login)
        assert response["deck"]["name"] == draft.name and str(tmp_path) not in str(response)


def test_refuse_symlinks(tmp_path, draft):
    alias = tmp_path / "not-the-source.pptx"
    alias.symlink_to(draft)
    with pytest.raises(ValueError):
        local._Store([alias], tmp_path)
    store = local._Store([draft], tmp_path)
    key = next(iter(store.decks))
    (store.root / f"{key}.pdf").symlink_to(draft)
    with pytest.raises(ValueError):
        store.asset(key, "original", "deck.pdf", False)


def test_serve_prints_url_and_opens_only_on_request(tmp_path, monkeypatch, capsys):
    launched = []
    monkeypatch.setattr(local._Server, "serve_forever", lambda *_: None)
    monkeypatch.setattr(local.webbrowser, "open", launched.append)
    local.serve([], tmp_path)
    assert capsys.readouterr().out.startswith("http://127.0.0.1:")
    assert launched == []
    local.serve([], tmp_path, open_browser=True)
    assert capsys.readouterr().out.strip() == launched[0]
    assert "/#" in launched[0]


def test_create_relayout_and_restore(tmp_path, draft):
    initial = draft.read_bytes()
    with _run(tmp_path, [draft], preset="auto") as server:
        login = _login(server)
        docs, _ = _call(server, "/api/decks", cookie=login)
        (source,) = docs["decks"]
        assert source["result"]["version"] == 1
        created, _ = _call(
            server,
            "/api/create",
            {
                "title": "课程报告",
                "pages": [{"title": "讨论", "body": "看图讲解。"}],
                "instruction": "",
            },
            login,
        )
        new = created["deck"]
        assert new["pages"] == 2 and new["created"]
        body = {"id": new["id"], "instruction": "auto"}
        changed, _ = _call(server, "/api/restyle", body, login)
        result = changed["deck"]["result"]
        assert result["version"] == 1 and result["source_sha256"] == new["id"]
        data, _ = _call(server, f"/api/{new['id']}/result/deck.pptx", cookie=login)
        assert len(Presentation(BytesIO(data)).slides) == 2
        second, _ = _call(
            server, "/api/restyle", {**body, "instruction": "改为财经绿", "base": "result"}, login
        )
        assert second["deck"]["result"]["changed"] == [1, 2]
        assert second["deck"]["result"]["source_sha256"] == result["output_sha256"]
        assert second["deck"]["result"]["version"] == 2
        _call(server, "/api/restyle", {**body, "instruction": "删除第2页"}, login, expected=400)
    with _run(tmp_path, [draft], preset="auto") as reopened:
        docs, _ = _call(reopened, "/api/decks", cookie=_login(reopened))
        assert docs["decks"] == [source, second["deck"]]
    with _run(tmp_path) as session:
        assert set(session.store.decks) == {new["id"]}
    assert draft.read_bytes() == initial


def test_real_render_and_local_cache(tmp_path, draft, monkeypatch):
    try:
        _office()
    except PreviewError:
        pytest.skip("requires local LibreOffice")
    with _run(tmp_path, [draft]) as server:
        token = _login(server)
        key = next(iter(server.store.decks))
        url = f"/api/{key}/original/"
        pdf, _ = _call(server, url + "deck.pdf", cookie=token)
        assert pdf.startswith(b"%PDF")
        _call(server, "/api/restyle", {"id": key, "instruction": "改为财经绿"}, token)
        other = f"/api/{key}/result/"
        changed, _ = _call(server, other + "1.png", cookie=token)
        result_pdf, _ = _call(server, other + "deck.pdf", cookie=token)
        assert result_pdf.startswith(b"%PDF")
        monkeypatch.setattr(local, "preview_native", lambda *_: pytest.fail("duplicate rendering"))
        for suffix, size in [("?thumb=1", 320), ("", 1600)]:
            png, _ = _call(server, url + "1.png" + suffix, cookie=token)
            with Image.open(BytesIO(png)) as image:
                assert image.width == size and image.format == "PNG"
        assert png != changed
        monkeypatch.setattr(local, "_png", lambda *_: pytest.fail("duplicate rasterization"))
        _call(server, url + "1.png?v=9", cookie=token)
    target = Path(tmp_path) / "expected.pdf"
    preview(draft, target)
    before = target.read_bytes()
    with pytest.raises(PreviewError):
        preview_native(draft, target, 42)
    assert target.read_bytes() == before


def test_unsupported_preset_retains_original(tmp_path, draft, capsys):
    store = local._Store([draft], tmp_path, preset="删除第2页")
    (item,) = store.decks.values()
    assert item["result"] is None and item["notice"]
    assert "保留原稿" in capsys.readouterr().err
    assert (
        store.asset(item["id"], "original", "deck.pptx", False)[0].read_bytes()
        == draft.read_bytes()
    )
