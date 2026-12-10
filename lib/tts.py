#!/usr/bin/env python3
"""Synthesize speech with the official edge-tts package.

Writes MP3 + word-boundary timings JSON (offset/duration in ms).
Called by build.mjs.
"""
import argparse
import asyncio
import json
import sys

import edge_tts


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--words-out")
    ap.add_argument("--voice", default="en-US-AndrewNeural")
    ap.add_argument("--rate", default="+8%")
    ap.add_argument("--pitch", default="+0Hz")
    args = ap.parse_args()

    communicate = edge_tts.Communicate(
        args.text, args.voice, rate=args.rate, pitch=args.pitch, boundary="WordBoundary"
    )

    audio = bytearray()
    words = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
        elif chunk["type"] == "WordBoundary":
            words.append(
                {
                    "text": chunk["text"],
                    "offsetMs": chunk["offset"] / 10000,  # 100ns ticks -> ms
                    "durationMs": chunk["duration"] / 10000,
                }
            )

    if not audio:
        sys.exit("No audio received from edge-tts")

    with open(args.out, "wb") as f:
        f.write(audio)
    if args.words_out:
        with open(args.words_out, "w", encoding="utf-8") as f:
            json.dump(words, f, ensure_ascii=False)

    print(json.dumps({"file": args.out, "words": len(words), "bytes": len(audio)}))


if __name__ == "__main__":
    asyncio.run(main())
