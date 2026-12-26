import { setDynamic, type DynProperty, type DynRefs } from '../canvas/interact/dynblock';
import type { PropertyField } from '../io/api';
import { el, q, setClass, setHidden, setText } from './dom';
import { t } from './i18n';
import { icon } from './icons';
import { boolRow, choiceRow, numberRow, type PropRow } from './panels/prop-rows';
import { sysvars } from './sysvar-store';
import { toast } from './toast';

const digits = (): number => Math.min(8, Math.max(0, sysvars.num('LUPREC', 4)));
const signature = (props: DynProperty[]): string => props.map((p) => `${p.type}:${p.name}`).join('|');

/** Length, angle, side, look and named size of the selected dynamic blocks, as a section of the Properties panel. */
class DynamicSection {
  private readonly root = el<HTMLElement>('<section class="pp-sec" data-kind="dynamic" hidden><button class="pp-sec-head" type="button" aria-expanded="true"></button><div class="pp-sec-body"></div></section>');
  private readonly body = q(this.root, '.pp-sec-body');
  private rows: Array<{ name: string; row: PropRow }> = [];
  private built = '';
  private now: DynRefs = { doc: null, refs: [] };

  constructor() {
    const head = q<HTMLButtonElement>(this.root, '.pp-sec-head');
    head.innerHTML = `<span class="pp-sec-chev">${icon('chevronDown', 12)}</span><span class="pp-sec-title"></span>`;
    head.addEventListener('click', () => {
      const closed = !this.root.classList.contains('is-collapsed');
      setClass(this.root, 'is-collapsed', closed);
      head.setAttribute('aria-expanded', String(!closed));
      setHidden(this.body, closed);
    });
    document.addEventListener('formcad:dynamic-blocks', (e) => { this.show((e as CustomEvent<DynRefs>).detail); });
  }

  private show(d: DynRefs): void {
    this.now = d;
    const first = d.refs[0]?.info;
    const same = !!first && d.refs.every((r) => r.info.block === first.block);
    if (!this.root.isConnected) document.querySelector('[data-panel=properties] .pp-scroll > [data-kind=insert]')?.after(this.root);
    if (same) {
      setText(q(this.root, '.pp-sec-title'), t('Dynamic block'));
      const props = first.properties.filter((p) => p.type !== 'point');
      this.build(props);
      for (const p of props) {
        const values = d.refs.map((r) => r.info.properties.find((o) => o.name === p.name)?.value);
        this.rows.find((r) => r.name === p.name)?.row.paint(this.field(p, values.some((v) => v !== p.value)));
      }
    }
    setHidden(this.root, !same);
  }

  private field(p: DynProperty, varies: boolean): PropertyField {
    const list = p.states ?? p.rows ?? p.list;
    return { value: p.type === 'flip' ? p.value === 1 : p.value, varies, type: p.type, readonly: false, options: list?.length ? list : undefined };
  }

  private build(props: DynProperty[]): void {
    const key = signature(props);
    if (key === this.built) return;
    this.built = key;
    this.rows = props.map((p) => {
      const commit = (v: unknown): void => { void this.commit(p.name, p.type === 'flip' ? (v ? 1 : 0) : p.type === 'linear' || p.type === 'rotation' ? Number(v) : v); };
      const row = p.type === 'flip' ? boolRow(p.name, commit)
        : p.type === 'visibility' || p.type === 'lookup' || p.list?.length ? choiceRow(p.name, commit, { names: true })
          : numberRow(p.name, commit, digits);
      row.el.setAttribute('translate', 'no');
      return { name: p.name, row };
    });
    this.body.replaceChildren(...this.rows.map((r) => r.row.el));
  }

  private async commit(name: string, value: unknown): Promise<void> {
    const { doc, refs } = this.now;
    if (!doc || !refs.length) return;
    try {
      await setDynamic(doc, refs.map((r) => r.h), name, value);
    } catch (e) {
      toast(e instanceof Error ? e.message : t('The engine did not answer'), 'error');
      this.show(this.now);
    }
  }
}

export const dynamicSection = new DynamicSection();
