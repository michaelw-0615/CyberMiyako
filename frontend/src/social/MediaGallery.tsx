import { useState } from "react";
import type { SocialMedia } from "./types";

function secureUrl(value?: string | null) {
  try {
    const url = new URL(value || "");
    return url.protocol === "https:" ? url.href : undefined;
  } catch { return undefined; }
}

export default function MediaGallery({media = [], originalUrl}: {media?: SocialMedia[]; originalUrl: string}) {
  const [failed, setFailed] = useState<string[]>([]);
  const items = media.map((item, i) => ({
    ...item, key: item.media_key || String(i),
    image: secureUrl(item.type === "photo" ? item.url : item.preview_image_url)
  })).filter(item => item.image && !failed.includes(item.key));
  if (!items.length) return null;
  return <div className={`sw-media-grid count-${items.length}`}>
    {items.map(item => <a key={item.key} href={item.type === "photo" ? item.image : secureUrl(originalUrl)} target="_blank" rel="noopener noreferrer">
      <img src={item.image} alt={item.alt_text || "Post attachment"} loading="lazy" onError={() => setFailed(previous => [...previous,item.key])}/>
      {item.type !== "photo" && <span className="sw-media-play">▶</span>}
    </a>)}
  </div>;
}
