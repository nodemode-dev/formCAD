import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { defineConfig, type Plugin } from 'vite';

const WEB_PORT = 5292;
const OUT = 'dist-web';
const LEFT_OUT = /^(demos\/|sw\.js$|render\.html$)|\.map$/;

function offline(): Plugin {
  const walk = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]));
  return {
    name: 'formcad-offline',
    apply: 'build',
    closeBundle() {
      const files = walk(OUT).map((f) => [relative(OUT, f).split(sep).join('/'), createHash('sha256').update(readFileSync(f)).digest('hex').slice(0, 24)]).filter(([p]) => !LEFT_OUT.test(p)).sort(([a], [b]) => (a < b ? -1 : 1));
      const version = createHash('sha256').update(JSON.stringify(files)).digest('hex').slice(0, 12);
      const text = readFileSync('src/web/sw.js', 'utf8').replace('__VERSION__', version).replace('__FILES__', JSON.stringify(files));
      writeFileSync(join(OUT, 'sw.js'), text);
    },
  };
}

export default defineConfig({
  root: '.',
  plugins: [offline()],
  publicDir: 'web-public',
  define: { 'import.meta.env.VITE_FORMCAD_WEB': JSON.stringify('1') },
  server: { port: WEB_PORT, host: false, strictPort: true },
  preview: { port: WEB_PORT + 1, host: false, strictPort: true },
  worker: { format: 'es' },
  build: {
    outDir: OUT,
    sourcemap: false,
    target: 'es2022',
    chunkSizeWarningLimit: 1200,
    rollupOptions: { input: { main: 'index.html' } },
  },
});
