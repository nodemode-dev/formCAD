export interface Chapter { id: string; title: string; level: number }

const esc = (s: string): string => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] ?? c);

export const slug = (title: string): string => title.toLowerCase().replace(/[^\p{L}\p{N}\s-]/gu, '').trim().replace(/\s+/g, '-');

function inline(text: string): string {
  return text.split(/(`[^`]+`)/).map((part) => {
    if (part.length > 2 && part.startsWith('`') && part.endsWith('`')) return `<code>${esc(part.slice(1, -1))}</code>`;
    return esc(part)
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_m, label: string, to: string) => (to.startsWith('#') ? `<a href="${to}">${label}</a>` : /^https:\/\//.test(to) ? `<a href="${to}" data-out>${label}</a>` : label))
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[\s(])\*([^*\s][^*]*)\*(?=[\s).,;:]|$)/g, '$1<em>$2</em>');
  }).join('');
}

const cells = (row: string): string[] => row.trim().replace(/^\||\|$/g, '').split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, '|'));

/** The manual as page text and its chapters. It knows the few forms the manual uses; everything else is shown as written. */
export function manualPage(source: string): { html: string; chapters: Chapter[] } {
  const chapters: Chapter[] = [], out: string[] = [];
  const lines = source.replace(/\r/g, '').split('\n');
  const taken = new Set<string>();
  const block = /^(#{1,6} |```|\||\s*[-*] |\s*\d+\. |> )/;
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    const head = /^(#{1,6}) (.+)$/.exec(line);
    if (!line.trim()) { i++; continue; }
    if (head) {
      const level = head[1].length, title = head[2].trim();
      let id = slug(title);
      for (let n = 2; taken.has(id); n++) id = `${slug(title)}-${n}`;
      taken.add(id);
      if (level === 2 || level === 3) chapters.push({ id, title: title.replace(/[`*]/g, ''), level });
      out.push(`<h${level} id="mn-${id}">${inline(title)}</h${level}>`);
      i++;
    } else if (line.startsWith('```')) {
      const body: string[] = [];
      for (i++; i < lines.length && !lines[i].startsWith('```'); i++) body.push(lines[i]);
      i++;
      out.push(`<pre><code>${esc(body.join('\n'))}</code></pre>`);
    } else if (line.startsWith('|') && /^\|[\s:|-]+\|?$/.test(lines[i + 1] ?? '')) {
      const top = cells(line), rows: string[][] = [];
      for (i += 2; i < lines.length && lines[i].startsWith('|'); i++) rows.push(cells(lines[i]));
      out.push(`<table><thead><tr>${top.map((c) => `<th>${inline(c)}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table>`);
    } else if (/^\s*([-*]|\d+\.) /.test(line)) {
      const tag = /^\s*\d+\. /.test(line) ? 'ol' : 'ul', items: string[] = [];
      for (; i < lines.length && lines[i].trim() && (/^\s*([-*]|\d+\.) /.test(lines[i]) || /^\s+/.test(lines[i])); i++) {
        if (/^\s*([-*]|\d+\.) /.test(lines[i])) items.push(lines[i].replace(/^\s*([-*]|\d+\.) /, ''));
        else items[items.length - 1] += ` ${lines[i].trim()}`;
      }
      out.push(`<${tag}>${items.map((x) => `<li>${inline(x)}</li>`).join('')}</${tag}>`);
    } else {
      const body = [line];
      for (i++; i < lines.length && lines[i].trim() && !block.test(lines[i]); i++) body.push(lines[i]);
      out.push(`<p>${inline(body.join(' '))}</p>`);
    }
  }
  return { html: out.join('\n'), chapters };
}
