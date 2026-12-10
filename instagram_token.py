#!/usr/bin/env python3
"""Check / refresh / exchange the Instagram long-lived token — stdlib only.

  python3 instagram_token.py check
      Validates the saved token against /me. Prints account info, never the token.

  python3 instagram_token.py refresh
      Extends a long-lived token (ig_refresh_token grant, ~60 more days) and
      writes the new token back to instagram.json (mode 600). Run this before
      the old one expires; a token must not be already expired to refresh.

  python3 instagram_token.py exchange --short-token <TOKEN> --ig-user-id <ID>
      [--app-secret <SECRET>] [--create]
      Exchanges a short-lived (~1h) token for a long-lived one and saves it.
      --app-secret defaults to "appSecret" in instagram.json. --create makes a
      new instagram.json if none exists (needs --ig-user-id).

The token itself is never printed.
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


def load_config(required=True):
    if not os.path.exists(CONFIG_FILE):
        if required:
            die("instagram.json not found. Run `exchange ... --create` or copy instagram.example.json.")
        return {}
    with open(CONFIG_FILE) as f:
        return json.load(f)


def save_config(cfg):
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONFIG_FILE)
    os.chmod(CONFIG_FILE, 0o600)


def get_json(url):
    try:
        with urllib.request.urlopen(url, timeout=120) as r:
            return json.load(r), None
    except urllib.error.HTTPError as e:
        return None, f"HTTP {e.code}: {e.read().decode(errors='replace')[:800]}"


def host_of(cfg):
    return cfg.get("host") or "graph.instagram.com"


def cmd_check(cfg):
    token = cfg.get("accessToken") or die("instagram.json has no accessToken.")
    api_ver = cfg.get("apiVersion") or "v23.0"
    url = f"https://{host_of(cfg)}/{api_ver}/me?" + urllib.parse.urlencode(
        {"fields": "id,username,account_type,media_count,followers_count",
         "access_token": token})
    data, err = get_json(url)
    if err:
        die(f"Token check failed ({err}).\nThe token may be expired — run `refresh`, "
            "or `exchange --short-token ...` for a fresh long-lived token.")
    print("✅ Token works:")
    print(f"   id:           {data.get('id')}")
    print(f"   username:     @{data.get('username')}")
    print(f"   account type: {data.get('account_type')}")
    print(f"   media:        {data.get('media_count')}   followers: {data.get('followers_count')}")
    if cfg.get("igUserId") and str(cfg["igUserId"]) != str(data.get("id")):
        print(f"⚠️  instagram.json igUserId ({cfg['igUserId']}) != /me id ({data.get('id')}) — fix the file.")


def cmd_refresh(cfg):
    token = cfg.get("accessToken") or die("instagram.json has no accessToken.")
    # Long-lived tokens refresh against the base host without an API version.
    url = f"https://{host_of(cfg)}/refresh_access_token?" + urllib.parse.urlencode(
        {"grant_type": "ig_refresh_token", "access_token": token})
    data, err = get_json(url)
    if err:
        die(f"Refresh failed ({err}).\nOnly long-lived tokens can be refreshed, and only "
            "before they expire (~60 days). Use `exchange` for a new one.")
    new_token = data.get("access_token") or die(f"No access_token in response: {data}")
    cfg["accessToken"] = new_token
    save_config(cfg)
    days = (data.get("expires_in") or 0) // 86400
    print(f"✅ Token refreshed and saved to instagram.json (valid ~{days} days).")


def cmd_exchange(a, cfg):
    secret = a.app_secret or cfg.get("appSecret") or die(
        "No app secret: pass --app-secret or set \"appSecret\" in instagram.json.")
    url = f"https://{host_of(cfg)}/access_token?" + urllib.parse.urlencode({
        "grant_type": "ig_exchange_token", "client_secret": secret,
        "access_token": a.short_token})
    data, err = get_json(url)
    if err:
        die(f"Exchange failed ({err}).")
    long_token = data.get("access_token") or die(f"No access_token in response: {data}")
    if not os.path.exists(CONFIG_FILE) and not a.create:
        die("instagram.json doesn't exist yet — re-run with --create --ig-user-id <ID>.")
    cfg.setdefault("mode", "instagram_login")
    cfg.setdefault("host", "graph.instagram.com")
    cfg.setdefault("apiVersion", "v23.0")
    if a.ig_user_id:
        cfg["igUserId"] = a.ig_user_id
    elif not cfg.get("igUserId"):
        die("No igUserId: pass --ig-user-id <ID> (from Graph API Explorer /me).")
    cfg["accessToken"] = long_token
    if cfg.get("appSecret") in (None, ""):
        cfg["appSecret"] = secret
    save_config(cfg)
    days = (data.get("expires_in") or 0) // 86400
    print(f"✅ Long-lived token saved to instagram.json (~{days} days, mode 600).")
    print("   Run `python3 instagram_token.py check` to verify.")


def main():
    ap = argparse.ArgumentParser(description="Instagram token check / refresh / exchange")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("refresh")
    p = sub.add_parser("exchange")
    p.add_argument("--short-token", required=True)
    p.add_argument("--app-secret", help="default: appSecret in instagram.json")
    p.add_argument("--ig-user-id", help="your Instagram user id (from /me)")
    p.add_argument("--create", action="store_true", help="create instagram.json if missing")
    a = ap.parse_args()
    if a.cmd == "exchange":
        cmd_exchange(a, load_config(required=a.create is False and os.path.exists(CONFIG_FILE)))
    elif a.cmd == "check":
        cmd_check(load_config())
    else:
        cmd_refresh(load_config())


if __name__ == "__main__":
    main()
