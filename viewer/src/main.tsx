import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Workspace from "./Workspace";
import "@fontsource/marcellus/400.css";

// Keep replay and filter URLs on the games entry point.
if (!new URLSearchParams(location.search).has("search")) {
  history.replaceState(history.state, "", "/games.html" + location.search + location.hash);
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Workspace />
  </StrictMode>,
);
