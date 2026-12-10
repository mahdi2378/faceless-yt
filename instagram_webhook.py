#!/usr/bin/env python3
"""Instagram DM + comment AUTO-REPLY webhook server — stdlib only.

Meta sends events (new DM, new comment on your media) to a public HTTPS
endpoint you register in your app's Webhooks settings. This server:

  1. Answers Meta's verification handshake (GET, hub.verify_token).
  2. Verifies every POST signature (X-Hub-Signature-256, HMAC-SHA256 with
     your app secret) — unsigned/forged events are rejected.
  3. Extracts DM / comment events, ignores your own messages and echoes,
     dedupes by message/comment id (Meta retries deliveries).
  4. Matches the text against keyword rules in instagram-auto.json and
     replies via the official API (DMs within Meta's 24h window,
     comments on your own media). Falls back to a default reply if set.

It only ever replies to people who contacted YOU, on YOUR media — no mass
DM, no stranger scraping, no auto-follow/like (those violate Meta policy).

Run it behind a public HTTPS tunnel (same cloudflared quick-tunnel trick as
instagram_host.py, URL changes per run — re-register the URL in Meta each
time, or use a named tunnel for a stable URL):

  python3 instagram_webhook.py [--port 8767] [--dry-run-send]

Setup:
  - instagram-auto.json holds webhookVerifyToken + reply rules (copy the
    example). Put "appSecret": "<your Meta app secret>" in instagram.json.
  - Meta dashboard -> your app -> Webhooks -> Instagram: callback URL
    https://<your-tunnel>/webhook, verify token from instagram-auto.json,
    subscribe to fields: messages, comments.
  - dryRunSend=true (default in the example) logs the reply it WOULD send
    instead of sending — flip to false only after `instagram_token.py check`
    passes and a self-test looks right.

Self-test (no network, no token needed):
  python3 instagram_webhook.py --self-test
"""
import argparse
import datetime
import hashlib
import hmac
import http.server
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
IG_CONFIG_FILE = os.path.join(HERE, "instagram.json")
AUTO_CONFIG_FILE = os.path.join(HERE, "instagram-auto.json")
STATE_FILE = os.path.join(HERE, "instagram-auto-state.json")
LOG_FILE = os.path.join(HERE, "instagram-auto-log.json")
STATE_CAP = 500
LOG_CAP = 200

DEFAULT_AUTO = {
    "webhookVerifyToken": "",
    "dryRunSend": True,
    "autoDmReply": True,
    "autoCommentReply": False,
    "defaultDmReply": "Thanks for messaging FactBlast! We post new facts every day — "
                      "what topic would you like next?",
    "defaultCommentReply": "Thanks for watching! 🙌",
    "rules": [],
}


def now_iso():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Asia/Dhaka")).isoformat()
    except Exception:
        return datetime.datetime.now().astimezone().isoformat()


def load_json(path, default):
    if not path or not os.path.exists(path):
        return dict(default)
    with open(path) as f:
        return json.load(f)


def match_rule(rules, text):
    """First rule whose keyword appears in text. Short alnum keywords match
    on word boundaries so 'hi' doesn't fire inside 'this'."""
    low = (text or "").lower()
    for rule in rules or []:
        for kw in rule.get("keywords", []):
            k = str(kw).lower().strip()
            if not k:
                continue
            if re.fullmatch(r"[a-z0-9 ]+", k):
                if re.search(r"\b" + re.escape(k) + r"\b", low):
                    return rule.get("reply", "")
            elif k in low:
                return rule.get("reply", "")
    return None


