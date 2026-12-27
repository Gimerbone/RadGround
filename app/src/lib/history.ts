/** Undo and redo over values that are never changed in place. */
export interface History<T> {
  past: T[];
  present: T;
  future: T[];
  /** Steps with the same key that follow each other are one step: typing, or repeated arrow keys. */
  key: string | null;
}

const LIMIT = 200;

export const startHistory = <T>(present: T): History<T> => ({ past: [], present, future: [], key: null });

export function commit<T>(h: History<T>, next: T, key: string | null = null): History<T> {
  if (next === h.present) return h;
  if (key !== null && key === h.key) return { ...h, present: next, future: [] };
  return { past: [...h.past, h.present].slice(-LIMIT), present: next, future: [], key };
}

/** The next change is a new step, even with the same key. */
export const seal = <T>(h: History<T>): History<T> => (h.key === null ? h : { ...h, key: null });

export function undo<T>(h: History<T>): History<T> {
  const previous = h.past.at(-1);
  if (previous === undefined) return h;
  return { past: h.past.slice(0, -1), present: previous, future: [h.present, ...h.future], key: null };
}

export function redo<T>(h: History<T>): History<T> {
  const [next, ...future] = h.future;
  if (next === undefined) return h;
  return { past: [...h.past, h.present], present: next, future, key: null };
}

/** Applies something that is not the user's step, such as late AI findings, to every state. */
export const mapHistory = <T>(h: History<T>, change: (state: T) => T): History<T> => ({
  past: h.past.map(change),
  present: change(h.present),
  future: h.future.map(change),
  key: h.key,
});

export const everyState = <T>(h: History<T>): T[] => [...h.past, h.present, ...h.future];
