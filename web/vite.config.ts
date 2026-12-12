import path from "node:path";
import { phoneServer } from "./phoneServer";
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Adresa serverului Grefier: VITE_GREFIER_URL (implicit http://127.0.0.1:8701).
export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, process.cwd()).VITE_GREFIER_URL || "http://127.0.0.1:8701";
  return {
    plugins: [react(), tailwindcss(), phoneServer()],
    resolve: { alias: { "@": path.resolve(__dirname, "src") } },
    server: {
      port: 5173, strictPort: true,
      proxy: { "/api/": target, "/media/": target, "^/ws(\\?|$)": { target, ws: true } },
    },
  };
});
