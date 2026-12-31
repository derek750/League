/** Which of Riot's pictures are here. Without them, a plain map and letters are drawn. */
import { createContext, useContext, useEffect, useState } from "react";

export type Art = { icons: boolean; map: "render" | "riot" | "plain" };
export const RENDER = "/art/rift.webp"; // a sharper map a developer can make. Most computers only have Riot's own

const Context = createContext<Art>({ icons: false, map: "plain" });
export const ArtProvider = Context.Provider;
export const useArt = (): Art => useContext(Context);

/** Looks for the sharper map once the server says there are pictures at all. */
export function useFoundArt(pictures: boolean | undefined): Art {
  const [render, setRender] = useState(false);
  useEffect(() => {
    if (!pictures) return;
    const probe = new Image();
    probe.onload = () => setRender(true);
    probe.src = "/art/rift_small.webp";
  }, [pictures]);
  return { icons: !!pictures, map: render ? "render" : pictures ? "riot" : "plain" };
}
