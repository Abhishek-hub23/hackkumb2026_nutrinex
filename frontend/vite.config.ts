/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// Point the dev proxy somewhere else with NUTRINEX_BACKEND=http://localhost:8001
const backend = process.env.NUTRINEX_BACKEND ?? "http://localhost:8000";
const proxy = {
  "/api": { target: backend, changeOrigin: true, rewrite: (p: string) => p.replace(/^\/api/, "") },
};

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      strategies: "injectManifest",
      srcDir: "src",
      filename: "sw.ts",
      registerType: "autoUpdate",
      injectRegister: false,
      devOptions: { enabled: true, type: "module" },
      manifest: {
        name: "NutriNex",
        short_name: "NutriNex",
        description: "Understand your results and keep your routine.",
        start_url: "/",
        display: "standalone",
        background_color: "#ffffff",
        theme_color: "#ffffff",
        icons: [{ src: "/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" }],
      },
    }),
  ],
  // Bundled up front so the service worker loads on the first visit in development.
  optimizeDeps: { include: ["workbox-core", "workbox-precaching", "workbox-routing"] },
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
