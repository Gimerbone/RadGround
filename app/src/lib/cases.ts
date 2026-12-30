/** One picture of a batch, and the order in which the list shows them. No side effects. */
import type { DetectorOutput, Label, Level, Levels, Review } from './contracts';
import type { Source } from './files';

export interface Case {
  /** Its place in the file order, from 1. Also its name on screen: file names can identify a patient. */
  readonly number: number;
  readonly source: Source;
  readonly state: 'waiting' | 'checking' | 'done' | 'failed';
  /** Why it failed. */
  readonly problem: string;
  /** Trying again may help. */
  readonly retry: boolean;
  readonly studyId: string | null;
  readonly warnings: readonly string[];
  /** The AI's result. null: there is none (yet). */
  readonly ai: DetectorOutput | null;
  /** Suspected in the whole picture, without a box. null: not known (yet). */
  readonly hints: readonly Label[] | null;
  readonly review: { readonly status: Review['status']; readonly labels: readonly Label[] } | null;
}

export type Filter = 'all' | 'open' | 'final' | 'check';

/** The file could not be read or checked, or its header says that the AI's result may not count. */
export const needsCheck = (c: Case): boolean => c.state === 'failed' || c.warnings.length > 0;

export const isFinal = (c: Case): boolean => c.review?.status === 'final';

export const FITS: Record<Filter, (c: Case) => boolean> = {
  all: () => true,
  open: (c) => !isFinal(c),
  final: isFinal,
  check: (c) => needsCheck(c) && !isFinal(c),
};

/** A finding without a level stands between medium and low, so forgetting one does not bury it. */
const LEVEL_RANK = { high: 3, medium: 2, low: 0 } as const;
const NO_LEVEL_RANK = 1;
const rankOf = (level: Level | undefined) => (level ? LEVEL_RANK[level] : NO_LEVEL_RANK);

/** By level, then by score. The first one decides the place of the case. */
const byUrgency = (c: Case, levels: Levels) =>
  [...(c.ai?.findings ?? [])].sort((a, b) => rankOf(levels[b.label]) - rankOf(levels[a.label]) || b.score - a.score);

/**
 * The most urgent finding, with its own score. A higher score of something less urgent must not
 * lift a case above one where the urgent finding is surer.
 */
export function leadOf(c: Case, levels: Levels): { label: Label; score: number; level: Level | undefined } | null {
  const lead = byUrgency(c, levels)[0];
  return lead ? { label: lead.label, score: lead.score, level: levels[lead.label] } : null;
}

/** Needs a check; the AI shows a box; it only suspects something; not checked by the AI; it found nothing. */
const groupOf = (c: Case) => (needsCheck(c) ? 0 : c.ai === null ? 3 : c.ai.findings.length ? 1 : c.hints?.length ? 2 : 4);

/**
 * The numbers in reading order. It uses only what the file and the AI say, not the doctor's
 * review, so a case does not move because it was saved.
 */
export function rank(cases: readonly Case[], levels: Levels): number[] {
  const keys = cases.map((c) => {
    const lead = leadOf(c, levels);
    return {
      number: c.number,
      key: [groupOf(c), c.state === 'failed' ? 0 : 1, lead ? -rankOf(lead.level) : 0, -(lead?.score ?? 0), c.number],
    };
  });
  return keys.sort((a, b) => a.key.reduce((sum, value, i) => sum || value - b.key[i]!, 0)).map((k) => k.number);
}

export interface Layout {
  readonly order: readonly number[];
  /** This many rows from the top stand under "needs a check". */
  readonly checks: number;
}

/** The new order. The open case keeps its place in the list, so nothing moves under the doctor's hand. */
export function arrange(cases: readonly Case[], levels: Levels, shown: Layout, open: number | null): Layout {
  const order = rank(cases, levels);
  const at = open === null ? -1 : shown.order.indexOf(open);
  if (at >= 0) {
    order.splice(order.indexOf(open!), 1);
    order.splice(at, 0, open!);
  }
  const checks = cases.filter(needsCheck).map((c) => c.number);
  if (at < 0) return { order, checks: checks.length };
  // The open case may now stand in another group. It counts with the rows around it.
  const others = checks.filter((n) => n !== open).length;
  const inside = at < others || (at === others && checks.includes(open!));
  return { order, checks: others + (inside ? 1 : 0) };
}

export const sameLayout = (a: Layout, b: Layout): boolean => a.checks === b.checks && a.order.every((n, i) => n === b.order[i]);

/** Each finding name once, the most urgent first. Its score is the one shown in the row. */
export const topLabels = (c: Case, levels: Levels): Label[] => [...new Set(byUrgency(c, levels).map((f) => f.label))];
