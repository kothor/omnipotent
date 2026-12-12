import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";

// Le résultat de la construction est livré dans le paquet Python (omnipotent/statique) :
// sur le PC, l'interface ne demande que Python, pas Node.
export default defineConfig({
  plugins: [svelte()],
  build: { outDir: "../omnipotent/statique", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
