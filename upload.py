#!/usr/bin/env python3
"""Upload a video to YouTube with OAuth 2.0 — stdlib only, Android/Termux friendly.

One-time setup:
  1. Google Cloud Console -> create project -> enable "YouTube Data API v3"
  2. OAuth consent screen -> External -> add your Google account as test user
  3. Credentials -> Create OAuth client ID -> type "Desktop app"
  4. Add redirect URI:  http://localhost:8765/
  5. Download the JSON and save it here as client_secret.json

Then (first run opens a browser to authorize):
  python3 upload.py --meta episodes/space-facts-01/meta.json
  python3 upload.py --video out.mp4 --meta meta.json --privacy public
"""
import argparse
import base64
import hashlib
import http.server
import json
import os
import secrets
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT_FILE = os.path.join(HERE, "client_secret.json")
TOKEN_FILE = os.path.join(HERE, "token.json")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos"
    "?uploadType=resumable&part=snippet,status"
)
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
PORT = int(os.environ.get("OAUTH_PORT", "8765"))


def die(msg):
    sys.exit(f"\nERROR: {msg}\n")


def load_client():
    if not os.path.exists(CLIENT_FILE):
        die(
            "client_secret.json not found.\n"
            "Create an OAuth 'Desktop app' client in Google Cloud Console and save\n"
            "the downloaded JSON as: " + CLIENT_FILE
        )
    with open(CLIENT_FILE) as f:
        data = json.load(f)
    block = data.get("installed") or data.get("web")
    if not block or "client_id" not in block or "client_secret" not in block:
        die("client_secret.json is not a valid OAuth client file.")
    return block["client_id"], block["client_secret"]


def post_form(url, fields):
    body = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def save_token(token):
    with open(TOKEN_FILE, "w") as f:
        json.dump(token, f, indent=2)
    try:
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass


class CodeHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        self.server.result = q
        ok = "code" in q
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        msg = (
            "✅ Authorization received. You can close this tab and go back to the terminal."
            if ok
            else "❌ Authorization failed: " + q.get("error", ["unknown"])[0]
        )
        self.wfile.write(
            f"<html><body style='font-family:sans-serif;padding:40px;font-size:20px'>{msg}</body></html>".encode()
        )

    def log_message(self, *a):
        pass


def authorize(client_id, client_secret):
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    redirect_uri = f"http://localhost:{PORT}/"

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "state": state,
        "access_type": "offline",
        "prompt": "consent",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    url = AUTH_URL + "?" + urllib.parse.urlencode(params)

    print("\nOpen this URL in any browser on this phone and approve access:\n")
    print(url + "\n")
    print(f"(Waiting for the redirect on {redirect_uri} ...)\n")
    for opener in ("termux-open-url", "xdg-open"):
        try:
            os.system(f"{opener} '{url}' >/dev/null 2>&1 &")
        except Exception:
            pass

    server = http.server.HTTPServer(("127.0.0.1", PORT), CodeHandler)
    server.result = None
    server.timeout = 1
    deadline = time.time() + 300
    while time.time() < deadline and not server.result:
        server.handle_request()
    result = server.result
    server.server_close()

    if not result:
        die("Timed out waiting for authorization (5 min). Run again.")
    if "error" in result:
        die("Authorization denied: " + result["error"][0])
    if result.get("state", [""])[0] != state:
        die("OAuth state mismatch — aborting.")
    code = result["code"][0]

    token = post_form(
        TOKEN_URL,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        },
    )
    token["expires_at"] = time.time() + token.get("expires_in", 3600) - 60
    token["client_id"] = client_id
    token["client_secret"] = client_secret
    save_token(token)
    print("Authorized ✔  (token saved to token.json)\n")
    return token


def access_token():
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            token = json.load(f)
        if token.get("refresh_token"):
            if time.time() < token.get("expires_at", 0):
                return token["access_token"]
            print("Refreshing access token...")
            fresh = post_form(
                TOKEN_URL,
                {
                    "client_id": token["client_id"],
                    "client_secret": token["client_secret"],
                    "grant_type": "refresh_token",
                    "refresh_token": token["refresh_token"],
                },
            )
            token["access_token"] = fresh["access_token"]
            token["expires_at"] = time.time() + fresh.get("expires_in", 3600) - 60
            save_token(token)
            return token["access_token"]

    client_id, client_secret = load_client()
    token = authorize(client_id, client_secret)
    return token["access_token"]


def upload(video, meta, token, privacy):
    size = os.path.getsize(video)
    box = {
        "snippet": {
            "title": meta.get("title", "Untitled")[:100],
            "description": meta.get("description", "")[:5000],
            "tags": meta.get("tags", [])[:30],
            "categoryId": str(meta.get("categoryId", "27")),
            "defaultLanguage": "en",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "embeddable": True,
        },
    }

    print(f"Starting upload: {os.path.basename(video)} ({size/1e6:.1f} MB)")
    init = urllib.request.Request(
        UPLOAD_URL,
        data=json.dumps(box).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(size),
        },
    )
    try:
        with urllib.request.urlopen(init, timeout=120) as r:
            location = r.headers.get("Location")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        die(f"YouTube API rejected the upload session (HTTP {e.code}):\n{body[:1200]}")

    if not location:
        die("No resumable upload URL returned.")

    print("Uploading video data... (large file, keep the app open)")
    with open(video, "rb") as f:
        data = f.read()
    put = urllib.request.Request(
        location,
        data=data,
        method="PUT",
        headers={"Content-Type": "video/mp4", "Content-Length": str(size)},
    )
    try:
        with urllib.request.urlopen(put, timeout=1800) as r:
            result = json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        die(f"YouTube rejected the upload (HTTP {e.code}):\n{body[:1200]}")

    vid = result.get("id")
    print(f"\n✅ Uploaded: https://youtu.be/{vid}")
    print(f"   Privacy: {privacy}")
    return vid


def main():
    ap = argparse.ArgumentParser(description="Upload a video to YouTube")
    ap.add_argument("--video", help="video file (defaults to meta.file)")
    ap.add_argument("--meta", required=True, help="meta.json produced by build.mjs")
    ap.add_argument("--privacy", choices=["public", "unlisted", "private"])
    args = ap.parse_args()

    with open(args.meta) as f:
        meta = json.load(f)
    video = args.video or meta.get("file")
    if not video or not os.path.exists(video):
        die(f"Video file not found: {video}")
    privacy = args.privacy or meta.get("privacy", "unlisted")

    token = access_token()
    upload(video, meta, token, privacy)


if __name__ == "__main__":
    main()
