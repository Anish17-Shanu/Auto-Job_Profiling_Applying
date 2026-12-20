import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: "0.0.0.0",
    proxy: {
      "/api": {
        target: process.env.VITE_DEV_API || "http://localhost:8000",
        changeOrigin: false
      }
    }
  },
  preview: {
    port: 5173,
    host: "0.0.0.0"
  },
  build: {
    outDir: "dist",
    sourcemap: false
  }
});
