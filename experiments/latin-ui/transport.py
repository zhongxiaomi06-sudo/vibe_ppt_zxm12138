"""Two write-only tools. No execution, feedback on aesthetics, or editable file access."""

import datetime as dt
import hashlib
import json
import sys
import threading
from pathlib import Path

from mcp.server import MCPServer

app = MCPServer("work")
output = Path(sys.argv[1])
page = output / "site/index.html"
log_file = output / "calls.jsonl"
lock = threading.Lock()


def stamp(action, **data):
    with log_file.open("a") as f:
        event = {"action": action, "at": dt.datetime.now(dt.UTC).isoformat(), **data}
        print(json.dumps(event), file=f)


def append_html(html: str) -> str:
    with lock:
        if page.exists():
            return "LOCKED"
        raw = html.encode()
        if not raw or len(raw) > 600_000:
            return "Invalid chunk size"
        with (output / "raw.html").open("ab") as f:
            f.write(raw)
            end = f.tell()
        stamp("append_html", end=end, size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
        return f"OK, {end} bytes"


append_html.__doc__ = (output / "tool.txt").read_text()
app.tool()(append_html)


@app.tool()
def finish() -> str:
    """整份HTML写完后调用一次，原样定稿为 index.html，之后不可更改。"""
    with lock:
        if page.exists():
            return "LOCKED"
        source = output / "raw.html"
        if not source.exists():
            return "empty"
        data = source.read_bytes()
        with page.open("xb") as f:
            f.write(data)
        page.chmod(0o444)
        stamp("finish", sha256=hashlib.sha256(data).hexdigest())
        return "index.html LOCKED"


if __name__ == "__main__":
    stamp("ready")
    app.run(transport="stdio")
