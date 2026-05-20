"""Tiny upload receiver — saves multipart file uploads to ./inbound/"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import os, sys, email, cgi
from email.parser import BytesParser
from email import policy

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inbound")
os.makedirs(OUT_DIR, exist_ok=True)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            html = b"""<!doctype html><html><head><title>Upload sink</title></head><body>
            <h1>Upload sink ready</h1>
            <input type=file name=file id=fi multiple>
            <pre id=out>waiting...</pre>
            <script>
            const fi = document.getElementById('fi');
            const out = document.getElementById('out');
            fi.addEventListener('change', async () => {
              out.innerText = 'uploading ' + fi.files.length + ' file(s)...';
              const fd = new FormData();
              for (const f of fi.files) { fd.append('file', f, f.name || 'screenshot.png'); }
              const r = await fetch('/upload', {method:'POST', body:fd});
              const t = await r.text();
              out.innerText = 'saved:\\n' + t;
              window._lastSaved = t.split('\\n').filter(Boolean);
            });
            </script>
            </body></html>"""
            self.wfile.write(html)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/upload":
            self.send_error(404); return
        ctype = self.headers.get("Content-Type", "")
        length = int(self.headers.get("Content-Length", "0"))
        if not ctype.startswith("multipart/form-data") or length <= 0:
            self.send_error(400, "Need multipart"); return
        # Parse multipart
        body = self.rfile.read(length)
        # Build a fake email message for BytesParser
        msg = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {ctype}\r\n\r\n".encode() + body
        )
        saved = []
        if msg.is_multipart():
            idx = 0
            for part in msg.iter_parts():
                fname = part.get_filename() or f"upload_{idx}.bin"
                # Sanitize filename
                safe = "".join(c for c in fname if c.isalnum() or c in ".-_")
                if not safe:
                    safe = f"upload_{idx}.bin"
                outpath = os.path.join(OUT_DIR, safe)
                # Avoid clobber
                base, ext = os.path.splitext(outpath)
                i = 1
                while os.path.exists(outpath):
                    outpath = f"{base}_{i}{ext}"; i += 1
                with open(outpath, "wb") as f:
                    f.write(part.get_payload(decode=True) or b"")
                saved.append(outpath); idx += 1
                print(f"[receiver] saved {outpath} ({os.path.getsize(outpath)} bytes)", flush=True)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(("\n".join(saved)).encode())

    def log_message(self, *a, **k):
        pass

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"[receiver] listening on http://127.0.0.1:{port} -> {OUT_DIR}", flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
