"""Verify bundled Latin faces offline, or run with --download to restore pinned copies.

Usage: python3 src/miyu/vendor/typekit/download.py [--download]
Only this maintenance command downloads npm archives. It never installs packages.
"""

import argparse
import io
import json
import tarfile
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def fetch(url: str, members: set[str]) -> dict[str, bytes]:
    """Read just the selected files. Never extract archive paths to disk."""
    if not url.startswith("https://registry.npmjs.org/@fontsource/"):
        raise ValueError(f"Unexpected source {url}")
    with urlopen(url, timeout=45) as response:
        archive = response.read()
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:

        def read(member: str) -> bytes:
            info = tar.getmember(member)
            if not info.isfile():
                raise ValueError(f"Expected a regular file at {member}")
            return tar.extractfile(info).read()

        package = json.loads(read("package/package.json"))
        if package["license"] != "OFL-1.1":
            raise ValueError(f"Unexpected package license in {url}")
        return {name: read(name) for name in members}


def verify(name: str, data: bytes, digest: str) -> None:
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {name}")
    if name.endswith(".woff2"):
        if data[:4] != b"wOF2" or len(data) != int.from_bytes(data[8:12], "big"):
            raise ValueError(f"Invalid WOFF2 header for {name}")
    elif b"SIL OPEN FONT LICENSE VERSION 1.1" not in data.upper():
        raise ValueError(f"Missing SIL OFL 1.1 text in {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Restore from pinned npm archives")
    args = parser.parse_args()
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    files = {}
    for key, face in manifest.items():
        slug = face["license"].removesuffix("-OFL.txt")
        source = face["source"]
        member = f"package/files/{slug}-latin-{face['weight']}-{face['style']}.woff2"
        if (
            source
            != f"https://registry.npmjs.org/@fontsource/{slug}/-/{slug}-{face['version']}.tgz"
            or face["member"] != member
            or face["file"] != f"{key}.woff2"
            or face["subset"] != "latin"
            or face["spdx"] != "OFL-1.1"
        ):
            raise ValueError(f"Inconsistent metadata for {key}")
        files[face["file"]] = (source, member, face["sha256"])
        files[face["license"]] = (source, "package/LICENSE", face["license_sha256"])

    if args.download:
        members: dict[str, set[str]] = {}
        for url, member, _ in files.values():
            members.setdefault(url, set()).add(member)
        with ThreadPoolExecutor(max_workers=4) as pool:
            archives = dict(zip(members, pool.map(fetch, members, members.values()), strict=True))

    pending = {}
    for name, (url, member, digest) in files.items():
        if Path(name).name != name:
            raise ValueError(f"Invalid filename {name}")
        target = ROOT / name
        data = archives[url][member] if args.download else target.read_bytes()
        verify(name, data, digest)
        if args.download:
            pending[target] = data

    # No local file is replaced until every download has passed verification.
    for target, data in pending.items():
        target.write_bytes(data)
    print(f"Verified {len(manifest)} WOFF2 faces and {len(files) - len(manifest)} licenses.")


if __name__ == "__main__":
    main()
