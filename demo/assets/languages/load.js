window.__formcadLanguages = {};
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
