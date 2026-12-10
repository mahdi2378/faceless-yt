#!/usr/bin/env node
// One command: episode JSON -> finished faceless YouTube video.
//   node build.mjs data/episode-space.json [--force]
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { fetchStockVideo } from './lib/pexels.mjs';
import { fetchNasaVisual } from './lib/nasa.mjs';
import { fetchOpenverseImage } from './lib/openverse.mjs';
import { ff, probeDuration, run } from './lib/media.mjs';
import { makePad } from './lib/music.mjs';
import { buildAss } from './lib/subtitles.mjs';

const ROOT = path.dirname(fileURLToPath(import.meta.url));
process.chdir(ROOT);

const args = process.argv.slice(2);
const force = args.includes('--force');
const episodeFile = args.find((a) => !a.startsWith('--')) || 'data/episode.json';

const GAP = 0.45; // pause between segments (s)
const TAIL = 0.6; // hold after last word (s)
const FONT_BOLD = ['/system/fonts/DroidSans-Bold.ttf', '/system/fonts/Roboto-Regular.ttf'].find((f) =>
  fs.existsSync(f)
);
const FONT_FAMILY = FONT_BOLD && FONT_BOLD.includes('DroidSans') ? 'Droid Sans' : 'Roboto';

const PALETTE = [
  ['0x0b1026', '0x1b2a5b'],
  ['0x1a0b2e', '0x3d1e6d'],
  ['0x021b1a', '0x0b4f4a'],
  ['0x2b0a0a', '0x6b1d3a'],
  ['0x0a1a2e', '0x1e4f6d'],
  ['0x1f1400', '0x5b3a0b'],
];

const config = JSON.parse(fs.readFileSync('config.json', 'utf8'));
const ep = JSON.parse(fs.readFileSync(episodeFile, 'utf8'));
if (!Array.isArray(ep.segments) || !ep.segments.length) throw new Error('episode.segments missing');

const slug = (ep.slug || path.basename(episodeFile, '.json')).replace(/[^a-z0-9-_]/gi, '-');
const dir = path.join('episodes', slug);
const audioDir = path.join(dir, 'audio');
const visualDir = path.join(dir, 'visual');
const clipDir = path.join(dir, 'clips');
for (const d of [dir, audioDir, visualDir, clipDir]) fs.mkdirSync(d, { recursive: true });

const voice = ep.voice || config.voice || 'en-US-AndrewNeural';
const rate = ep.rate || config.rate || '+8%';
const pad2 = (n) => String(n).padStart(2, '0');
const log = (s) => console.log(s);

async function mapLimit(items, limit, fn) {
  const out = new Array(items.length);
  let next = 0;
  async function worker() {
    while (next < items.length) {
      const i = next++;
      out[i] = await fn(items[i], i);
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker));
  return out;
}

function wrap(text, maxChars) {
  const words = text.split(/\s+/);
  const lines = [];
  let cur = '';
  for (const w of words) {
    if (!cur) cur = w;
    else if ((cur + ' ' + w).length <= maxChars) cur += ' ' + w;
    else { lines.push(cur); cur = w; }
  }
  if (cur) lines.push(cur);
  return lines.join('\n');
}

async function getVoice(i, seg) {
  const base = `seg-${pad2(i + 1)}`;
  const mp3 = path.join(audioDir, base + '.mp3');
  const meta = path.join(audioDir, base + '.json');
  let cached = null;
  if (!force && fs.existsSync(mp3) && fs.existsSync(meta)) {
    try { cached = JSON.parse(fs.readFileSync(meta, 'utf8')); } catch {}
  }
  if (cached && cached.narration === seg.narration && cached.voice === voice && cached.rate === rate) {
    log(`  [${i + 1}/${ep.segments.length}] voice: cached`);
    return { file: mp3, words: cached.words };
  }
  log(`  [${i + 1}/${ep.segments.length}] voice: synthesizing...`);
  const wordsTmp = meta + '.tmp';
  await run('python3', [
    path.join(ROOT, 'lib/tts.py'),
    '--text', seg.narration,
    '--out', mp3,
    '--words-out', wordsTmp,
    '--voice', voice,
    '--rate', rate,
  ]);
  const words = JSON.parse(fs.readFileSync(wordsTmp, 'utf8'));
  fs.rmSync(wordsTmp, { force: true });
  fs.writeFileSync(meta, JSON.stringify({ narration: seg.narration, voice, rate, words }));
  return { file: mp3, words };
}

