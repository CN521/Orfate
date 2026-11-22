import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  publicDir: false,
  build: {
    outDir: "dist/theme-js",
    emptyOutDir: true,
    modulePreload: false,
    rollupOptions: {
      input: "src/main.ts",
      output: { entryFileNames: "orfate.js", chunkFileNames: "page-[name]-[hash].js" },
    },
  },
});
