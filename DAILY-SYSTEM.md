# FactBlast — DAILY PRODUCTION SYSTEM

Every run (morning + evening Dhaka time) must produce **1 video**. Together: 2/day, matching the owner's "1 to 2 videos daily" rule. Every video must be **5:00+ minutes** (target 5:30–6:30).

## Project
Root: `/data/user/0/ai.antigem/files/home/projects/faceless-yt` — run all commands there.

## Workflow for each run
1. Read this file + `published-log.json`. **Daily cap check first:** count entries whose `date` is today (Asia/Dhaka). If already **2 published today, STOP** — report "daily target met" and produce nothing (this prevents extra videos on setup/manual days). Otherwise pick the FIRST topic in the rotation below that is **not** in published-log.json (by slug pattern). Never repeat a topic.
2. Write an original script `data/episode-<slug>.json`:
   - American English, facts niche, channel = FactBlast
   - **1050–1150 narration words total** (≈195 wpm → 5:30–6:00 + gaps). Verify word count with a quick script BEFORE building. If <1000 words, add facts/segments.
   - Structure: hook segment, 10 facts (each ~80–90 words: claim → explanation → twist/example), mid sticky line, outro with real question CTA + subscribe
   - slug `topic-02`, `topic-03`, … numbering continues from published-log
   - title: number + topic + "That Sound Fake (But Are 100% Real)" pattern, varied wording; thumbnailText short caps; SEO description with chapters (compute from segment word counts ÷ ~3.3 words/sec, cumulative) + question CTA + 3-5 hashtags; 15-20 tags
   - privacy: `"public"` in the episode JSON for daily videos
   - voice `en-US-AndrewNeural`, rate `+6%`
   - visuals: NASA for space/ocean-science queries, Openverse for animals/geography/everyday. Keywords must be specific nouns (e.g. "octopus underwater"), never generic. Per-segment `"source"` when needed.
   - Facts must be accurate/evergreen — avoid fast-changing visitor counts, "more people than X" claims that expire, and unverifiable superlatives. Prefer NOAA/NASA-style established science.
3. Build: `node build.mjs data/episode-<slug>.json` (can take 10-20 min on phone; run in background, do not block other work). `--force` only if a visual is wrong.
4. QA before upload:
   - `ffprobe` duration **>= 300s** (goal 330-390s). If <300, lengthen script and rebuild affected segments (TTS cache reuses unchanged segments).
   - Extract 1 frame per ~5th segment; visually check: relevant image (not infographic/poster), onscreen text readable, subtitles present. Fix bad keyword → delete that segment's visual cache files → rebuild.
   - Audio: volumedetect max roughly -3 to -6 dB.
5. Upload + thumbnail + log in ONE command: `python3 publish.py --meta episodes/<slug>/meta.json` (privacy comes from episode JSON, default public for daily videos). publish.py sets the custom thumbnail via API and appends `published-log.json` with the Dhaka date. Before publishing, fix chapter timestamps in meta.json from the exact clip durations (ffprobe episodes/<slug>/clips/*.mp4) if estimates are off by >5s.
6. Update global memory `~/.antigem/memory/global/faceless-yt.md` status line (publish.py already appended published-log.json — do not append twice).
7. Report to user: video link(s), duration, next run topic. Keep report short (Roman Bangla).

## Failure rules
- Token expired (Testing-mode apps: refresh dies 7 days after approval): STOP, tell user to re-approve (run `python3 upload.py --meta episodes/<slug>/meta.json` to get fresh link). Never loop retrying.
- Build/upload fails twice on same step: report exact error, keep files, move on next run. Never upload a <5:00 video to fill quota.
- Quota: videos.insert = 1600 units, 2/day is fine under 10,000/day.

## Topic rotation (American-audience, evergreen, search-friendly)
1. space-facts-01 — DONE (60s test video, unlisted, px3jEov578U)
2. ocean-facts — 10 Ocean Facts That Sound Fake
3. animal-facts — 10 Animal Facts That Sound Made Up
4. us-geography — 10 US Geography Facts Most Americans Don't Know
5. human-body — 10 Human Body Facts That Sound Fake
6. earth-facts — 10 Earth Facts That Sound Fake
7. weather-facts — 10 Weather Facts That Sound Fake
8. volcano-facts — 10 Volcano & Earthquake Facts
9. food-facts — 10 Food Facts That Sound Fake
10. history-facts — 10 History Facts Americans Get Wrong
11. plant-facts — 10 Plant Facts That Sound Fake
12. money-facts — 10 Money Facts That Sound Fake
13. deep-sea — Deep Sea Facts (part 2 angles)
14. dinosaur-facts — 10 Dinosaur Facts That Sound Fake
15. brain-facts — 10 Brain Facts That Sound Fake
16. desert-facts — 10 Desert Facts
17. river-lake-facts — Rivers & Lakes That Break Records
18. insect-facts — 10 Insect Facts That Sound Fake
19. antarctica-facts — Antarctica Facts
20. moon-facts — 10 Moon Facts That Sound Fake
21. usa-states — 10 Facts About US States Nobody Believes
22. sound-light-facts — Sound & Light Facts
23. space-mysteries — Space Mysteries Explained
24. ocean-animals — Ocean Animal Facts
25. winter-snow-facts — Winter & Snow Facts
26. mountains-facts — Mountain Facts That Sound Fake
27. islands-facts — Island Facts
28. night-sky-facts — Night Sky Facts
29. earth-record-facts — Earth Records That Break Physics
30. gems-minerals-facts — Gemstone & Mineral Facts

After the list, invent new evergreen angles (never repeat a published slug/topic), keep the pattern: 10 facts, 5:30+, accurate.
