# Faceless YouTube Pipeline

One command turns an episode JSON into a finished, captioned, music-backed 1080p video — and a second command uploads it to YouTube.

```
idea/script (episode JSON)
   -> Edge TTS voiceover (neural, word timings)
   -> visuals: NASA images (space) / Openverse (general) / Pexels video (optional)
   -> ffmpeg: Ken Burns clips + onscreen text + subtitles + ambient music
   -> final.mp4 + thumbnail.jpg + meta.json + upload.txt
   -> YouTube Data API upload
```

## What's installed

| Tool | Status |
|---|---|
| ffmpeg 9.1 (x264, libass, drawtext, gradients) | installed |
| edge-tts 7.4.2 (official Python package) | installed |
| Node + `ws` | installed |
| NASA + Openverse visuals | built in, **no API key needed** |
| Pexels API key | optional (better for non-space topics) |
| YouTube OAuth `client_secret.json` | **needs your Google Cloud setup** |

## Make an episode

1. Write (or ask the AI to write) `data/<slug>.json`:

```json
{
  "slug": "space-facts-01",
  "title": "5 Space Facts That Sound Fake (But Are 100% Real)",
  "thumbnailText": "5 SPACE FACTS THAT SOUND FAKE",
  "description": "Description with #hashtags...",
  "tags": ["space facts", "science"],
  "privacy": "unlisted",
  "visualSource": "auto",
  "voice": "en-US-AndrewNeural",
  "rate": "+6%",
  "segments": [
    {
      "narration": "Sentence(s) the voice will read.",
      "onscreen": "TEXT SHOWN ON VIDEO",
      "keywords": ["stock footage search phrase"]
    }
  ]
}
```

2. Build:

```bash
cd ~/projects/faceless-yt
node build.mjs data/space-facts-01.json
```

Output: `episodes/<slug>/final.mp4`, `thumbnail.jpg`, `meta.json`, `upload.txt` (copy-paste title/description/tags).
Cached stages: TTS and visuals are reused unless the text/source/keywords change (`--force` rebuilds all).

3. Upload:

```bash
python3 upload.py --meta episodes/space-facts-01/meta.json
# optional: --privacy public
```

First run prints a Google authorization URL, catches the redirect on `http://localhost:8765/`, and saves `token.json`.

## Visual sources

No API key required. The pipeline picks visuals in this order:

1. **Pexels** video — only if `pexelsApiKey` is set (best for general topics: money, nature, city, food...)
2. **Openverse** CC images — commercial-use filter, keyless (general fallback)
3. **NASA** images — keyless, public domain (use `"visualSource": "nasa"` for space/science)

`visualSource` can be `auto`, `nasa`, `openverse` or `pexels` — set it globally in `config.json`,
per episode, or per segment with `"source": "openverse"`. NASA search filters out infographics,
posters and text-heavy items; images get a Ken Burns zoom so stills feel like footage.
If everything fails, a gradient placeholder is used.

### Optional: Pexels key

1. Sign up at https://www.pexels.com/api/
2. Copy your API key into `config.json` -> `"pexelsApiKey": "..."`
3. Restart the build; existing cached visuals are reused, use `--force` to refetch.

## Setup: YouTube upload (one time)

1. https://console.cloud.google.com/ -> create a project
2. APIs & Services -> Library -> enable **YouTube Data API v3**
3. OAuth consent screen -> **External** -> add your own Google account as a **test user**
4. Credentials -> Create credentials -> **OAuth client ID** -> type **Desktop app**
5. Add authorized redirect URI: `http://localhost:8765/`
6. Download JSON -> save as `client_secret.json` in this folder
7. Run any upload; approve in the browser (ignore the "unverified app" warning for your own app)

Notes:
- Default quota: 10,000 units/day; one upload costs ~1,600 units -> about 6 uploads/day.
- While the OAuth app is in **Testing** mode, refresh tokens expire after 7 days. Publish the app (OAuth consent screen) to avoid re-authorizing weekly.
- If an upload stays private anyway, request the YouTube API audit or flip it public manually in YouTube Studio.

## Instagram Reels (official API)

Same episode, second audience. `make_reel.py` converts the landscape episode
into a 1080x1920 Reel (blurred-pad, captions intact) + caption, and
`instagram_upload.py` publishes it via Meta's Content Publishing API.
`instagram_inbox.py` handles comment replies/hide and DM replies within
Meta's rules. Full setup + limits: **INSTAGRAM-SETUP.md**.

```bash
python3 make_reel.py --meta episodes/space-facts-01/meta.json
python3 instagram_upload.py --meta episodes/space-facts-01/ig-meta.json \
    --video-url https://.../reel.mp4 --cover-url https://.../cover.jpg [--trial]
python3 instagram_inbox.py list-comments --media-id <id>
```

Needs: Creator/Business Instagram account, a Meta app with the Instagram API
product, a long-lived token in `instagram.json`, and the reel hosted at a
public https URL (Meta fetches it). Mass follow/like/DM bots are deliberately
not included — they violate Meta's spam policy and get accounts banned.

## Config

```json
{
  "pexelsApiKey": "",
  "visualSource": "auto",
  "voice": "en-US-AndrewNeural",
  "rate": "+6%",
  "defaultPrivacy": "unlisted",
  "categoryId": "27",
  "music": true
}
```

- `visualSource`: `auto` | `nasa` | `openverse` | `pexels`
- `categoryId` 27 = Education, 24 = Entertainment, 28 = Science & Technology
- `music: false` disables the generated ambient pad
- Good voices: `en-US-AndrewNeural`, `en-US-BrianNeural`, `en-US-AriaNeural`, `en-GB-RyanNeural`

Switch `defaultPrivacy` to `public` when you're happy with the output. Start with `unlisted` and review.

## Folder layout

```
faceless-yt/
├── build.mjs            # main pipeline
├── upload.py            # YouTube OAuth + resumable upload (stdlib only)
├── make_reel.py         # landscape episode -> 1080x1920 Reel + IG caption
├── instagram_upload.py  # publish Reel via official Meta Instagram API
├── instagram_inbox.py   # comments/DM via official API (reply, hide, send-dm)
├── instagram.example.json  # template -> copy to instagram.json (never commit the real one)
├── INSTAGRAM-SETUP.md   # Meta app + token setup guide, limits
├── config.json
├── lib/
│   ├── tts.py           # edge-tts wrapper (MP3 + word timings)
│   ├── media.mjs        # ffmpeg/ffprobe helpers
│   ├── pexels.mjs       # Pexels video search/download (optional)
│   ├── nasa.mjs         # NASA image search, keyless
│   ├── openverse.mjs    # Openverse CC images, keyless
│   ├── subtitles.mjs    # sentence-aware ASS captions
│   └── music.mjs        # synthesized ambient pad (royalty-free)
├── data/                # episode JSON files
└── episodes/<slug>/     # audio, visuals, clips, subtitles, final.mp4, meta.json, upload.txt
```

## Content policy warning

YouTube's inauthentic-content policy demonetizes mass-produced, repetitive AI content. Keep scripts original, add a real angle/commentary, and vary formats. One good video a week beats ten template clones.

## Troubleshooting

- **TTS 403 / no audio**: `pip install -U edge-tts` (Microsoft changes tokens occasionally; the official package tracks it).
- **Long builds**: keep the app in the foreground; encoding ~90s of 1080p30 takes a few minutes on a phone.
- **Rotation/odd stock clips**: normalized automatically by scale+crop.
