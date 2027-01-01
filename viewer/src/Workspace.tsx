import { Activity, useEffect, useState, type MouseEvent } from "react";
import "@fontsource-variable/geist";
import "./search/search.css";
import { SearchPage } from "./search/SearchPage";
import { Dashboard } from "./Dashboard";
import "./workspace.css";

const gamesPath = "/games.html";
const searchPath = "/?search";
const isLibrary = (url: Location | HTMLAnchorElement) => !new URLSearchParams(url.search).has("search");

/** Keep the drawing and open result alive, but disconnect playback and keyboard
 * effects while browsing the library. Both routes also work on a fresh load. */
export default function Workspace() {
  const [games, setGames] = useState(isLibrary(location));
  const [library, setLibrary] = useState(games ? location.href : gamesPath);
  const [visited, setVisited] = useState(!games);

  useEffect(() => {
    const restore = () => {
      if (isLibrary(location)) setLibrary(location.href);
      else setVisited(true);
      setGames(isLibrary(location));
    };
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, []);

  useEffect(() => {
    document.title = games ? "Ghostline games" : "Ghostline";
  }, [games]);

  function navigate(event: MouseEvent<HTMLAnchorElement>) {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const target = event.currentTarget;
    const next = isLibrary(target);
    if (games === next) return;
    history.pushState(null, "", target.href);
    if (!next) setVisited(true);
    setGames(next);
    window.scrollTo(0, 0);
  }

  return <div className={games ? "workspace library-open" : "workspace"}>
    <header className="workspace-header">
      <a href={library} onClick={navigate}>Ghostline</a>
      <nav aria-label="Main">
        <a href={library} onClick={navigate} aria-current={games ? "page" : undefined}>Games</a>
        <a href={searchPath} onClick={navigate} aria-current={!games ? "page" : undefined}>Search</a>
        <a href="/games.html?viewer">Scenes &amp; analysis</a>
      </nav>
    </header>
    {visited && <Activity mode={games ? "hidden" : "visible"}><SearchPage /></Activity>}
    {games && <Dashboard onLocation={setLibrary} />}
  </div>;
}