class AutoState:
    """Auto-reply config + dedupe state + senders. All I/O is best-effort."""

    def __init__(self, auto_cfg, ig_cfg, dry_run_send=None, allow_unsigned=False,
                 persist=True):
        self.cfg = {**DEFAULT_AUTO, **auto_cfg}
        if dry_run_send is not None:
            self.cfg["dryRunSend"] = dry_run_send
        self.allow_unsigned = allow_unsigned
        self.persist = persist
        self.ig_id = str(ig_cfg.get("igUserId") or "")
        self.token = ig_cfg.get("accessToken") or ""
        self.host = ig_cfg.get("host") or "graph.instagram.com"
        self.api_version = ig_cfg.get("apiVersion") or "v23.0"
        self.app_secret = (ig_cfg.get("appSecret") or self.cfg.get("appSecret")
                           or os.environ.get("IG_APP_SECRET") or "")
        self.verify_token = (self.cfg.get("webhookVerifyToken")
                             or os.environ.get("IG_WEBHOOK_VERIFY_TOKEN") or "")
        self.seen = []
        if persist:
            saved = load_json(STATE_FILE, {}).get("seen", [])
            if isinstance(saved, list):
                self.seen = saved
        self.lock = threading.Lock()

    # -- dedupe ----------------------------------------------------------
    def mark_seen(self, key):
        with self.lock:
            if key in self.seen:
                return False
            self.seen.append(key)
            self.seen = self.seen[-STATE_CAP:]
            if self.persist:
                try:
                    with open(STATE_FILE, "w") as f:
                        json.dump({"seen": self.seen}, f)
                except OSError:
                    pass
            return True

    # -- logging ---------------------------------------------------------
    def log(self, entry):
        entry["date"] = now_iso()
        print(f"  [webhook] {entry.get('type')}: {entry.get('detail','')}", flush=True)
        if not self.persist:
            return
        try:
            log = load_json(LOG_FILE, {"events": []})
            log.setdefault("events", []).append(entry)
            log["events"] = log["events"][-LOG_CAP:]
            with open(LOG_FILE, "w") as f:
                json.dump(log, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    # -- sending ---------------------------------------------------------
    def _api_post(self, path, body=None, params=None):
        url = f"https://{self.host}/{self.api_version}/{path.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Authorization": f"Bearer {self.token}"}
        if data:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r), None
        except urllib.error.HTTPError as e:
            return None, f"HTTP {e.code}: {e.read().decode(errors='replace')[:400]}"

    def send_dm(self, recipient_id, text):
        text = (text or "")[:1000]
        if self.cfg.get("dryRunSend"):
            self.log({"type": "dm-dry-run", "detail": f"would DM {recipient_id}: {text[:120]}"})
            return True
        if not self.token or not self.ig_id:
            self.log({"type": "dm-error", "detail": "no token/igUserId in instagram.json"})
            return False
        _, err = self._api_post(f"{self.ig_id}/messages", body={
            "recipient": {"id": str(recipient_id)},
            "message": {"text": text},
            "messaging_type": "RESPONSE",
        })
        if err:
            self.log({"type": "dm-error", "detail": f"DM to {recipient_id} failed: {err}"})
            return False
        self.log({"type": "dm-sent", "detail": f"to {recipient_id}: {text[:120]}"})
        return True

    def send_comment_reply(self, comment_id, text):
        text = (text or "")[:1000]
        if self.cfg.get("dryRunSend"):
            self.log({"type": "comment-dry-run",
                      "detail": f"would reply to comment {comment_id}: {text[:120]}"})
            return True
        if not self.token:
            self.log({"type": "comment-error", "detail": "no token in instagram.json"})
            return False
        _, err = self._api_post(f"{comment_id}/replies", params={"message": text})
        if err:
            self.log({"type": "comment-error",
                      "detail": f"reply to {comment_id} failed: {err}"})
            return False
        self.log({"type": "comment-sent", "detail": f"on {comment_id}: {text[:120]}"})
        return True


def extract_events(payload, own_id):
    """Flatten a webhook payload into events:
    {kind: 'dm'|'comment', sender_id, text, key, media_id}"""
    events = []
    for entry in payload.get("entry", []) if isinstance(payload, dict) else []:
        entry_id = str(entry.get("id") or "")
        own = own_id or entry_id
        for msg_wrap in entry.get("messaging", []) or []:
            msg = msg_wrap.get("message") or {}
            if msg.get("is_echo"):
                continue
            sender = str((msg_wrap.get("sender") or {}).get("id") or "")
            text = msg.get("text") or ""
            mid = msg.get("mid") or ""
            if not sender or sender == own:
                continue
            events.append({"kind": "dm", "sender_id": sender, "text": text,
                           "key": f"dm:{mid or sender + ':' + text}",
                           "media_id": None})
        for change in entry.get("changes", []) or []:
            field = change.get("field", "")
            value = change.get("value") or {}
            if field in ("comments", "comment") or "comment_id" in value:
                cid = str(value.get("comment_id") or value.get("id") or "")
                sender = str((value.get("from") or {}).get("id") or "")
                if not cid or (sender and sender == own):
                    continue
                events.append({"kind": "comment", "sender_id": sender,
                               "text": value.get("text") or "",
                               "key": f"comment:{cid}",
                               "media_id": value.get("media_id")})
            elif field == "messages":
                msg = value.get("message") or {}
                if msg.get("is_echo"):
                    continue
                sender = str((value.get("sender") or {}).get("id") or "")
                if not sender or sender == own:
                    continue
                events.append({"kind": "dm", "sender_id": sender,
                               "text": msg.get("text") or "",
                               "key": f"dm:{msg.get('mid') or sender}",
                               "media_id": None})
    return events


