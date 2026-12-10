#!/usr/bin/env python3
"""Serve built Reels at public https URLs for Meta's fetcher — stdlib only.

Meta's Content Publishing API does not accept file uploads (Instagram Login
mode): you give it a public https URL and Meta downloads the file itself.
This script serves ONLY two whitelist paths from episodes/ — never the whole
project (tokens/secrets live in the project root and must never be served):

    GET /reels/<slug>/reel.mp4
    GET /reels/<slug>/cover.jpg

Usage:
  python3 instagram_host.py serve [--port 8766]
      Local server only (useful with your own tunnel/host in another terminal).

  python3 instagram_host.py tunnel --slug <slug> [--port 8766]
      Starts the local server + a Cloudflare quick tunnel (needs the
      `cloudflared` binary: `pkg install cloudflared` on Termux), prints the
      public reel/cover URLs, and stays up until Ctrl-C. Copy the URLs into
      instagram_auto.py publish / instagram_upload.py in another terminal,
      or use `instagram_auto.py publish --slug <slug> --tunnel` which does
      the whole thing in one command.

Note: a quick-tunnel URL changes every run and only works while this process
is alive — publishing happens during that window, which is all Meta needs
(it finishes downloading during container processing).
"""
import argparse
import http.server
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
EPISODES_DIR = os.path.join(HERE, "episodes")
PATH_RE = re.compile(r"^/reels/([A-Za-z0-9_-]+)/(reel\.mp4|cover\.jpg)$")


def die(msg):
    sys.exit(f"\nERROR: {msg}\n")


class ReelHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=EPISODES_DIR, **kwargs)

    def do_GET(self):
        self._whitelist_or_404(super().do_GET)

    def do_HEAD(self):
        self._whitelist_or_404(super().do_HEAD)

    def _whitelist_or_404(self, serve):
        path = urllib.parse.urlparse(self.path).path
        m = PATH_RE.match(path)
        if not m:
            self.send_error(404, "Not found (only /reels/<slug>/reel.mp4 and cover.jpg are served)")
            return
        self.path = f"/{m.group(1)}/{m.group(2)}"
        serve()

    def log_message(self, fmt, *args):  # keep output readable
        sys.stderr.write(f"  [host] {self.command} {self.path}\n")


def start_server(port):
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), ReelHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def start_tunnel(local_url, timeout=90):
    """Spawn cloudflared quick tunnel; return (process, public_base_url)."""
    binary = shutil.which("cloudflared")
    if not binary:
        die("cloudflared not found. Install it with: pkg install cloudflared")
    proc = subprocess.Popen(
        [binary, "tunnel", "--url", local_url, "--no-autoupdate"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    found = {}

    def reader():
        for line in proc.stdout:  # type: ignore[union-attr]
            m = re.search(r"https://[A-Za-z0-9-]+\.trycloudflare\.com", line)
            if m and "public_url" not in found:
                found["public_url"] = m.group(0)
            if line.strip().startswith(("ERR", "WRN")) or "error" in line.lower():
                sys.stderr.write(f"  [cloudflared] {line.rstrip()}\n")

    threading.Thread(target=reader, daemon=True).start()
    deadline = time.time() + timeout
    while time.time() < deadline:
        if "public_url" in found:
            public = found["public_url"].rstrip("/")
            _wait_until_ready(public, deadline)
            return proc, public
        if proc.poll() is not None:
            die("cloudflared exited early — see output above / try again.")
        time.sleep(0.5)
    proc.terminate()
    die(f"Timed out after {timeout}s waiting for the tunnel URL.")


def _wait_until_ready(public, deadline):
    """The trycloudflare URL prints before the edge connection is usable —
    early requests get HTTP 530. Poll until our origin answers (even a 404
    from the whitelist handler proves the tunnel is ready)."""
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(public + "/", timeout=10) as r:
                r.read(64)
                return
        except urllib.error.HTTPError as e:
            if e.code != 530:
                return
        except Exception:
            pass
        time.sleep(2)


def reel_urls(base, slug):
    base = base.rstrip("/")
    return (f"{base}/reels/{slug}/reel.mp4", f"{base}/reels/{slug}/cover.jpg")


def main():
    ap = argparse.ArgumentParser(description="Public hosting for Reels (Meta fetches by URL)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("serve"); p.add_argument("--port", type=int, default=8766)
    p = sub.add_parser("tunnel")
    p.add_argument("--slug", required=True)
    p.add_argument("--port", type=int, default=8766)
    a = ap.parse_args()

    httpd, local = start_server(a.port)
    print(f"Local host: {local}  (whitelist: /reels/<slug>/reel.mp4, cover.jpg)")
    if a.cmd == "serve":
        print("Serving until Ctrl-C. Expose with your own tunnel or use `tunnel`.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
        return

    print("Starting Cloudflare quick tunnel ...")
    proc, public = start_tunnel(local)
    video, cover = reel_urls(public, a.slug)
    print(f"\n✅ Public URLs (valid while this runs):\n   video: {video}\n   cover: {cover}")
    print("\nPublish from another terminal, e.g.:")
    print(f"  python3 instagram_upload.py --meta episodes/{a.slug}/ig-meta.json "
          f"\\ \n      --video-url {video} --cover-url {cover}")
    print("\nCtrl-C to stop.")
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        print("\nTunnel stopped.")


if __name__ == "__main__":
    main()
