import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    strictPort: true,
    proxy: {
      "^/api/answer(?:/history(?:/[0-9]+)?)?(?:\\?|$)": {
        target: "http://127.0.0.1:8000",
        rewrite: (path) => path.slice("/api".length),
      },
      "^/api/tools/answer$": {
        target: "http://127.0.0.1:8000",
        rewrite: () => "/tools/answer",
      },
      "^/api/ingestion/documents(?:/catalog)?(?:\\?|$)": {
        target: "http://127.0.0.1:8000",
        rewrite: (path) => path.slice("/api".length),
      },
    },
  },
});
