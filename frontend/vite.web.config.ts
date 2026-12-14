import { defineConfig } from 'vite';

const WEB_PORT = 5292;

export default defineConfig({
  root: '.',
  publicDir: 'web-public',
  define: { 'import.meta.env.VITE_FORMCAD_WEB': JSON.stringify('1') },
  server: { port: WEB_PORT, host: false, strictPort: true },
  preview: { port: WEB_PORT + 1, host: false, strictPort: true },
  worker: { format: 'es' },
  build: {
    outDir: 'dist-web',
    sourcemap: false,
    target: 'es2022',
    chunkSizeWarningLimit: 1200,
    rollupOptions: { input: { main: 'index.html' } },
  },
});
