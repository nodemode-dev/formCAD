const ARC = 32;

export function linePoints(g: Record<string, unknown>): number[][] {
  if (g.kind === 'arc') {
    const [cx, cy] = g.center as number[], r = Number(g.radius), a0 = Number(g.a0), a1 = Number(g.a1);
    return Array.from({ length: ARC + 1 }, (_, i) => { const a = ((a0 + ((a1 - a0) * i) / ARC) * Math.PI) / 180; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; });
  }
  if (g.p0 && g.p1) return [g.p0 as number[], g.p1 as number[]];
  const o = Number(g.offset), a = Number(g.start), b = Number(g.end);
  return g.axis === 'x' ? [[o, a], [o, b]] : [[a, o], [b, o]];
}
