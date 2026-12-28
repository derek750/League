import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Both servers stay on this computer, because the match data is licensed.
export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", proxy: { "/api": "http://127.0.0.1:8000", "/art": "http://127.0.0.1:8000" } },
});
