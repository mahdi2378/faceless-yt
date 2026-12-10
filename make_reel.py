#!/usr/bin/env python3
"""Convert a built landscape episode into a vertical Instagram Reel + caption.

The pipeline builds 1920x1080; Reels want 9:16 (1080x1920). This wraps the
video with a blurred copy of itself as the background (no content cropped,
captions stay readable), writes reel.mp4 + cover.jpg + ig-caption.txt and an
ig-meta.json sidecar next to the episode's meta.json.

Usage: python3 make_reel.py --meta episodes/<slug>/meta.json [--clip-seconds 90]
  --clip-seconds N: only the first N seconds become the Reel (hook clip for
  long episodes — Reels perform best short); default 0 = whole video.
Stdlib only, needs ffmpeg (already used by build.mjs).
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CAPTION_LIMIT = 2200  # Instagram caption max length


def die(msg):
    sys.exit(f"\nERROR: {msg}\n")


def hashtag(tag):
    tag = re.sub(r"[^a-zA-Z0-9]+", "", str(tag).strip())
    return f"#{tag.lower()}" if tag else ""


def build_caption(meta):
    title = (meta.get("title") or "").strip()
    desc = (meta.get("description") or "").strip()
    tags = " ".join(h for h in (hashtag(t) for t in meta.get("tags", [])[:12]) if h)
    # Don't repeat a hashtag block that is already inside the description.
    if tags and all(h.lower() in desc.lower() for h in tags.split()[:3]):
        tags = ""
    caption = "\n\n".join(p for p in (title, desc, tags) if p)
    if len(caption) > CAPTION_LIMIT:
        caption = caption[:CAPTION_LIMIT]
        # Cut at the last whitespace so we don't slice a hashtag in half.
        if " " in caption:
            caption = caption[: caption.rfind(" ")].rstrip()
    return caption


def run(cmd, what):
    print(f"  {what} ...")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        die(f"{what} failed:\n{r.stderr[-1500:]}")


def make_reel(src, out, clip_seconds=0):
    fc = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,gblur=sigma=50[bg2];"
        "[fg]scale=1080:-2[fg2];"
        "[bg2][fg2]overlay=(W-w)/2:(H-h)/2[v]"
    )
    cmd = [
        "ffmpeg", "-y", "-i", src,
        "-filter_complex", fc,
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "copy",
    ]
    if clip_seconds:
        cmd += ["-t", str(clip_seconds)]
    cmd.append(out)
    run(cmd, "Rendering 1080x1920 reel (blurred-pad, faststart)"
        + (f", first {clip_seconds}s only" if clip_seconds else ""))


def make_cover(reel, cover):
    run(
        ["ffmpeg", "-y", "-ss", "1", "-i", reel, "-frames:v", "1", "-q:v", "3", cover],
        "Extracting cover frame",
    )


def probe(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
        capture_output=True, text=True,
    )
    return r.stdout.strip().replace(",", "x")


def main():
    ap = argparse.ArgumentParser(description="Landscape episode -> vertical Reel + IG caption")
    ap.add_argument("--meta", required=True, help="episodes/<slug>/meta.json")
    ap.add_argument("--clip-seconds", type=int, default=0,
                    help="only first N seconds become the Reel (0 = whole video)")
    args = ap.parse_args()

    with open(args.meta) as f:
        meta = json.load(f)
    src = meta.get("file")
    if not src or not os.path.exists(src):
        die(f"Source video not found: {src}")
    ep_dir = os.path.dirname(os.path.abspath(args.meta))
    reel = os.path.join(ep_dir, "reel.mp4")
    cover = os.path.join(ep_dir, "cover.jpg")
    caption_file = os.path.join(ep_dir, "ig-caption.txt")

    print(f"Source: {src} ({os.path.getsize(src)/1e6:.1f} MB, {probe(src)})")
    make_reel(src, reel, clip_seconds=args.clip_seconds)
    make_cover(reel, cover)

    caption = build_caption(meta)
    with open(caption_file, "w") as f:
        f.write(caption + "\n")
    sidecar = {
        "slug": meta.get("slug"),
        "title": meta.get("title"),
        "caption": caption,
        "reel": reel,
        "cover": cover,
        "sourceFile": src,
    }
    ig_meta_path = os.path.join(ep_dir, "ig-meta.json")
    with open(ig_meta_path, "w") as f:
        json.dump(sidecar, f, indent=2)

    print(f"\n✅ Reel:  {reel} ({os.path.getsize(reel)/1e6:.1f} MB, {probe(reel)})")
    print(f"✅ Cover: {cover}")
    print(f"✅ Caption ({len(caption)} chars): {caption_file}")
    print("\nNext: host reel.mp4 + cover.jpg at public https:// URLs, then")
    print(f"  python3 instagram_upload.py --meta {ig_meta_path} --video-url <url> --cover-url <url>")


if __name__ == "__main__":
    main()
