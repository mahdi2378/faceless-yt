#!/usr/bin/env python3
"""Upload a built episode PUBLIC, set its custom thumbnail, and log it.

Usage: python3 publish.py --meta episodes/<slug>/meta.json [--privacy public]
Uses the scopes already saved in token.json (youtube.upload + force-ssl).
"""
import argparse
import json
import os
import urllib.request
import urllib.error
from datetime import datetime

import upload as up

HERE = up.HERE


def set_thumbnail(video_id, token, thumb):
    try:
        data = open(thumb, "rb").read()
        url = f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}"
        req = urllib.request.Request(url, data=data, method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"})
        with urllib.request.urlopen(req, timeout=120) as r:
            print(f"Thumbnail set: HTTP {r.status}")
            return True
    except urllib.error.HTTPError as e:
        print(f"Thumbnail failed HTTP {e.code}: {e.read().decode()[:400]}")
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True)
    ap.add_argument("--video")
    ap.add_argument("--privacy", choices=["public", "unlisted", "private"])
    a = ap.parse_args()

    meta = json.load(open(a.meta))
    video = a.video or meta.get("file")
    privacy = a.privacy or meta.get("privacy", "public")
    token = up.access_token()
    vid = up.upload(video, meta, token, privacy)

    thumb = meta.get("thumbnail")
    if thumb and os.path.exists(thumb):
        set_thumbnail(vid, token, thumb)

    log_path = os.path.join(HERE, "published-log.json")
    log = json.load(open(log_path)) if os.path.exists(log_path) else {"published": []}
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Asia/Dhaka")).isoformat()
    except Exception:
        now = datetime.now().astimezone().isoformat()
    log.setdefault("published", []).append({
        "slug": meta.get("slug"), "title": meta.get("title"), "videoId": vid,
        "url": f"https://youtu.be/{vid}", "duration": meta.get("duration"),
        "privacy": privacy, "date": now,
    })
    json.dump(log, open(log_path, "w"), indent=2)
    print(f"\nPUBLISHED: https://youtu.be/{vid} ({privacy}, logged)")


if __name__ == "__main__":
    main()
