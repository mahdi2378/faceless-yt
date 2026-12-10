import fs from 'node:fs';

// NASA Image and Video Library — public domain, no API key.
// Images only (videos often contain baked-in titles/text that clash with
// our overlays). Infographic-ish items are filtered out.
const SEARCH = 'https://images-api.nasa.gov/search';
const MAX_BYTES = 45 * 1024 * 1024;

const BAD_TEXT =
  /infographic|poster|chart|diagram|fact sheet|hangout|calendar|wallpaper|logo|icon|booklet|brochure|different types|word cloud|typography/i;

const VARIANTS = ['~large.jpg', '~orig.jpg', '~medium.jpg', '~small.jpg'];

function isBad(itemData) {
  const text = `${itemData.title || ''} ${itemData.description || ''}`;
  return BAD_TEXT.test(text);
}

export async function fetchNasaVisual(query, basePath) {
  try {
    const url = `${SEARCH}?q=${encodeURIComponent(query)}&media_type=image`;
    const res = await fetch(url, { headers: { 'User-Agent': 'faceless-yt/1.0' } });
    if (!res.ok) {
      console.warn(`  nasa HTTP ${res.status} for "${query}"`);
      return null;
    }
    const data = await res.json();
    const items = (data.collection && data.collection.items) || [];

    for (const item of items.slice(0, 20)) {
      if (!item.href || !item.data || !item.data[0]) continue;
      if (isBad(item.data[0])) continue;

      let collection;
      try {
        const r = await fetch(encodeURI(item.href));
        if (!r.ok) continue;
        collection = await r.json();
      } catch {
        continue;
      }
      if (!Array.isArray(collection)) continue;

      for (const suffix of VARIANTS) {
        const asset = collection.find((u) => u.toLowerCase().endsWith(suffix));
        if (!asset) continue;

        try {
          const head = await fetch(encodeURI(asset), { method: 'HEAD' });
          const len = Number(head.headers.get('content-length') || 0);
          if (len > MAX_BYTES) continue;
        } catch {
          /* HEAD unsupported — try download anyway */
        }

        try {
          const a = await fetch(encodeURI(asset));
          if (!a.ok) continue;
          const buf = Buffer.from(await a.arrayBuffer());
          if (buf.length < 60 * 1024 || buf.length > MAX_BYTES) continue;
          const file = `${basePath}.jpg`;
          fs.writeFileSync(file, buf);
          return {
            type: 'image',
            file,
            credit: 'NASA',
            title: item.data[0].title || '',
          };
        } catch {
          continue;
        }
      }
    }
  } catch (e) {
    console.warn(`  nasa error for "${query}": ${e.message}`);
  }
  return null;
}
