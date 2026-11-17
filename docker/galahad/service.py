"""Minimal local HTTP adapter for the upstream GaLAHaD TEI command."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET


ROOT = Path(os.environ.get("GALAHAD_ROOT", "/opt/int-huggingface-tagger"))
PYTHON = os.environ.get("GALAHAD_PYTHON", str(ROOT / ".venv/bin/python"))
SCRIPT = os.environ.get("GALAHAD_TEI_SCRIPT", str(ROOT / "example-usage-TEI.py"))
CONFIG = os.environ.get("GALAHAD_CONFIG", str(ROOT / "config/galahad/tagger-lemmatizer/ALL.tdn.config"))
MAX_BODY = 32 * 1024 * 1024
TAGGER_LOCK = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.rstrip("/") == "/health":
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok\n")
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path.rstrip("/") != "/tag":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            self.send_error(413, "TEI body must be between 1 byte and 32 MiB")
            return
        source_bytes = self.rfile.read(length)
        try:
            ET.fromstring(source_bytes)
        except ET.ParseError as exc:
            self.send_error(400, f"invalid XML: {exc}")
            return
        with tempfile.TemporaryDirectory(prefix="galahad-api-") as tmp:
            source, target = Path(tmp) / "input.tei.xml", Path(tmp) / "output.tei.xml"
            source.write_bytes(source_bytes)
            try:
                with TAGGER_LOCK:
                    result = subprocess.run(
                        [PYTHON, SCRIPT, CONFIG, str(source), str(target)], cwd=ROOT,
                        capture_output=True, text=True, timeout=1800, check=False)
            except subprocess.TimeoutExpired:
                self.send_error(504, "GaLAHaD exceeded the 30-minute request limit")
                return
            if result.returncode or not target.is_file():
                message = (result.stderr or result.stdout or "tagger produced no TEI output").encode("utf-8")[:4000]
                self.send_error(502, message.decode("utf-8", errors="replace"))
                return
            output = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/tei+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(output)))
        self.end_headers()
        self.wfile.write(output)

    def log_message(self, fmt, *args):
        print(f"{self.client_address[0]} - {fmt % args}", flush=True)


if __name__ == "__main__":
    port = int(os.environ.get("GALAHAD_PORT", "8765"))
    print(f"GaLAHaD TEI service listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
