import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    strictPort: true,
    proxy: {
      "^/api/answer$": {
        target: "http://127.0.0.1:8000",
        rewrite: () => "/answer",
      },
      "^/api/ingestion/documents(?:/catalog)?(?:\\?|$)": {
        target: "http://127.0.0.1:8000",
        rewrite: (path) => path.slice("/api".length),
      },
    },
  },
});