async function getVisual(i, seg) {
  const base = `seg-${pad2(i + 1)}`;
  const metaPath = path.join(visualDir, base + '.json');
  const pref = seg.source || ep.visualSource || config.visualSource || 'auto';
  const query = (seg.keywords || []).join(' ');
  const key = `${pref}|${query}`;
  const tag = `[${i + 1}/${ep.segments.length}]`;

  let cached = null;
  if (!force && fs.existsSync(metaPath)) {
    try { cached = JSON.parse(fs.readFileSync(metaPath, 'utf8')); } catch {}
  }
  if (cached && cached.key === key && cached.file) {
    const f = path.join(visualDir, cached.file);
    if (fs.existsSync(f)) return { type: cached.type, file: f };
  }

  const dest = path.join(visualDir, base);

  async function fromPexels() {
    if (!config.pexelsApiKey) return null;
    const got = await fetchStockVideo(query, dest + '.mp4', config.pexelsApiKey);
    return got ? { type: 'video', file: got, credit: 'Pexels' } : null;
  }

  let res = null;
  if (pref === 'pexels') {
    log(`  ${tag} visual: pexels "${query}"`);
    res = await fromPexels();
  } else if (pref === 'nasa') {
    log(`  ${tag} visual: NASA "${query}"`);
    res = await fetchNasaVisual(query, dest);
    if (!res) {
      log(`  ${tag} visual: Openverse fallback`);
      res = await fetchOpenverseImage(query, dest);
    }
  } else if (pref === 'openverse') {
    log(`  ${tag} visual: Openverse "${query}"`);
    res = await fetchOpenverseImage(query, dest);
  } else {
    if (config.pexelsApiKey) res = await fromPexels();
    if (!res) {
      log(`  ${tag} visual: Openverse "${query}"`);
      res = await fetchOpenverseImage(query, dest);
    }
  }

  if (res) {
    fs.writeFileSync(
      metaPath,
      JSON.stringify({ key, type: res.type, file: path.basename(res.file), credit: res.credit || '' })
    );
    return res;
  }

  log(`  ${tag} visual: gradient fallback`);
  const [c0, c1] = PALETTE[i % PALETTE.length];
  const png = dest + '.png';
  try {
    await ff([
      '-f', 'lavfi',
      '-i', `gradients=s=1920x1080:c0=${c0}:c1=${c1}:x0=0:y0=0:x1=1920:y1=1080:duration=2`,
      '-frames:v', '1', png,
    ]);
  } catch {
    await ff(['-f', 'lavfi', '-i', `color=c=${c0}:s=1920x1080`, '-frames:v', '1', png]);
  }
  fs.writeFileSync(metaPath, JSON.stringify({ key, type: 'image', file: path.basename(png) }));
  return { type: 'image', file: png };
}

