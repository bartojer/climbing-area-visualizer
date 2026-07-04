from __future__ import annotations

import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from serve_offline_map import OfflineMapHandler


class QuietHandler(OfflineMapHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


class OfflineServerTests(unittest.TestCase):
    def test_pmtiles_range_and_full_responses(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            payload = bytes(range(128))
            (root / "sample.pmtiles").write_bytes(payload)
            server = ThreadingHTTPServer(
                ("127.0.0.1", 0), partial(QuietHandler, directory=str(root))
            )
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}/sample.pmtiles"
            try:
                request = urllib.request.Request(url, headers={"Range": "bytes=10-19"})
                with urllib.request.urlopen(request) as response:
                    self.assertEqual(response.status, 206)
                    self.assertEqual(response.headers["Accept-Ranges"], "bytes")
                    self.assertEqual(response.headers["Content-Range"], "bytes 10-19/128")
                    self.assertEqual(response.read(), payload[10:20])

                with urllib.request.urlopen(url) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.read(), payload)

                invalid = urllib.request.Request(
                    url, headers={"Range": "bytes=200-210"}
                )
                with self.assertRaises(urllib.error.HTTPError) as raised:
                    urllib.request.urlopen(invalid)
                self.assertEqual(raised.exception.code, 416)
                self.assertEqual(
                    raised.exception.headers["Content-Range"], "bytes */128"
                )
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