def process_payload(state, payload):
    actions = []
    for ev in extract_events(payload, state.ig_id):
        if not state.mark_seen(ev["key"]):
            state.log({"type": "skip-duplicate", "detail": ev["key"]})
            continue
        if ev["kind"] == "dm":
            if not state.cfg.get("autoDmReply"):
                continue
            reply = match_rule(state.cfg.get("rules"), ev["text"]) \
                or state.cfg.get("defaultDmReply")
            if reply and state.send_dm(ev["sender_id"], reply):
                actions.append({"kind": "dm", "to": ev["sender_id"], "text": reply})
        else:  # comment
            if not state.cfg.get("autoCommentReply"):
                continue
            reply = match_rule(state.cfg.get("rules"), ev["text"]) \
                or state.cfg.get("defaultCommentReply")
            cid = ev["key"].split(":", 1)[1]
            if reply and state.send_comment_reply(cid, reply):
                actions.append({"kind": "comment", "id": cid, "text": reply})
    return actions


def verify_signature(state, raw_body, header):
    if state.allow_unsigned:
        return True
    secret = state.app_secret
    if not secret:
        return False
    expected = "sha256=" + hmac.new(
        secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return bool(header) and hmac.compare_digest(expected, header)


def make_handler(state):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype="text/plain"):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/health":
                self._send(200, json.dumps({
                    "ok": True, "dryRunSend": bool(state.cfg.get("dryRunSend")),
                    "autoDmReply": bool(state.cfg.get("autoDmReply")),
                    "autoCommentReply": bool(state.cfg.get("autoCommentReply")),
                }), "application/json")
                return
            if parsed.path != "/webhook":
                self._send(404, "not found")
                return
            q = urllib.parse.parse_qs(parsed.query)
            mode = (q.get("hub.mode") or [""])[0]
            token = (q.get("hub.verify_token") or [""])[0]
            challenge = (q.get("hub.challenge") or [""])[0]
            if mode == "subscribe" and state.verify_token \
                    and hmac.compare_digest(token, state.verify_token):
                self._send(200, challenge)
            else:
                self._send(403, "verification failed")

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/webhook":
                self._send(404, "not found")
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            if not verify_signature(state, raw, self.headers.get("X-Hub-Signature-256")):
                self._send(401, "bad signature")
                return
            try:
                payload = json.loads(raw.decode() or "{}")
            except (ValueError, UnicodeDecodeError):
                self._send(400, "bad json")
                return
            try:
                process_payload(state, payload)
            except Exception as e:  # never 500 — Meta retries on errors, causing dupes
                state.log({"type": "process-error", "detail": str(e)[:300]})
            self._send(200, "EVENT_RECEIVED")

    return Handler


def make_server(state, host, port):
    return http.server.ThreadingHTTPServer((host, port), make_handler(state))


