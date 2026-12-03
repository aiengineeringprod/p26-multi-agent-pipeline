import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const backend = "http://127.0.0.1:8226";
const proxied = ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"];

export default defineConfig({
  plugins: [react()],
  server: { proxy: Object.fromEntries(proxied.map((path) => [path, backend])) },
  preview: { proxy: Object.fromEntries(proxied.map((path) => [path, backend])) },
});
