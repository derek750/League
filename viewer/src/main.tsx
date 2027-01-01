import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import Workspace from "./Workspace";
import "@fontsource/marcellus/400.css";

window.name = "ghostline-search"; // so the games page can come back to this tab

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Workspace />
  </StrictMode>,
);
