import "./dashboard.css";
import { useEffect, useMemo, useState } from "react";
import { api, type LibraryGame } from "./api";
import { filterGames } from "./catalog";
import { patchName } from "./economy";
import { portrait } from "./map/art";
import { clock } from "./playback";
import { I, Picker } from "./search/bits";

const pageSize = 40;
const dateFormat = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });

const roles = ["top", "jungle", "mid", "bot", "support"];

const orders = [
  { value: "newest", name: "Newest first" }, { value: "oldest", name: "Oldest first" },
  { value: "longest", name: "Longest first" }, { value: "shortest", name: "Shortest first" },
];

function Roles() {
  return <span className="picks">{roles.map((role) =>
    <img key={role} title={role} alt={role} src={`/art/icons/role-${role}-light.svg`} />)}</span>;
}

function Team({ game, side, results, terms }: { game: LibraryGame; side: "blue" | "red"; results: boolean; terms: string[] }) {
  return <span className={`lineup ${side}`}>
    <strong>{game[side]}{results && game.winner_side === side && <b>Win</b>}</strong>
    <span className="picks">
      {game[`${side}_picks`].map(({ player, champion, role }) =>
        <span key={role} className={terms.some((term) => `${player} ${champion}`.toLowerCase().includes(term)) ? "matched" : ""}>
          <span aria-hidden>{champion.slice(0, 2)}</span>
          <img loading="lazy" alt={`${player}, ${champion}`} src={portrait(champion)} onError={(e) => { e.currentTarget.hidden = true; }} />
          <span className="pick-name" aria-hidden>{player} · {champion}</span>
        </span>)}
    </span>
  </span>;
}

export function Dashboard({ onLocation }: { onLocation: (href: string) => void }) {
  const [games, setGames] = useState<LibraryGame[]>([]);
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading");
  const [params] = useState(() => new URLSearchParams(location.search));
  const [query, setQuery] = useState(params.get("q") ?? "");
  const [league, setLeague] = useState(params.get("league") ?? "");
  const [patch, setPatch] = useState(params.get("patch") ?? "");
  const [order, setOrder] = useState(params.get("order") ?? "newest");
  const [results, setResults] = useState(params.has("results"));
  const [limit, setLimit] = useState<number>(() => history.state?.limit ?? pageSize);
  const [demo, setDemo] = useState(false);

  useEffect(() => {
    let live = true;
    Promise.all([api.catalog(), api.health()]).then(([all, health]) => {
      if (!live) return;
      setGames(all);
      setDemo(health.demo);
      // A bookmarked filter may belong to another local game library.
      setLeague((value) => all.some((game) => game.league === value) ? value : "");
      setPatch((value) => all.some((game) => game.patch && patchName(game.patch) === value) ? value : "");
      setStatus("ready");
    }, () => { if (live) setStatus("error"); });
    return () => { live = false; };
  }, []);

  const url = useMemo(() => {
    const url = new URL(location.href);
    for (const [key, value] of Object.entries({ q: query, league, patch, order: order === "newest" ? "" : order, results: results ? "1" : "" })) {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    }
    return url;
  }, [query, league, patch, order, results]);
  useEffect(() => {
    onLocation(url.href);
    if (url.href !== location.href) {
      window.history.replaceState(null, "", url);
      setLimit(pageSize);
    }
  }, [url, onLocation]);

  useEffect(() => {
    if (status === "ready" && history.state?.scroll != null) window.scrollTo(0, history.state.scroll);
  }, [status]);

  const leagues = useMemo(() => Array.from(new Set(games.map((g) => g.league))).sort(), [games]);
  const patches = useMemo(() => Array.from(new Set(games.flatMap((g) => g.patch ? [patchName(g.patch)] : [])))
    .sort((a, b) => b.localeCompare(a, "en", { numeric: true })), [games]);
  const found = useMemo(() => filterGames(games, query, league, patch, order), [games, query, league, patch, order]);

  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  const watchParams = Object.fromEntries(url.searchParams);
  const remember = () => history.replaceState({ scroll: window.scrollY, limit }, "", location.href);
  return <div className="catalog">
    <main>
      <div className="catalog-title">
        <h1>Games</h1>
        <span role="status">{status === "loading" ? "Loading games…" : status === "error" ? "Couldn’t load games." : (found.length === games.length ? games.length : `${found.length} of ${games.length}`)}</span>
        {demo && <span>Demo</span>}
        <label><input type="checkbox" role="switch" checked={results} onChange={(e) => setResults(e.target.checked)} /> Show winners</label>
      </div>
      <div className="filters">
        <label>{I.find}<input type="search" aria-label="Find a game" placeholder="Team, player, champion or event" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
        <Picker label="League" chosen={leagues.indexOf(league) + 1} onChoose={setLeague}
          options={[{ value: "", name: "All leagues" }, ...leagues.map((value) => ({ value, name: value }))]} />
        <Picker label="Patch" chosen={patches.indexOf(patch) + 1} onChoose={setPatch}
          options={[{ value: "", name: "All patches" }, ...patches.map((value) => ({ value, name: `Patch ${value}` }))]} />
        <Picker label="Sort games" chosen={Math.max(0, orders.findIndex((o) => o.value === order))} options={orders} onChoose={setOrder} />
      </div>
      {status === "error" && <button onClick={() => location.reload()}>Retry</button>}
      {status === "ready" && !found.length && <div className="no-games">{games.length ? <>No matching games.
        <button onClick={() => { setQuery(""); setLeague(""); setPatch(""); }}>Clear filters</button></> : "No games available."}</div>}
      {found.length > 0 && <div className="match-columns" aria-hidden>
        <span>League</span><Roles />{I.clock}<Roles /><span>Patch</span>
      </div>}
      <ol>
        {found.slice(0, limit).map((game) => <li key={game.id}>
          <a className="match" onClick={remember} href={`?${new URLSearchParams({ ...watchParams, watch: game.id })}`}>
            <span className="competition" title={game.event}><strong>{game.league}</strong><time dateTime={game.date}>{dateFormat.format(new Date(game.date))}</time></span>
            <Team game={game} side="blue" terms={terms} results={results} />
            <span className="match-clock"><span>Game {game.game_number}</span><time>{clock(game.duration_s)}</time></span>
            <Team game={game} side="red" terms={terms} results={results} />
            <span className="version">{game.patch && <><span>Patch </span>{patchName(game.patch)}</>}</span>
            <span className="watch-game" aria-label="Watch replay">{I.play}</span>
          </a>
        </li>)}
      </ol>
      {found.length > limit && <button className="more" onClick={() => setLimit(limit + pageSize)}>Show more</button>}
    </main>
  </div>;
}
