import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const TABLE = /import\('\.\/i18n\/tables\/([\w-]+)\.(\w+)'\)/g;
const LISTS = /import\.meta\.glob<[^>]*>+\('\.\/messages\/\*\.ts'\)/;
const PARTS = /import\.meta\.glob<[^>]*>+\('\.\/messages\/\*\/\*\.ts'\)/;

const names = (dir) => readdirSync(dir).filter((n) => n.endsWith('.ts')).map((n) => n.slice(0, -3));
const folders = (dir) => readdirSync(dir, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name);

const symbols = (text) => text.replace(/[\u2600-\u27bf]|[\ud83c-\ud83e][\udc00-\udfff]/g, (m) => [...Array(m.length).keys()].map((i) => `\\u${m.charCodeAt(i).toString(16).toUpperCase()}`).join(''));

/** Keeps the texts of the languages out of the demo script. Each language is a small script of its own that the page adds when somebody picks it, which also works from file://. */
export const languageFiles = (frontend, outDir) => {
  const i18n = `${frontend}/src/ui/i18n`;
  const messages = `${i18n}/messages`;
  const vite = () => import(pathToFileURL(createRequire(`${frontend}/package.json`).resolve('vite')).href);

  const rows = async (tool, file) => {
    const { code } = await tool.transformWithOxc(readFileSync(file, 'utf8'), file, { sourcemap: false });
    return (await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)).default;
  };

  return {
    name: 'formcad-demo-languages',
    enforce: 'pre',
    transform(code, id) {
      const file = id.split('?')[0].replaceAll('\\', '/');
      if (file.endsWith('/src/ui/i18n.ts')) {
        return code.replace(TABLE, (_all, lang, part) => `__formcadLanguage('${lang}', 'table.${part}')`);
      }
      if (file.endsWith('/src/ui/i18n/books.ts')) {
        const lists = names(messages).map((n) => `'./messages/${n}.ts': () => __formcadLanguage('en', '${n}')`);
        const parts = folders(messages).flatMap((lang) => names(`${messages}/${lang}`).map((n) => `'./messages/${lang}/${n}.ts': () => __formcadLanguage('${lang}', '${n}')`));
        return code.replace(LISTS, `{ ${lists.join(', ')} }`).replace(PARTS, `{ ${parts.join(', ')} }`);
      }
      return null;
    },
    transformIndexHtml: {
      order: 'post',
      handler: (html) => html.replace('</body>', '<script src="./assets/languages/load.js"></script>\n</body>'),
    },
    async writeBundle() {
      const tool = await vite();
      const out = `${outDir}/assets/languages`;
      mkdirSync(out, { recursive: true });
      const books = new Map([['en', {}]]);
      const book = (lang) => books.get(lang) ?? books.set(lang, {}).get(lang);
      for (const n of names(messages)) book('en')[n] = await rows(tool, `${messages}/${n}.ts`);
      for (const lang of folders(messages)) for (const n of names(`${messages}/${lang}`)) book(lang)[n] = await rows(tool, `${messages}/${lang}/${n}.ts`);
      for (const n of names(`${i18n}/tables`)) {
        const cut = n.lastIndexOf('.');
        book(n.slice(0, cut))[`table.${n.slice(cut + 1)}`] = await rows(tool, `${i18n}/tables/${n}.ts`);
      }
      for (const [lang, parts] of books) writeFileSync(`${out}/${lang}.js`, `__formcadLanguages['${lang}'] = ${symbols(JSON.stringify(parts))};\n`);
      writeFileSync(`${out}/load.js`, LOAD);
    },
  };
};

const LOAD = `window.__formcadLanguages = {};
window.__formcadLanguage = (() => {
  const asked = {};
  return (lang, part) => {
    asked[lang] ??= new Promise((done, failed) => {
      const tag = document.createElement('script');
      tag.src = './assets/languages/' + lang + '.js';
      tag.onload = () => done(window.__formcadLanguages[lang]);
      tag.onerror = () => { delete asked[lang]; tag.remove(); failed(new Error('This language could not be loaded.')); };
      document.head.append(tag);
    });
    return asked[lang].then((parts) => ({ default: parts[part] ?? {} }));
  };
})();
`;