async function buildClip(i, visual, dur, onscreen) {
  const base = `seg-${pad2(i + 1)}`;
  const clip = path.join(clipDir, base + '.mp4');
  const txt = path.join(clipDir, base + '.txt');
  const text = wrap((onscreen || '').toUpperCase(), 24);
  // drawtext expands %... sequences; escape literal percent signs in textfile
  const fileText = text.replace(/%/g, '\\%');
  const prevTxt = fs.existsSync(txt) ? fs.readFileSync(txt, 'utf8') : null;
  fs.writeFileSync(txt, fileText);

  // Clip cache: reuse when text unchanged, visual not newer than clip, duration matches.
  if (!force && prevTxt === fileText && fs.existsSync(clip)) {
    try {
      const hitDur = await probeDuration(clip);
      if (Math.abs(hitDur - dur) < 1 && fs.statSync(clip).mtimeMs > fs.statSync(visual.file).mtimeMs) {
        log(`  clip ${i + 1}: cached`);
        return clip;
      }
    } catch {}
  }

  const longest = Math.max(...text.split('\n').map((l) => l.length));
  const fontSize = longest <= 14 ? 74 : longest <= 19 ? 64 : longest <= 24 ? 56 : 48;
  const alpha = `min(1\\,t/0.35)*min(1\\,max(0\\,(${(dur - 0.15).toFixed(2)}-t)/0.35))`;
  const drawtextFilter =
    `drawtext=fontfile=${FONT_BOLD}:textfile=${txt}:fontsize=${fontSize}:fontcolor=white` +
    `:borderw=2:bordercolor=black@0.75:box=1:boxcolor=black@0.35:boxborderw=22` +
    `:x=(w-text_w)/2:y=150:alpha='${alpha}'`;

  const frames = Math.max(30, Math.round(dur * 30));
  const visualFilters =
    visual.type === 'image'
      ? [
          'scale=2560:1440:force_original_aspect_ratio=increase',
          'crop=2560:1440',
          `zoompan=z='min(zoom+${(0.22 / frames).toFixed(6)},1.25)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=${frames}:s=1920x1080:fps=30`,
        ]
      : [
          'scale=1920:1080:force_original_aspect_ratio=increase',
          'crop=1920:1080',
          'setsar=1',
          'fps=30',
        ];
  const vf = [...visualFilters, drawtextFilter].join(',');

  const input =
    visual.type === 'video'
      ? ['-stream_loop', '-1', '-i', visual.file, '-t', dur.toFixed(3)]
      : ['-i', visual.file];
  const outputCap = visual.type === 'image' ? ['-frames:v', String(frames)] : [];

  log(`  clip ${i + 1}: ${visual.type} -> ${dur.toFixed(1)}s`);
  await ff([
    ...input,
    '-vf', vf,
    ...outputCap,
    '-an',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21',
    '-pix_fmt', 'yuv420p', '-r', '30',
    clip,
  ]);
  return clip;
}

async function makeSilence(tag, seconds, out) {
  await ff([
    '-f', 'lavfi', '-i', 'anullsrc=r=24000:cl=mono',
    '-t', seconds.toFixed(3),
    '-c:a', 'libmp3lame', '-b:a', '48k', '-ar', '24000', '-ac', '1',
    out,
  ]);
  return out;
}

// ---------------------------------------------------------------- pipeline
log(`\n=== Building "${ep.title || slug}" (${ep.segments.length} segments) ===`);

log('1/6 Voiceover');
const voices = await mapLimit(ep.segments, 3, (seg, i) => getVoice(i, seg));
const audioDurs = [];
for (const v of voices) audioDurs.push(await probeDuration(v.file));

log('2/6 Visuals');
const visuals = [];
for (let i = 0; i < ep.segments.length; i++) {
  visuals.push(await getVisual(i, ep.segments[i]));
}

log('3/6 Video segments');
const clipDurs = ep.segments.map((_, i) => audioDurs[i] + (i < ep.segments.length - 1 ? GAP : TAIL));
const clips = [];
for (let i = 0; i < ep.segments.length; i++) {
  clips.push(await buildClip(i, visuals[i], clipDurs[i], ep.segments[i].onscreen));
}

