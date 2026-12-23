import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API = { target: "http://127.0.0.1:8000", changeOrigin: true };

/** Trang quản trị mới (PLAN-265). Build ra static/console, FastAPI phục vụ ở /console. */
export default defineConfig({
  plugins: [react()],
  base: "/static/console/",
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  server: {
    port: 5174,
    proxy: { "/api": API, "/login": API, "/logout": API, "/health": API, "/app": API, "/cashback": API },
  },
  build: {
    outDir: path.resolve(__dirname, "../toolsauto/static/console"),
    emptyOutDir: true,
  },
});
