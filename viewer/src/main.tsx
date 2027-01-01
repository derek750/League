import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { SearchPage } from "./search/SearchPage";
import "@fontsource/marcellus/400.css";
import "./search/search.css";

window.name = "ghostline-search"; // so the games page can come back to this tab

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SearchPage />
  </StrictMode>,
);
