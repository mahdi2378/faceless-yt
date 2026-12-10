import fs from 'node:fs';

// Openverse — CC-licensed images, commercial-use filter, no API key needed.
// Returns { type: 'image', file } or null.
export async function fetchOpenverseImage(query, basePath) {
  try {
    const params = new URLSearchParams({
      q: query,
      license_type: 'commercial',
      size: 'large',
      page_size: '20',
      mature: 'false',
    });
    const res = await fetch(`https://api.openverse.org/v1/images/?${params}`, {
      headers: { 'User-Agent': 'faceless-yt/1.0' },
    });
    if (!res.ok) {
      console.warn(`  openverse HTTP ${res.status} for "${query}"`);
      return null;
    }
    const data = await res.json();
    const results = (data.results || []).filter((r) => r.url);

    // Openverse returns results relevance-ranked. Keep that order — sorting
    // by pixel area picks huge but irrelevant photos (learned the hard way).
    const passes = [
      results.filter((r) => (r.width || 0) >= 800),
      results,
    ];
    for (const pass of passes) {
      for (const r of pass) {
      try {
        const img = await fetch(r.url, { headers: { 'User-Agent': 'faceless-yt/1.0' } });
        if (!img.ok) continue;
        const buf = Buffer.from(await img.arrayBuffer());
        if (buf.length < 40 * 1024) continue;
        const file = `${basePath}.jpg`;
        fs.writeFileSync(file, buf);
        return { type: 'image', file, credit: 'Openverse' };
      } catch {
        continue;
      }
      }
    }
  } catch (e) {
    console.warn(`  openverse error for "${query}": ${e.message}`);
  }
  return null;
}
