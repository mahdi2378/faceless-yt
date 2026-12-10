#!/usr/bin/env python3
"""Instagram comments + DM helpers via the official API — stdlib only.

Allowed under Meta's rules (needs the matching permissions on your app):
  - list comments on your media, reply to a comment, hide/unhide comments
  - send a DM reply to someone who messaged you (24h standard window,
    or 7-day Human Agent tag — see INSTAGRAM-SETUP.md)

NOT supported here, by design: mass DM, scraping strangers, auto-follow/like.
Those are spam/invalid-engagement under Meta policy and get accounts banned.

Fully automatic DM replies need a public HTTPS webhook that Meta calls, then
this file gains an auto-reply loop on top of send_dm(). Until that webhook is
hosted, use the explicit commands below (you approve every message).

Usage:
  python3 instagram_inbox.py list-comments --media-id <id>
  python3 instagram_inbox.py reply --comment-id <id> --text "Thanks!"
  python3 instagram_inbox.py hide --comment-id <id>
  python3 instagram_inbox.py conversations
  python3 instagram_inbox.py send-dm --recipient-id <id> --text "Hi!"
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "instagram.json")


def die(msg):
    sys.exit(f"\nERROR: {msg}\n")


def load_config():
    if not os.path.exists(CONFIG_FILE):
        die("instagram.json not found (copy instagram.example.json). See INSTAGRAM-SETUP.md.")
    with open(CONFIG_FILE) as f:
        cfg = json.load(f)
    if not cfg.get("accessToken") or not cfg.get("igUserId"):
        die("instagram.json must contain accessToken and igUserId.")
    cfg.setdefault("host", "graph.instagram.com")
    cfg.setdefault("apiVersion", "v23.0")
    return cfg


class Api:
    def __init__(self, cfg):
        self.token = cfg["accessToken"]
        self.base = f"https://{cfg['host']}/{cfg['apiVersion']}"
        self.ig_id = cfg["igUserId"]

    def call(self, method, path, params=None, body=None):
        url = f"{self.base}/{path.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data, headers = None, {"Authorization": f"Bearer {self.token}"}
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            die(f"{method} {path} failed (HTTP {e.code}):\n{e.read().decode(errors='replace')[:1200]}")


def show(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def cmd_list_comments(api, a):
    r = api.call("GET", f"{a.media_id}/comments",
                 params={"fields": "id,text,username,timestamp,likes", "limit": a.limit})
    for c in r.get("data", []):
        print(f"[{c.get('timestamp','')}] @{c.get('username','?')} "
              f"(♥{c.get('likes',0)}): {c.get('text','')}\n  id: {c.get('id')}")
    if not r.get("data"):
        print("(no comments)")


def cmd_reply(api, a):
    if len(a.text) > 1000:
        die("Comment replies are limited to 1,000 characters.")
    show(api.call("POST", f"{a.comment_id}/replies", params={"message": a.text}))


def cmd_hide(api, a):
    show(api.call("POST", f"{a.comment_id}", params={"hide": "false" if a.unhide else "true"}))


def cmd_conversations(api, a):
    r = api.call("GET", f"{api.ig_id}/conversations",
                 params={"platform": "instagram", "fields": "id,participants,updated_time", "limit": a.limit})
    show(r.get("data", []))


def cmd_send_dm(api, a):
    if len(a.text) > 1000:
        die("DM text is limited to 1,000 characters.")
    body = {
        "recipient": {"id": a.recipient_id},
        "message": {"text": a.text},
    }
    if a.human_agent:
        body["messaging_type"] = "MESSAGE_TAG"
        body["tag"] = "HUMAN_AGENT"
        print("Sending with HUMAN_AGENT tag (only valid within 7 days of their message).")
    else:
        body["messaging_type"] = "RESPONSE"
        print("Sending as RESPONSE (only valid within 24h of their last message).")
    show(api.call("POST", f"{api.ig_id}/messages", body=body))


def main():
    ap = argparse.ArgumentParser(description="Instagram comments + DM (official API)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("list-comments"); p.add_argument("--media-id", required=True); p.add_argument("--limit", type=int, default=25)
    p = sub.add_parser("reply"); p.add_argument("--comment-id", required=True); p.add_argument("--text", required=True)
    p = sub.add_parser("hide"); p.add_argument("--comment-id", required=True); p.add_argument("--unhide", action="store_true")
    p = sub.add_parser("conversations"); p.add_argument("--limit", type=int, default=25)
    p = sub.add_parser("send-dm"); p.add_argument("--recipient-id", required=True); p.add_argument("--text", required=True); p.add_argument("--human-agent", action="store_true")

    a = ap.parse_args()
    api = Api(load_config())
    {
        "list-comments": cmd_list_comments,
        "reply": cmd_reply,
        "hide": cmd_hide,
        "conversations": cmd_conversations,
        "send-dm": cmd_send_dm,
    }[a.cmd](api, a)


if __name__ == "__main__":
    main()
