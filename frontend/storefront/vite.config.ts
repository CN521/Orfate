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
      output: {
        entryFileNames: "orfate.js",
        chunkFileNames: "page-[name]-[hash].js",
        // Shopify adds a version query to the entry URL. Keep shared imports out of
        // that entry so feature chunks cannot execute a second, unversioned copy.
        manualChunks: {
          "storefront-runtime": ["./src/appearance.ts", "./src/api.ts", "./src/pages/verify-code.ts"],
        },
      },
    },
  },
});
