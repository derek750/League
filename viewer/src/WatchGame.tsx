import { useEffect, useState } from "react";
import { api, type Health } from "./api";
import "./search/search.css";
import { ArtProvider, useFoundArt } from "./search/art";
import { ReplayViewer } from "./search/ReplayViewer";

export default function WatchGame() {
  const [health, setHealth] = useState<Health | null>(null);
  const art = useFoundArt(health?.art);
  useEffect(() => { api.health().then(setHealth, () => setHealth(null)); }, []);
  const params = new URLSearchParams(location.search);
  const id = params.get("watch")!;
  const close = () => {
    params.delete("watch");
    const dashboard = new URL(location.href);
    dashboard.search = params.toString();
    if (document.referrer === dashboard.href) history.back();
    else location.replace(dashboard);
  };
  return <ArtProvider value={art}>
    <ReplayViewer gameId={id} art={health?.art ?? false} initial={{ t: 0, playing: false }} close={close} />
  </ArtProvider>;
}
