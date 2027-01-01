import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Workspace from "./Workspace";
import "@fontsource/marcellus/400.css";

// Keep replay and filter URLs on the games entry point.
if (!new URLSearchParams(location.search).has("search")) {
  history.replaceState(history.state, "", "/games.html" + location.search + location.hash);
}

window.name = "ghostline-search"; // so the games page can come back to this tab

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Workspace />
  </StrictMode>,
);
