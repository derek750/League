import { StrictMode, lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/marcellus/400.css";

const params = new URLSearchParams(location.search);
const watch = params.get("watch");
const workspace = () => params.has("viewer") || new URLSearchParams(location.hash.slice(1)).has("game");
// A named Games tab can also receive a moment from the search page.
if (!workspace()) window.addEventListener("hashchange", () => {
  if (workspace()) location.reload();
});

// Keep the search player's stylesheet separate from the analysis workspace.
const Page = lazy(async () => {
  if (watch) return import("./WatchGame");
  if (workspace()) return { default: (await import("./App")).App };
  return { default: (await import("./Dashboard")).Dashboard };
});

createRoot(document.getElementById("root")!).render(
  <StrictMode><Suspense><Page /></Suspense></StrictMode>,
);
