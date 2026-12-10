// Builds a burned-in ASS subtitle file from word-boundary timings.
// Captions never cross sentence boundaries and keep sentence punctuation.
import fs from 'node:fs';

function assTime(ms) {
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  const cs = Math.floor((ms % 1000) / 10);
  const p = (n) => String(n).padStart(2, '0');
  return `${h}:${p(m)}:${p(s)}.${p(cs)}`;
}

function sentenceSplit(text) {
  return text
    .split(/(?<=[.!?…])\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

function sentencePunct(sentence) {
  const m = sentence.match(/[.!?…]+$/);
  return m ? m[0] : '';
}

const MAX_CHARS = 36;
const MAX_DUR = 3400;
const MAX_GAP = 650;

export function buildAss(segmentTimings, outPath, { fontFamily = 'Droid Sans', fontSize = 52 } = {}) {
  const all = [];

  for (const seg of segmentTimings) {
    const words = seg.words || [];
    if (!words.length) continue;

    // Align narration sentences to word boundaries so captions break at
    // sentence ends (word boundaries carry no punctuation).
    const sentences = seg.narration ? sentenceSplit(seg.narration) : [];
    const counts = sentences.map((s) => s.split(/\s+/).filter(Boolean).length);
    const total = counts.reduce((a, b) => a + b, 0);
    const aligned = sentences.length > 0 && total === words.length;

    let si = 0;
    let remaining = aligned ? counts[0] : Infinity;
    let cur = null;

    const flush = () => {
      if (cur) {
        all.push(cur);
        cur = null;
      }
    };

    for (const w of words) {
      const start = seg.offsetMs + w.offsetMs;
      const end = start + Math.max(w.durationMs, 80);

      if (!cur) {
        cur = { start, end, text: w.text };
      } else {
        const tooLong = end - cur.start > MAX_DUR;
        const tooWide = cur.text.length + 1 + w.text.length > MAX_CHARS;
        const gap = start - cur.end > MAX_GAP;
        if (tooLong || tooWide || gap) {
          flush();
          cur = { start, end, text: w.text };
        } else {
          cur.text += ' ' + w.text;
        }
      }
      cur.end = Math.max(cur.end, end);

      if (aligned) {
        remaining -= 1;
        if (remaining <= 0) {
          const punct = sentencePunct(sentences[si] || '');
          if (punct && !/[.!?…]$/.test(cur.text)) cur.text += punct;
          flush();
          si += 1;
          remaining = counts[si] ?? Infinity;
        }
      }
    }
    flush();
  }

  const header = `[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,${fontFamily},${fontSize},&H00FFFFFF,&H000000FF,&H00000000,&H96000000,-1,0,0,0,100,100,1,0,1,3,1,2,90,90,66,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
`;

  const lines = all.map(
    (c) =>
      `Dialogue: 0,${assTime(c.start)},${assTime(c.end)},Default,,0,0,0,,${c.text.replace(/\r?\n/g, ' ')}`
  );

  fs.writeFileSync(outPath, header + lines.join('\n') + '\n');
  return { file: outPath, captions: all.length };
}
