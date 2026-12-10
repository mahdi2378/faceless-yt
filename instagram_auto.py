#!/usr/bin/env python3
"""One-command Instagram automation for the faceless-yt pipeline — stdlib only.

  python3 instagram_auto.py status [--online]
      Everything at a glance: token file, webhook config, cloudflared,
      and each episode (reel built? already published?). --online also
      pings /me via instagram_token.py check logic (needs token).

  python3 instagram_auto.py prepare [--slug <slug>] [--clip-seconds 90]
      Builds reel.mp4 + cover.jpg + ig-meta.json (via make_reel.py) for the
      given episode, or every unpublished one. Episodes longer than ~3 min
      get a --clip-seconds hook clip (Reels sweet spot); short ones use the
      full video. Skips slugs containing "test" unless --include-test.

  python3 instagram_auto.py publish-next [--public-base-url https://...]
                      [--trial] [--dry-run] [--clip-seconds 90]
      Publishes the next unpublished episode. With --public-base-url the
      reel must already be reachable at <base>/reels/<slug>/reel.mp4
      (see instagram_host.py). With --dry-run it prints what would happen.

  python3 instagram_auto.py publish --slug <slug> --tunnel [--trial]
      Fully automatic single publish: starts the local reel host +
      Cloudflare quick tunnel, publishes while the tunnel is up, then
      shuts both down. Needs: valid instagram.json token + cloudflared
      (`pkg install cloudflared`).

  python3 instagram_auto.py schedule-print
      Prints ready-to-paste Termux cron lines (daily publish + weekly
      token refresh). Nothing is scheduled until you add them.

Daily-cap safety: an episode already in instagram-log.json is never
published twice; "test" episodes are skipped by default.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

EPISODES_DIR = os.path.join(HERE, "episodes")
LOG_FILE = os.path.join(HERE, "instagram-log.json")
IG_CONFIG = os.path.join(HERE, "instagram.json")
AUTO_CONFIG = os.path.join(HERE, "instagram-auto.json")


def die(msg):
    sys.exit(f"\nERROR: {msg}\n")


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


def published_slugs():
    return {e.get("slug") for e in load_json(LOG_FILE, {}).get("published", [])}


def episodes(include_test=False):
    """[(slug, meta_dict)] for dirs that have a meta.json with a real video."""
    out = []
    if not os.path.isdir(EPISODES_DIR):
        return out
    for name in sorted(os.listdir(EPISODES_DIR)):
        if not include_test and "test" in name.lower():
            continue
        meta_path = os.path.join(EPISODES_DIR, name, "meta.json")
        if not os.path.exists(meta_path):
            continue
        meta = load_json(meta_path, {})
        if meta.get("file") and os.path.exists(meta["file"]):
            out.append((name, meta))
    return out


def reel_state(slug):
    d = os.path.join(EPISODES_DIR, slug)
    return {
        "reel": os.path.exists(os.path.join(d, "reel.mp4")),
        "ig_meta": os.path.exists(os.path.join(d, "ig-meta.json")),
    }


def pending(include_test=False):
    pub = published_slugs()
    return [(s, m) for s, m in episodes(include_test) if s not in pub]


def clip_for(meta, clip_seconds):
    """Long episodes -> hook clip; short ones -> whole video."""
    duration = meta.get("duration") or 0
    return clip_seconds if duration > 180 else 0


def run(cmd, what):
    print(f"  {what}: {' '.join(cmd)}")
    r = subprocess.run(cmd, cwd=HERE)
    return r.returncode


def prepare_one(slug, meta, clip_seconds):
    state = reel_state(slug)
    if state["reel"] and state["ig_meta"]:
        print(f"  {slug}: reel already built, skipping")
        return 0
    clip = clip_for(meta, clip_seconds)
    cmd = [sys.executable, os.path.join(HERE, "make_reel.py"),
           "--meta", os.path.join(EPISODES_DIR, slug, "meta.json")]
    if clip:
        cmd += ["--clip-seconds", str(clip)]
    return run(cmd, f"building reel for {slug}" + (f" (first {clip}s)" if clip else " (full)"))


def cmd_status(a):
    print("== Instagram automation status ==")
    cfg = load_json(IG_CONFIG, None)
    if cfg is None:
        print("Instagram token:  ❌ instagram.json missing — see INSTAGRAM-SETUP.md step 3")
    elif cfg.get("accessToken") and cfg.get("igUserId"):
        print(f"Instagram token:  ✅ present (igUserId {cfg['igUserId']})"
              + (", appSecret set" if cfg.get("appSecret") else ", appSecret NOT set (needed for webhook)"))
    else:
        print("Instagram token:  ⚠️  instagram.json exists but accessToken/igUserId missing")
    if a.online and cfg and cfg.get("accessToken"):
        print("Online check:")
        r = subprocess.run([sys.executable, os.path.join(HERE, "instagram_token.py"), "check"], cwd=HERE)
        if r.returncode != 0:
            print("  (check failed — see above)")

    auto = load_json(AUTO_CONFIG, None)
    if auto is None:
        print("DM auto-reply:    ❌ instagram-auto.json missing (copy instagram-auto.example.json)")
    else:
        print(f"DM auto-reply:    ✅ config present (dryRunSend={auto.get('dryRunSend')}, "
              f"autoDm={auto.get('autoDmReply')}, autoComment={auto.get('autoCommentReply')})")
    print(f"cloudflared:      {'✅ ' + shutil.which('cloudflared') if shutil.which('cloudflared') else '❌ not installed (pkg install cloudflared)'}")

    pub = published_slugs()
    print("\nEpisodes:")
    found = False
    for slug, meta in episodes(include_test=True):
        found = True
        st = reel_state(slug)
        mark = "TEST" if "test" in slug.lower() else ("published" if slug in pub else "PENDING")
        print(f"  [{mark:9s}] {slug:20s} {meta.get('duration','?')}s  "
              f"reel={'yes' if st['reel'] else 'no'}  ig-meta={'yes' if st['ig_meta'] else 'no'}")
    if not found:
        print("  (none with meta.json yet — build an episode first: node build.mjs ...)")

    nxt = pending()
    print(f"\nNext to publish: {nxt[0][0] if nxt else '(nothing pending)'}")
    return 0


def cmd_prepare(a):
    targets = []
    if a.slug:
        all_eps = dict(episodes(include_test=True))
        if a.slug not in all_eps:
            die(f"No built episode '{a.slug}' (needs meta.json + final video).")
        targets = [(a.slug, all_eps[a.slug])]
    else:
        targets = pending(include_test=a.include_test)
    if not targets:
        print("Nothing to prepare — all episodes already published (or none built).")
        return 0
    rc = 0
    for slug, meta in targets:
        rc |= prepare_one(slug, meta, a.clip_seconds)
    return rc


def pick_next(a):
    if a.slug:
        all_eps = dict(episodes(include_test=True))
        if a.slug not in all_eps:
            die(f"No built episode '{a.slug}'.")
        if a.slug in published_slugs():
            die(f"'{a.slug}' is already in instagram-log.json — refusing to publish twice.")
        return a.slug, all_eps[a.slug]
    nxt = pending(include_test=a.include_test)
    if not nxt:
        die("Nothing pending to publish (all built episodes are already in instagram-log.json).")
    return nxt[0]


def publish_with_base(slug, meta, base_url, a):
    clip = clip_for(meta, a.clip_seconds)
    if not a.dry_run:
        prepare_one(slug, meta, a.clip_seconds)
    elif not reel_state(slug)["ig_meta"]:
        print(f"  (dry-run: would first build the reel"
              + (f" — first {clip}s hook clip" if clip else " — full video") + ")")
    video = f"{base_url.rstrip('/')}/reels/{slug}/reel.mp4"
    cover = f"{base_url.rstrip('/')}/reels/{slug}/cover.jpg"
    d = os.path.join(EPISODES_DIR, slug)
    if a.dry_run and not os.path.exists(os.path.join(d, "ig-meta.json")):
        print(f"  (dry-run: would publish {slug})\n    video: {video}\n    cover: {cover}"
              + ("\n    trial reel: yes" if a.trial else ""))
        return 0
    cmd = [sys.executable, os.path.join(HERE, "instagram_upload.py"),
           "--meta", os.path.join(d, "ig-meta.json"),
           "--video-url", video, "--cover-url", cover]
    if a.trial:
        cmd.append("--trial")
    if a.dry_run:
        cmd.append("--dry-run")
    print(f"Publishing {slug} from {video}")
    return run(cmd, "instagram_upload.py")


def cmd_publish(a):
    slug, meta = pick_next(a)
    if a.tunnel:
        import instagram_host
        httpd, local = instagram_host.start_server(a.port)
        print(f"Local reel host: {local}")
        proc = None
        try:
            print("Starting Cloudflare quick tunnel (Meta needs a public https URL) ...")
            proc, public = instagram_host.start_tunnel(local)
            print(f"Tunnel: {public}")
            return publish_with_base(slug, meta, public, a)
        finally:
            if proc:
                proc.terminate()
            httpd.shutdown()
    if a.public_base_url:
        return publish_with_base(slug, meta, a.public_base_url, a)
    die("Give either --public-base-url <https-url> (reels served at <url>/reels/<slug>/...) "
        "or --tunnel (automatic local host + Cloudflare tunnel).")


def cmd_schedule_print(a):
    here = HERE
    print("# Add with:  pkg install cronie;  crontab -e")
    print("# (Termux cron only fires while the Termux app/service is alive — use termux-wake-lock.")
    print("#  Publishing via --tunnel needs cloudflared installed: pkg install cloudflared)")
    print("# Daily 18:30 Dhaka: publish the next pending Reel (needs valid token in instagram.json)")
    print(f"30 18 * * * cd {here} && python3 instagram_auto.py publish-next --tunnel >> instagram-auto-cron.log 2>&1")
    print("# Weekly token refresh (Sunday 09:00) — long-lived tokens last ~60 days:")
    print(f"0 9 * * 0 cd {here} && python3 instagram_token.py refresh >> instagram-auto-cron.log 2>&1")
    print("# NOTE: the DM webhook cannot be cron-started usefully without a stable")
    print("# public URL — run `python3 instagram_webhook.py` behind your named tunnel;")
    print("# see INSTAGRAM-SETUP.md 'DM auto-reply'.")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Instagram automation orchestrator")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status"); p.add_argument("--online", action="store_true",
                                                 help="also run instagram_token.py check")
    p = sub.add_parser("prepare")
    p.add_argument("--slug"); p.add_argument("--clip-seconds", type=int, default=90)
    p.add_argument("--include-test", action="store_true")

    for name in ("publish", "publish-next"):
        p = sub.add_parser(name)
        p.add_argument("--slug", help="episode slug (publish-next: first pending)")
        p.add_argument("--public-base-url", help="https base serving /reels/<slug>/reel.mp4")
        p.add_argument("--tunnel", action="store_true", help="auto local host + Cloudflare tunnel")
        p.add_argument("--port", type=int, default=8766)
        p.add_argument("--trial", action="store_true", help="trial reel (non-followers first)")
        p.add_argument("--dry-run", action="store_true")
        p.add_argument("--clip-seconds", type=int, default=90)
        p.add_argument("--include-test", action="store_true")

    sub.add_parser("schedule-print")
    a = ap.parse_args()
    if a.cmd == "status":
        sys.exit(cmd_status(a))
    if a.cmd == "prepare":
        sys.exit(cmd_prepare(a))
    if a.cmd in ("publish", "publish-next"):
        if a.cmd == "publish-next":
            a.slug = a.slug  # pick_next() handles None
        sys.exit(cmd_publish(a))
    if a.cmd == "schedule-print":
        sys.exit(cmd_schedule_print(a))


if __name__ == "__main__":
    main()
