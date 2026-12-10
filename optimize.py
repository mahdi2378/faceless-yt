#!/usr/bin/env python3
"""Apply SEO metadata from channel-kit/seo-meta.json to the uploaded video
and channel (title/description/tags + channel description/keywords + thumbnail).

Requires broader OAuth scopes (youtube.force-ssl + youtube.upload) than a
plain upload. First run prints an authorization URL and waits for approval
on http://localhost:8765/ — same flow as upload.py. Saves the new token to
token.json (works for uploads too).
"""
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
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(HERE, "token.json")
SEO_FILE = os.path.join(HERE, "channel-kit", "seo-meta.json")
THUMB_FILE = os.path.join(HERE, "episodes", "space-facts-01", "thumbnail.jpg")
PORT = 8765
SCOPES = "https://www.googleapis.com/auth/youtube.force-ssl https://www.googleapis.com/auth/youtube.upload"


def api(method, url, token, body=None, raw=None, ctype="application/json"):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        **({"Content-Type": ctype} if data else {}),
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:1500]


def post_form(url, fields):
    body = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def save_token(t):
    with open(TOKEN_FILE, "w") as f:
        json.dump(t, f, indent=2)
    os.chmod(TOKEN_FILE, 0o600)


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.result = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("<html><body style='font-family:sans-serif;padding:40px;font-size:20px'>✅ Done. Go back to the terminal.</body></html>".encode())

    def log_message(self, *a):
        pass


def authorize(client):
    client_id, client_secret = client["client_id"], client["client_secret"]
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    redirect_uri = f"http://localhost:{PORT}/"
    params = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
              "scope": SCOPES, "state": state, "access_type": "offline", "prompt": "consent",
              "code_challenge": challenge, "code_challenge_method": "S256"}
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
    print("\nOpen this URL and approve channel management:\n" + url + "\n", flush=True)
    server = http.server.HTTPServer(("127.0.0.1", PORT), H)
    server.result = None
    server.timeout = 1
    deadline = time.time() + 300
    while time.time() < deadline and not server.result:
        server.handle_request()
    server.server_close()
    if not server.result or "code" not in server.result:
        sys.exit("Authorization failed/timed out.")
    tok = post_form("https://oauth2.googleapis.com/token", {
        "client_id": client_id, "client_secret": client_secret, "code": server.result["code"][0],
        "code_verifier": verifier, "grant_type": "authorization_code", "redirect_uri": redirect_uri})
    tok["expires_at"] = time.time() + tok.get("expires_in", 3600) - 60
    tok["client_id"], tok["client_secret"] = client_id, client_secret
    save_token(tok)
    print("Authorized ✔", flush=True)
    return tok


def get_token():
    client = json.load(open(os.path.join(HERE, "client_secret.json")))["installed"]
    if os.path.exists(TOKEN_FILE):
        t = json.load(open(TOKEN_FILE))
        if "force-ssl" in (t.get("scope") or "") and time.time() < t.get("expires_at", 0):
            return t["access_token"]
        if "force-ssl" in (t.get("scope") or "") and t.get("refresh_token"):
            fresh = post_form("https://oauth2.googleapis.com/token", {
                "client_id": t["client_id"], "client_secret": t["client_secret"],
                "grant_type": "refresh_token", "refresh_token": t["refresh_token"]})
            t["access_token"] = fresh["access_token"]
            t["expires_at"] = time.time() + fresh.get("expires_in", 3600) - 60
            save_token(t)
            return t["access_token"]
    return authorize(client)["access_token"]


def main():
    seo = json.load(open(SEO_FILE))
    token = get_token()

    code, ch = api("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet,statistics,brandingSettings&mine=true", token)
    print("CHANNEL>", code, json.dumps(ch.get("items", [{}])[0].get("snippet", {}), ensure_ascii=False)[:300] if isinstance(ch, dict) else str(ch)[:400], flush=True)
    chan = ch["items"][0] if isinstance(ch, dict) and ch.get("items") else None

    code, v = api("GET", f"https://www.googleapis.com/youtube/v3/videos?part=snippet,status&id={seo['videoId']}", token)
    print("VIDEO GET>", code, flush=True)
    if code != 200:
        print(v); sys.exit(1)
    vsnip, vstat = v["items"][0]["snippet"], v["items"][0]["status"]
    body = {"id": seo["videoId"],
            "snippet": {"title": seo["title"], "description": seo["description"], "tags": seo["tags"],
                        "categoryId": vsnip.get("categoryId", "27"), "defaultLanguage": "en",
                        "defaultAudioLanguage": "en"},
            "status": {"privacyStatus": vstat.get("privacyStatus", "unlisted"),
                       "selfDeclaredMadeForKids": False, "embeddable": True}}
    code, r = api("PUT", "https://www.googleapis.com/youtube/v3/videos?part=snippet,status", token, body)
    print("VIDEO UPDATE>", code, (r.get("snippet", {}).get("title") if isinstance(r, dict) else str(r)[:500]), flush=True)

    if os.path.exists(THUMB_FILE):
        raw = open(THUMB_FILE, "rb").read()
        code, r = api("POST", f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={seo['videoId']}",
                      token, raw=raw, ctype="image/jpeg")
        print("THUMBNAIL>", code, str(r)[:300], flush=True)

    if chan:
        body2 = {"id": chan["id"],
                 "snippet": {"title": chan["snippet"].get("title", ""), "description": seo["channelDescription"]},
                 "brandingSettings": {"channel": {"keywords": seo["channelKeywords"]}}}
        code, r = api("PUT", "https://www.googleapis.com/youtube/v3/channels?part=snippet,brandingSettings", token, body2)
        print("CHANNEL UPDATE>", code, str(r)[:500], flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
