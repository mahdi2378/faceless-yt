#!/usr/bin/env python3
"""Instagram performance insights via the official API — stdlib only.

Commands:
  python3 instagram_insights.py whoami
  python3 instagram_insights.py media [--limit 25]
  python3 instagram_insights.py insights --media-id <id>
  python3 instagram_insights.py account
  python3 instagram_insights.py best-time [--limit 20]

Needs the `instagram_business_manage_insights` permission on the token in
instagram.json (see INSTAGRAM-SETUP.md). best-time aggregates views/reach by
hour of day (Asia/Dhaka) from your recent media and ranks the hours — post
Reels in a top hour for the best first-hour push.
"""
import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(HERE, "instagram.json")
MEDIA_METRICS = ["reach", "views", "likes", "comments", "shares", "saved"]
ACCOUNT_METRICS = ["reach", "views", "profile_views"]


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

    def call_soft(self, method, path, params=None):
        """Return (data, error_string) instead of exiting — some metrics are
        not valid for every media type, so callers can skip the failures."""
        url = f"{self.base}/{path.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(
            url, method=method, headers={"Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r), None
        except urllib.error.HTTPError as e:
            return None, f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}"

    def call(self, method, path, params=None):
        data, err = self.call_soft(method, path, params)
        if err:
            die(f"{method} {path} failed: {err}")
        return data


def metric_map(data):
    """Insights payload -> {metric_name: value}. Handles both the plain
    {'value': n} shape and period/total_value shapes."""
    out = {}
    for item in (data or {}).get("data", []):
        name = item.get("name")
        if "value" in item:
            out[name] = item["value"]
        elif "total_value" in item:
            out[name] = item["total_value"].get("value")
        elif item.get("values"):
            out[name] = item["values"][-1].get("value")
    return out


def fetch_metrics(api, path, metrics):
    """Fetch metrics one by one so one invalid metric can't kill the rest."""
    total, errs = {}, {}
    for m in metrics:
        data, err = api.call_soft("GET", f"{path}/insights", params={"metric": m})
        if err:
            errs[m] = err
        else:
            total.update(metric_map(data))
    return total, errs


def show(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def cmd_whoami(api, a):
    show(api.call("GET", "me", params={
        "fields": "id,username,name,account_type,media_count,followers_count,follows_count,biography"}))


def cmd_media(api, a):
    r = api.call("GET", f"{api.ig_id}/media", params={
        "fields": "id,caption,media_type,permalink,timestamp,like_count,comments_count",
        "limit": a.limit})
    for m in r.get("data", []):
        cap = (m.get("caption") or "").replace("\n", " ")[:70]
        print(f"{m.get('timestamp','')} [{m.get('media_type','')}] ♥{m.get('like_count',0)} "
              f"💬{m.get('comments_count',0)} {cap}\n  id: {m.get('id')}  {m.get('permalink','')}")
    if not r.get("data"):
        print("(no media)")


def cmd_insights(api, a):
    vals, errs = fetch_metrics(api, a.media_id, MEDIA_METRICS)
    if vals:
        show(vals)
    for m, e in errs.items():
        print(f"  (metric {m} unavailable: {e})", file=sys.stderr)
    if not vals:
        die("No metrics returned — check the media id and the manage_insights permission.")


def cmd_account(api, a):
    vals, errs = fetch_metrics(api, api.ig_id, ACCOUNT_METRICS)
    if vals:
        show(vals)
    for m, e in errs.items():
        print(f"  (metric {m} unavailable: {e})", file=sys.stderr)
    if not vals:
        die("No account metrics returned (needs manage_insights permission).")


def cmd_best_time(api, a):
    r = api.call("GET", f"{api.ig_id}/media", params={
        "fields": "id,media_type,timestamp", "limit": a.limit})
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Asia/Dhaka")
    except Exception:
        tz = datetime.timezone.utc
    by_hour = {}
    used = 0
    for m in r.get("data", []):
        vals, _ = fetch_metrics(api, m["id"], ["views", "reach"])
        score = vals.get("views") or vals.get("reach") or 0
        try:
            ts = datetime.datetime.fromisoformat((m.get("timestamp") or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        hour = ts.astimezone(tz).hour
        by_hour.setdefault(hour, []).append(score)
        used += 1
    if not used:
        print("(no media with timestamps)")
        return
    ranked = sorted(
        ((sum(v) / len(v), hour, len(v)) for hour, v in by_hour.items()), reverse=True)
    print(f"Best posting hours (Asia/Dhaka) from last {used} posts, avg views/reach:")
    for avg, hour, n in ranked:
        print(f"  {hour:02d}:00–{(hour + 1) % 24:02d}:00  avg {avg:.0f}  ({n} posts)")


def main():
    ap = argparse.ArgumentParser(description="Instagram insights (official API)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("whoami")
    p = sub.add_parser("media"); p.add_argument("--limit", type=int, default=25)
    p = sub.add_parser("insights"); p.add_argument("--media-id", required=True)
    sub.add_parser("account")
    p = sub.add_parser("best-time"); p.add_argument("--limit", type=int, default=20)
    a = ap.parse_args()
    api = Api(load_config())
    {
        "whoami": cmd_whoami, "media": cmd_media, "insights": cmd_insights,
        "account": cmd_account, "best-time": cmd_best_time,
    }[a.cmd](api, a)


if __name__ == "__main__":
    main()
