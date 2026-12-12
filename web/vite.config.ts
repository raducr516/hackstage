import path from "node:path";
import { phoneServer } from "./phoneServer";
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Adresa serverului Greffier: VITE_GREFFIER_URL (implicit http://127.0.0.1:8701).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd());
  const target = env.VITE_GREFFIER_URL || env.VITE_GREFIER_URL || "http://127.0.0.1:8701";
  return {
    define: { "import.meta.env.VITE_GREFFIER_URL": JSON.stringify(target) },
    plugins: [react(), tailwindcss(), phoneServer()],
    resolve: { alias: { "@": path.resolve(__dirname, "src") } },
    server: {
      port: 5173, strictPort: true,
      proxy: { "/api/": target, "/media/": target, "^/ws(\\?|$)": { target, ws: true } },
    },
  };
});
