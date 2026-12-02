import { defineConfig } from 'vite';

declare const process: { env: Record<string, string | undefined> };
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { '/api': process.env.GDI_API ?? 'http://127.0.0.1:8880' } },
  build: {
    outDir: 'dist',
    chunkSizeWarningLimit: 1200,
    rollupOptions: { output: { manualChunks: (id) => (/node_modules\/(three|@react-three)/.test(id) ? 'three' : undefined) } },
  },
});
