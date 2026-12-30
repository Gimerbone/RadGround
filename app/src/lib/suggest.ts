/**
 * Which questions to suggest next. Plain rules, no model: what is on this photo, what was asked
 * last, and what was asked already. Nothing is stored, and nothing here says what is urgent.
 */
import type { Label } from './contracts';
import data from './suggestions.json';
import { ALIASES, POINTED_QUESTIONS } from './text';

/** `label`: the finding it is about, for its colour. */
export interface Suggestion {
  text: string;
  label: Label | null;
}

export interface Asked {
  question: string;
  /** Numbers of the boxes it pointed to. */
  about: number[];
}

export interface Seen {
  /** On the screen, in the order of the list. */
  found: { label: Label; side: string }[];
  /** Suspected, without a box. */
  possible: Label[];
  /** About this photo, the oldest first. */
  asked: Asked[];
}

type Kind = 'overview' | 'check' | 'region' | 'organs' | 'cause' | 'compare';
interface Candidate extends Suggestion {
  kind: Kind;
  score: number;
}

const NAMES: Partial<Record<Label, string>> = data.names;
const PAIRS: Partial<Record<Label, string>> = data.pairs;
const LUNG: string[] = data.lung;
/** Taken off for every question of the same kind, or about the same finding, that is suggested already. */
const REPEATED = 12;
/** For what the last question was about. */
const FOLLOWS = 40;

const plain = (question: string) => question.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const fill = (sentence: string, word: string) => sentence.replace('{}', word);
const names = (question: string, label: Label) =>
  [label, ...ALIASES[label]].some((name) => ` ${plain(question)} `.includes(` ${plain(name)} `));

function candidates({ found, possible, asked }: Seen): Candidate[] {
  const list: Candidate[] = [];
  const add = (kind: Kind, score: number, text: string, label: Label | null = null) => list.push({ kind, score, text, label });
  const labels = [...new Set(found.map((f) => f.label))];
  const last = asked.at(-1)?.question ?? '';
  const followed = (Object.keys(NAMES) as Label[]).filter((label) => names(last, label));
  const nothing = !labels.length && !possible.length;

  add('overview', 100, data.overview);
  for (const label of possible) if (NAMES[label]) add('check', 90, fill(data.check, NAMES[label]), label);
  for (const label of new Set([...labels, ...possible, ...followed])) {
    if (!NAMES[label]) continue;
    // Of something that is not on the photo, what it is mistaken for matters more than its causes.
    const [cause, compare] = labels.includes(label) ? [80, 65] : possible.includes(label) ? [55, 50] : [35, 50];
    const follows = followed.includes(label) ? FOLLOWS : 0;
    add('cause', cause + follows, fill(data.cause, NAMES[label]), label);
    if (PAIRS[label]) add('compare', compare + follows, fill(data.compare, PAIRS[label]), label);
  }
  // Always possible, so there is something to ask about a photo without findings too.
  if (!labels.includes('Pleural effusion')) add('check', nothing ? 85 : 45, fill(data.check, NAMES['Pleural effusion']!), 'Pleural effusion');
  const side = found.find((f) => LUNG.includes(f.label) && f.side !== 'tengah')?.side ?? 'kanan';
  add('region', 60, fill(data.region, side));
  add('organs', nothing ? 55 : 30, data.organs);
  add('compare', nothing ? 50 : 20, fill(data.compare, PAIRS.Consolidation!));
  return list;
}

/** The best `count` questions that were not asked yet, without many of one kind. */
export function suggest(seen: Seen, count: number): Suggestion[] {
  const asked = new Set(seen.asked.map((a) => plain(a.question)));
  // "Ada efusi pleura kiri?" answers "Apakah ada efusi pleura?" as well.
  const checked = (label: Label) => seen.asked.some((a) => names(a.question, label) && !/penyebab|beda/i.test(a.question));
  let left = candidates(seen).filter((c) => !asked.has(plain(c.text)) && !(c.kind === 'check' && checked(c.label!)));
  const chosen: Candidate[] = [];
  const worth = (c: Candidate) =>
    c.score - REPEATED * chosen.filter((o) => o.kind === c.kind).length - REPEATED * chosen.filter((o) => c.label && o.label === c.label).length;
  while (left.length && chosen.length < count) {
    const best = left.reduce((a, b) => (worth(b) > worth(a) ? b : a));
    chosen.push(best);
    left = left.filter((c) => c.text !== best.text);
  }
  return chosen.map(({ text, label }) => ({ text, label }));
}

/** About the boxes that are pointed to: what was not asked about these boxes yet. */
export function suggestAbout(boxes: number[], asked: Asked[]): Suggestion[] {
  const same = asked.filter((a) => a.about.join() === boxes.join()).map((a) => plain(a.question));
  return POINTED_QUESTIONS.filter((question) => !same.includes(plain(question))).map((text) => ({ text, label: null }));
}
