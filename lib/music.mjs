// Synthesizes a soft, royalty-free ambient pad (WAV) — no music licensing issues.
import fs from 'node:fs';

const SR = 44100;

// A minor -> F major -> C major -> G major (warm, uplifting loop)
const CHORDS = [
  { root: 110.0, notes: [220.0, 261.63, 329.63] },
  { root: 87.31, notes: [174.61, 220.0, 261.63] },
  { root: 65.41, notes: [130.81, 164.81, 196.0] },
  { root: 98.0, notes: [196.0, 246.94, 293.66] },
];

export function makePad(durationSec, outPath, { segLen = 8 } = {}) {
  const n = Math.ceil(durationSec * SR);
  const bytes = 44 + n * 4;
  const buf = Buffer.alloc(bytes);

  buf.write('RIFF', 0);
  buf.writeUInt32LE(36 + n * 4, 4);
  buf.write('WAVE', 8);
  buf.write('fmt ', 12);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); // PCM
  buf.writeUInt16LE(2, 22); // stereo
  buf.writeUInt32LE(SR, 24);
  buf.writeUInt32LE(SR * 4, 28);
  buf.writeUInt16LE(4, 32);
  buf.writeUInt16LE(16, 34);
  buf.write('data', 36);
  buf.writeUInt32LE(n * 4, 40);

  const TAU = Math.PI * 2;
  for (let i = 0; i < n; i++) {
    const t = i / SR;
    const idx = Math.floor(t / segLen) % 4;
    const local = t % segLen;
    const chord = CHORDS[idx];

    // soft attack/release so chord changes breathe
    const env = Math.min(local / 1.6, 1, (segLen - local) / 1.6);
    if (env <= 0) continue;

    const lfo = 0.85 + 0.15 * Math.sin(TAU * 0.11 * t);

    let s = 0;
    for (const f of chord.notes) {
      s += Math.sin(TAU * f * t) * 0.1;
      s += Math.sin(TAU * (f * 1.004) * t + 0.5) * 0.08; // slight detune = warmth
    }
    s += Math.sin(TAU * (chord.root / 2) * t) * 0.16; // sub bass

    s *= env * lfo * 0.55;
    s = Math.max(-1, Math.min(1, s));
    const v = Math.round(s * 32767);
    buf.writeInt16LE(v, 44 + i * 4);
    buf.writeInt16LE(v, 46 + i * 4);
  }

  fs.writeFileSync(outPath, buf);
  return outPath;
}
