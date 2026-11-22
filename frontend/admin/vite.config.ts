import { defineConfig } from "vite";

export default defineConfig({
  server: {
    proxy: {
      "/admin/v1": "http://127.0.0.1:8000",
    },
  },
});
