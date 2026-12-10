#!/usr/bin/env python3
"""Publish a Reel to Instagram via the official Instagram API — stdlib only.

Flow (Meta Content Publishing): create media container -> Meta fetches the
video from a public https URL -> poll until FINISHED -> publish.
Limits: 100 API-published posts per account per rolling 24h.

Setup (one time):
  1. Instagram account must be Creator/Business (professional).
  2. Create a Meta app (developers.facebook.com) and add the Instagram API
     product; grant instagram_business_basic + instagram_business_content_publish
     (plus _manage_comments / _manage_messages / _manage_insights for inbox.py).
  3. Get a long-lived access token and save instagram.json next to this file
     (copy instagram.example.json; never commit the real one).
  4. Host reel.mp4 / cover.jpg at public https URLs (Meta curls them).
     See INSTAGRAM-SETUP.md.

Usage:
  python3 make_reel.py --meta episodes/<slug>/meta.json
  python3 instagram_upload.py --meta episodes/<slug>/ig-meta.json \\
      --video-url https://.../reel.mp4 --cover-url https://.../cover.jpg
  python3 instagram_upload.py --meta ... --video-url ... --dry-run
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "instagram.json")
LOG_FILE = os.path.join(HERE, "instagram-log.json")


def die(msg):
    sys.exit(f"\nERROR: {msg}\n")


def load_config():
    if not os.path.exists(CONFIG_FILE):
        die(
            "instagram.json not found.\n"
            "Copy instagram.example.json -> instagram.json and fill in your\n"
            "igUserId + long-lived accessToken. See INSTAGRAM-SETUP.md."
        )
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
        data = None
        headers = {"Authorization": f"Bearer {self.token}"}
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:1200]
            die(f"{method} {path} failed (HTTP {e.code}):\n{detail}")

    def create_container(self, payload):
        return self.call("POST", f"{self.ig_id}/media", params=payload)

    def container_status(self, container_id):
        return self.call("GET", f"{container_id}", params={"fields": "status_code,status"})

    def publish(self, container_id):
        return self.call("POST", f"{self.ig_id}/media_publish",
                         params={"creation_id": container_id})

    def permalink(self, media_id):
        try:
            r = self.call("GET", f"{media_id}", params={"fields": "permalink,media_type"})
            return r.get("permalink")
        except SystemExit:
            return None


def wait_finished(api, container_id, poll_interval, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = api.container_status(container_id)
        status = r.get("status_code", "")
        print(f"  container {container_id}: {status}")
        if status == "FINISHED":
            return True
        if status in ("ERROR", "EXPIRED"):
            die(f"Container processing failed: {r.get('status', r)}")
        time.sleep(poll_interval)
    die(f"Timed out after {timeout}s waiting for the container. "
        "It may still finish — check status before re-creating (containers expire in 24h).")


def log_post(entry):
    log = json.load(open(LOG_FILE)) if os.path.exists(LOG_FILE) else {"published": []}
    try:
        from zoneinfo import ZoneInfo
        now = datetime.datetime.now(ZoneInfo("Asia/Dhaka")).isoformat()
    except Exception:
        now = datetime.datetime.now().astimezone().isoformat()
    entry["date"] = now
    log.setdefault("published", []).append(entry)
    with open(LOG_FILE, "w") as f:
        json.dump(log, f, indent=2)


def main():
    ap = argparse.ArgumentParser(description="Publish a Reel via the Instagram API")
    ap.add_argument("--meta", required=True, help="ig-meta.json from make_reel.py (or meta.json)")
    ap.add_argument("--video-url", required=True, help="public https URL of reel.mp4")
    ap.add_argument("--cover-url", help="public https URL of cover.jpg")
    ap.add_argument("--caption", help="override caption text")
    ap.add_argument("--no-share-feed", action="store_true", help="Reel tab only, not feed")
    ap.add_argument("--trial", action="store_true",
                    help="trial reel (shown to non-followers first, MANUAL graduation)")
    ap.add_argument("--dry-run", action="store_true", help="print the payload, no network calls")
    ap.add_argument("--poll-interval", type=int, default=20)
    ap.add_argument("--timeout", type=int, default=900, help="seconds to wait for processing")
    args = ap.parse_args()

    if not args.video_url.startswith("https://"):
        die("--video-url must be a public https:// URL (Meta fetches the file itself).")

    with open(args.meta) as f:
        meta = json.load(f)
    caption = args.caption or meta.get("caption") or meta.get("description") or ""
    if len(caption) > 2200:
        caption = caption[:2200]

    payload = {
        "media_type": "REELS",
        "video_url": args.video_url,
        "caption": caption,
        "share_to_feed": "false" if args.no_share_feed else "true",
    }
    if args.cover_url:
        payload["cover_url"] = args.cover_url
    if args.trial:
        payload["trial_params"] = json.dumps({"graduation_strategy": "MANUAL"})

    if args.dry_run:
        print("DRY RUN — would POST /<IG_ID>/media with:")
        print(json.dumps({**payload, "caption": caption[:300] + ("..." if len(caption) > 300 else "")}, indent=2))
        print(f"Caption length: {len(caption)} chars (limit 2200)")
        return

    cfg = load_config()
    api = Api(cfg)
    print(f"Creating media container for {cfg['igUserId']} ...")
    created = api.create_container(payload)
    container_id = created.get("id")
    if not container_id:
        die(f"No container id returned: {created}")

    wait_finished(api, container_id, args.poll_interval, args.timeout)

    print("Publishing ...")
    published = api.publish(container_id)
    media_id = published.get("id")
    link = api.permalink(media_id) if media_id else None
    print(f"\n✅ Published: media id {media_id}" + (f"\n   {link}" if link else ""))

    log_post({
        "slug": meta.get("slug"), "title": meta.get("title"),
        "mediaId": media_id, "permalink": link,
        "videoUrl": args.video_url, "trial": bool(args.trial),
    })
    print("Logged to instagram-log.json")


if __name__ == "__main__":
    main()