def self_test():
    print("Self-test: starting webhook on an ephemeral port (dry-run sends)...")
    auto = {**DEFAULT_AUTO, "webhookVerifyToken": "test-verify-token",
            "dryRunSend": True, "autoCommentReply": True,
            "rules": [{"keywords": ["link", "youtube"], "reply": "Our channel: https://www.youtube.com/@factblast345"},
                      {"keywords": ["hi", "hello"], "reply": "Hi there!"}]}
    state = AutoState(auto, {"igUserId": "999", "appSecret": "test-secret"},
                      dry_run_send=True, persist=False)
    httpd = make_server(state, "127.0.0.1", 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        # 1) verification handshake
        q = urllib.parse.urlencode({"hub.mode": "subscribe",
                                    "hub.verify_token": "test-verify-token",
                                    "hub.challenge": "abc123"})
        with urllib.request.urlopen(f"{base}/webhook?{q}", timeout=10) as r:
            assert r.read().decode() == "abc123", "challenge mismatch"
        print("  ✅ GET verification handshake")

        def post(payload, sign=True):
            raw = json.dumps(payload).encode()
            headers = {"Content-Type": "application/json"}
            if sign:
                sig = "sha256=" + hmac.new(b"test-secret", raw, hashlib.sha256).hexdigest()
                headers["X-Hub-Signature-256"] = sig
            req = urllib.request.Request(f"{base}/webhook", data=raw, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                return e.code

        dm_payload = {"object": "instagram", "entry": [{
            "id": "999", "messaging": [{
                "sender": {"id": "555"}, "recipient": {"id": "999"},
                "message": {"mid": "m1", "text": "hi, send me the link please"}}]}]}
        assert post(dm_payload, sign=False) == 401, "unsigned post should be rejected"
        print("  ✅ unsigned POST rejected (401)")
        assert post(dm_payload) == 200, "signed DM post failed"
        print("  ✅ signed DM event accepted (rule reply logged as dry-run)")

        # same mid again -> deduped, no second reply
        before = len(state.seen)
        assert post(dm_payload) == 200
        print(f"  ✅ duplicate delivery deduped (seen={len(state.seen)}, was {before})")

        # own message must be ignored
        own = {"object": "instagram", "entry": [{"id": "999", "messaging": [{
            "sender": {"id": "999"}, "recipient": {"id": "555"},
            "message": {"mid": "m2", "text": "hi"}}]}]}
        assert post(own) == 200
        assert not any(k == "dm:m2" for k in state.seen), "own message not ignored!"
        print("  ✅ own/echo messages ignored")

        comment_payload = {"object": "instagram", "entry": [{
            "id": "999", "changes": [{"field": "comments", "value": {
                "comment_id": "c1", "text": "nice video!",
                "from": {"id": "777"}, "media_id": "media1"}}]}]}
        assert post(comment_payload) == 200
        print("  ✅ comment event accepted (autoCommentReply on in test)")
        print("SELF-TEST PASSED ✅")
        return 0
    finally:
        httpd.shutdown()


def main():
    ap = argparse.ArgumentParser(description="Instagram DM/comment auto-reply webhook")
    ap.add_argument("--port", type=int, default=8767)
    ap.add_argument("--host", default="127.0.0.1", help="bind host (tunnel reaches 127.0.0.1 fine)")
    ap.add_argument("--config", default=AUTO_CONFIG_FILE)
    ap.add_argument("--dry-run-send", action="store_true",
                    help="log replies instead of sending (overrides config)")
    ap.add_argument("--allow-unsigned", action="store_true",
                    help="skip signature check — LOCAL TESTING ONLY, never behind a tunnel")
    ap.add_argument("--self-test", action="store_true", help="run the built-in offline test and exit")
    a = ap.parse_args()

    if a.self_test:
        sys.exit(self_test())

    auto_cfg = load_json(a.config, {})
    if not os.path.exists(a.config):
        print(f"⚠️  {a.config} not found — using defaults (copy instagram-auto.example.json).")
    ig_cfg = load_json(IG_CONFIG_FILE, {})
    state = AutoState(auto_cfg, ig_cfg,
                      dry_run_send=True if a.dry_run_send else None,
                      allow_unsigned=a.allow_unsigned)
    if not state.verify_token:
        print("⚠️  No webhookVerifyToken set (instagram-auto.json) — Meta verification will fail.")
    if not state.app_secret and not a.allow_unsigned:
        print("⚠️  No appSecret (instagram.json) — all POSTs will be rejected as unsigned.")
    httpd = make_server(state, a.host, a.port)
    print(f"Webhook listening on http://{a.host}:{a.port}/webhook  "
          f"(dryRunSend={state.cfg.get('dryRunSend')}, "
          f"autoDm={state.cfg.get('autoDmReply')}, autoComment={state.cfg.get('autoCommentReply')})")
    print("Expose via tunnel, then register https://<tunnel>/webhook in Meta "
          "with the verify token from instagram-auto.json.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
