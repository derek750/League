/** Riot's map and champion pictures, if they were fetched with `ghostline art`. Otherwise plain shapes are drawn. */
export const slug = (champion: string): string => champion.toLowerCase().replace(/[^a-z0-9]/g, "");
export const portrait = (champion: string): string => `/art/champions/${slug(champion)}.png`;

export const ultimate = (champion: string): string => `/art/ults/${slug(champion)}.png`;

export const item = (name: string): string => `/art/items/${slug(name)}.png`;

/** A scoreboard icon, such as "tower-100" or "gold". */
export const icon = (name: string): string => `/art/icons/${name}.png`;
export const drake = (element: string): string => `/art/drakes/${element}.png`;

const loaded = new Map<string, HTMLImageElement>();

/** The picture once it has loaded, or null until then and if there is none. */
export function picture(url: string, onLoad: () => void): HTMLImageElement | null {
  let image = loaded.get(url);
  if (!image) {
    image = new Image();
    image.onload = onLoad;
    image.src = url;
    loaded.set(url, image);
  }
  return image.complete && image.naturalWidth > 0 ? image : null;
}
