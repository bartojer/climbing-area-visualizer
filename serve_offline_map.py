#!/usr/bin/env python3
"""Serve the Dierkes offline map with PMTiles byte-range support."""

from __future__ import annotations

import argparse
import re
import sys
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import BinaryIO


ROOT = Path(__file__).resolve().parent
START_PATH = "/web/"
REQUIRED_PATHS = (
    ROOT / "web" / "index.html",
    ROOT / "node_modules" / "maplibre-gl" / "dist" / "maplibre-gl.js",
    ROOT / "node_modules" / "pmtiles" / "dist" / "pmtiles.js",
    ROOT / "data" / "basemaps" / "dierkes" / "20260703" / "dierkes-z0-15.pmtiles",
    ROOT
    / "data"
    / "dierkes_render"
    / "f0824c1430e62b6f-c2-dierkes-r3"
    / "manifest.json",
)
RANGE_PATTERN = re.compile(r"^bytes=(\d*)-(\d*)$")


class OfflineMapHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".geojson": "application/geo+json",
        ".mjs": "text/javascript",
        ".pmtiles": "application/octet-stream",
    }

    def do_GET(self) -> None:
        path = Path(self.translate_path(self.path))
        if path.suffix.lower() == ".pmtiles" and path.is_file():
            self._serve_pmtiles(path, send_body=True)
            return
        super().do_GET()

    def do_HEAD(self) -> None:
        path = Path(self.translate_path(self.path))
        if path.suffix.lower() == ".pmtiles" and path.is_file():
            self._serve_pmtiles(path, send_body=False)
            return
        super().do_HEAD()

    def _serve_pmtiles(self, path: Path, *, send_body: bool) -> None:
        size = path.stat().st_size
        range_header = self.headers.get("Range")
        start, end = 0, size - 1
        status = HTTPStatus.OK
        if range_header:
            match = RANGE_PATTERN.fullmatch(range_header.strip())
            if match is None or not match.group(1):
                self._range_not_satisfiable(size)
                return
            start = int(match.group(1))
            requested_end = int(match.group(2)) if match.group(2) else size - 1
            if start >= size or requested_end < start:
                self._range_not_satisfiable(size)
                return
            end = min(requested_end, size - 1)
            status = HTTPStatus.PARTIAL_CONTENT

        length = end - start + 1
        etag = f'"{size:x}-{path.stat().st_mtime_ns:x}"'
        self.send_response(status)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "private, max-age=3600")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if send_body:
            with path.open("rb") as source:
                source.seek(start)
                self._copy_exact(source, self.wfile, length)

    def _range_not_satisfiable(self, size: int) -> None:
        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes */{size}")
        self.send_header("Content-Length", "0")
        self.end_headers()

    @staticmethod
    def _copy_exact(source: BinaryIO, target: BinaryIO, length: int) -> None:
        remaining = length
        while remaining:
            chunk = source.read(min(64 * 1024, remaining))
            if not chunk:
                raise OSError("PMTiles archive ended during range response")
            target.write(chunk)
            remaining -= len(chunk)


def validate_runtime() -> None:
    missing = [path for path in REQUIRED_PATHS if not path.exists()]
    if missing:
        details = "\n".join(f"  - {path.relative_to(ROOT)}" for path in missing)
        raise FileNotFoundError(
            "Offline map files are missing:\n"
            f"{details}\nRun npm.cmd ci --ignore-scripts and rebuild Dierkes data."
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    validate_runtime()
    handler = partial(OfflineMapHandler, directory=str(ROOT))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    url = f"http://{args.host}:{server.server_port}{START_PATH}"
    print(f"Dierkes offline map: {url}")
    print("Press Ctrl+C to stop.")
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping offline map.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
