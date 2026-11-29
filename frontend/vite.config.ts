import tailwind from "@tailwindcss/vite";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const target = env.API_PROXY_TARGET || "http://127.0.0.1:8000";
  const proxy = {
    "/api": { target, changeOrigin: true },
    "/ws": { target, changeOrigin: true, ws: true },
  };
  return {
    plugins: [tailwind()],
    server: { proxy },
    preview: { proxy },
  };
});
