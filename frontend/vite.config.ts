import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";
export default defineConfig({
  build: {
    rollupOptions: {
      output: { manualChunks: { leaflet: ["leaflet", "react-leaflet"] } },
    },
  },
  plugins: [react(), tailwind()],
});
