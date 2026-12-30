/** What the AI says about the whole picture, beyond its boxes. */
import type { Classification, ClassScore, DetectorOutput } from './contracts';

/** What the classifier suspects although the AI shows no box of it. */
export const possibleOf = (classes: Classification | null): ClassScore[] => classes?.findings.filter((f) => f.possible) ?? [];

/**
 * The kinds of finding that have no box, suspicions first, then by score. A kind with a box is left
 * out: its box has a score of its own, and two numbers for one finding only raise questions.
 */
export function otherChances(classes: Classification, ai: DetectorOutput | null): ClassScore[] {
  const boxed = new Set(ai?.findings.map((f) => f.label));
  return classes.findings.filter((f) => !boxed.has(f.label)).sort((a, b) => Number(b.possible) - Number(a.possible) || b.score - a.score);
}
