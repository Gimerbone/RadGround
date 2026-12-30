/** The second opinion on the whole picture: what of it the screen shows, and in which order. */
import type { Classification, ClassScore, DetectorOutput, Label } from './contracts';

/** What the classifier suspects although the AI shows no box of it. */
export const possibleOf = (classes: Classification | null): Label[] =>
  classes?.findings.filter((f) => f.possible).map((f) => f.label) ?? [];

export interface ClassRow extends ClassScore {
  /** boxed: the AI also shows a box. It counts more, because it can be checked on the film. */
  mark: 'boxed' | 'possible' | null;
}

/** How many rows are always shown. */
const FEW = 5;

/** Suspicions first, then by score. `few`: only those that matter most, but every suspicion. */
export function classRows(classes: Classification, ai: DetectorOutput | null, few: boolean): ClassRow[] {
  const boxed = new Set(ai?.findings.map((f) => f.label));
  const rows = classes.findings
    .map((f): ClassRow => ({ ...f, mark: boxed.has(f.label) ? 'boxed' : f.possible ? 'possible' : null }))
    .sort((a, b) => Number(b.mark === 'possible') - Number(a.mark === 'possible') || b.score - a.score);
  return few ? rows.filter((row, i) => i < FEW || row.mark === 'possible') : rows;
}