const clipList = path.join(clipDir, 'list.txt');
fs.writeFileSync(clipList, clips.map((c) => `file '${path.resolve(c)}'`).join('\n') + '\n');
const videoTrack = path.join(dir, 'video.mp4');
try {
  await ff(['-f', 'concat', '-safe', '0', '-i', clipList, '-c', 'copy', videoTrack]);
} catch {
  log('  concat copy failed, re-encoding...');
  await ff(['-f', 'concat', '-safe', '0', '-i', clipList,
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p', '-r', '30', videoTrack]);
}

log('4/6 Voice track');
const silGap = path.join(dir, 'silence-gap.mp3');
const silTail = path.join(dir, 'silence-tail.mp3');
await makeSilence('gap', GAP, silGap);
await makeSilence('tail', TAIL, silTail);

const voiceList = path.join(dir, 'voice-list.txt');
const parts = [];
for (let i = 0; i < voices.length; i++) {
  parts.push(voices[i].file);
  parts.push(i < voices.length - 1 ? silGap : silTail);
}
fs.writeFileSync(voiceList, parts.map((p) => `file '${path.resolve(p)}'`).join('\n') + '\n');
const voiceTrack = path.join(dir, 'voice.mp3');
await ff(['-f', 'concat', '-safe', '0', '-i', voiceList, '-c', 'copy', voiceTrack]);
const totalDur = await probeDuration(voiceTrack);

log('5/6 Subtitles + music');
let offsetMs = 0;
const timings = [];
for (let i = 0; i < voices.length; i++) {
  timings.push({ words: voices[i].words, offsetMs, narration: ep.segments[i].narration });
  offsetMs += (audioDurs[i] + (i < voices.length - 1 ? GAP : TAIL)) * 1000;
}
const assFile = path.join(dir, 'subtitles.ass');
const sub = buildAss(timings, assFile, { fontFamily: FONT_FAMILY });
const padWav = path.join(dir, 'pad.wav');
makePad(totalDur + 0.5, padWav);

log('6/6 Final render + thumbnail');
const useMusic = config.music !== false && ep.music !== false;
const final = path.join(dir, 'final.mp4');
const relAss = path.relative(ROOT, assFile);
const musicInputs = useMusic ? ['-i', padWav] : [];
const filter = useMusic
  ? `[2:a]volume=0.32[mus];[1:a][mus]amix=inputs=2:duration=first:normalize=0[a];` +
    `[0:v]subtitles=${relAss}:fontsdir=/system/fonts[v]`
  : `[1:a]anull[a];[0:v]subtitles=${relAss}:fontsdir=/system/fonts[v]`;
await ff([
  '-i', videoTrack, '-i', voiceTrack, ...musicInputs,
  '-filter_complex', filter,
  '-map', '[v]', '-map', '[a]',
  '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p',
  '-c:a', 'aac', '-b:a', '160k',
  '-movflags', '+faststart', '-shortest',
  final,
]);

let thumbnail = null;
try {
  const thumbTxt = path.join(dir, 'thumb.txt');
  fs.writeFileSync(thumbTxt, wrap((ep.thumbnailText || ep.title || slug).toUpperCase(), 18).replace(/%/g, '\\%'));
  thumbnail = path.join(dir, 'thumbnail.jpg');
  const v0 = visuals[0];
  const thumbInput = v0.type === 'video' ? ['-ss', '1', '-i', v0.file] : ['-i', v0.file];
  await ff([
    ...thumbInput, '-frames:v', '1',
    '-vf',
    `scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,` +
      `eq=brightness=-0.2:saturation=1.05,` +
      `drawtext=fontfile=${FONT_BOLD}:textfile=${thumbTxt}:fontsize=68:fontcolor=white` +
      `:borderw=3:bordercolor=black@0.9:x=(w-text_w)/2:y=h-260:line_spacing=10`,
    '-q:v', '3', thumbnail,
  ]);
} catch (e) {
  log('  thumbnail failed (skipped): ' + e.message);
}

const meta = {
  slug,
  file: path.resolve(final),
  thumbnail: thumbnail ? path.resolve(thumbnail) : null,
  title: ep.title || slug,
  description: ep.description || '',
  tags: ep.tags || [],
  privacy: ep.privacy || config.defaultPrivacy || 'unlisted',
  categoryId: config.categoryId || '27',
  duration: Math.round(totalDur),
};
fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify(meta, null, 2));
const uploadTxt = path.join(dir, 'upload.txt');
fs.writeFileSync(
  uploadTxt,
  `TITLE:\n${meta.title}\n\nDESCRIPTION:\n${meta.description}\n\nTAGS:\n${meta.tags.join(', ')}\n\nPRIVACY:\n${meta.privacy}\n`
);

log(`\nDone: ${path.resolve(final)}`);
log(`Duration: ${Math.floor(totalDur / 60)}m ${Math.round(totalDur % 60)}s | Captions: ${sub.captions}`);
log(`Meta: ${path.resolve(path.join(dir, 'meta.json'))}`);
log(`Upload: python3 upload.py --video "${path.resolve(final)}" --meta "${path.resolve(path.join(dir, 'meta.json'))}"`);
