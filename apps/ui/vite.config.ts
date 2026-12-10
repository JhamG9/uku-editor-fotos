import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En desarrollo (npm run dev) la interfaz corre en :5173 y le pide la API al motor en :8766.
// npm run build deja dist/, que el motor sirve en http://localhost:8766.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8766" } },
  build: { outDir: "dist", emptyOutDir: true },
});
