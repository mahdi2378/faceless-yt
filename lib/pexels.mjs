import fs from 'node:fs';

// Download the best-fit landscape stock video for a query.
// Returns the local path, or null when no key / no result (caller falls back).
export async function fetchStockVideo(query, dest, apiKey) {
  if (!apiKey) return null;
  try {
    const url =
      'https://api.pexels.com/videos/search?' +
      new URLSearchParams({
        query,
        orientation: 'landscape',
        size: 'medium',
        per_page: '10',
      });

    const res = await fetch(url, { headers: { Authorization: apiKey } });
    if (!res.ok) {
      console.warn(`  pexels HTTP ${res.status} for "${query}"`);
      return null;
    }
    const data = await res.json();

    for (const video of data.videos || []) {
      const files = (video.video_files || []).filter(
        (f) => f.file_type === 'video/mp4' && f.link
      );
      if (!files.length) continue;

      const hd = files.filter((f) => f.width >= 1920).sort((a, b) => a.width - b.width)[0];
      const md = files.filter((f) => f.width >= 1280).sort((a, b) => b.width - a.width)[0];
      const any = [...files].sort((a, b) => b.width - a.width)[0];
      const pick = hd || md || any;
      if (!pick) continue;

      const vid = await fetch(pick.link);
      if (!vid.ok) continue;
      const buf = Buffer.from(await vid.arrayBuffer());
      if (buf.length < 120 * 1024) continue;

      fs.writeFileSync(dest, buf);
      return dest;
    }
  } catch (e) {
    console.warn(`  pexels error for "${query}": ${e.message}`);
  }
  return null;
}
