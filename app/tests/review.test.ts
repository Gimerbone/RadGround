import { describe, expect, it } from 'vitest';
import type { DetectorOutput } from '../src/lib/contracts';
import { FINDINGS } from '../src/lib/contracts';
import { reviewBoxes } from '../src/lib/film';
import { commit, everyState, mapHistory, redo, seal, startHistory, undo } from '../src/lib/history';
import { addAiFindings, buildReview, EMPTY, freeId, fromReview, originOf, removedFrom, type Edits } from '../src/lib/review';
import { ALIASES, searchLabels } from '../src/lib/text';
import python from './fixtures/contracts.json';

const ai = python.analyses.found.detector as DetectorOutput;
const frame = { width: ai.width, height: ai.height, midline_px: ai.midline_px };
const started = addAiFindings(EMPTY, ai, 1);
const edit = (edits: Edits, id: string, change: object): Edits => ({
  ...edits,
  findings: edits.findings.map((f) => (f.id === id ? { ...f, ...change } : f)),
});

describe('undo and redo', () => {
  it('goes back and forth, and a new change drops what was undone', () => {
    let h = commit(commit(startHistory('a'), 'b'), 'c');
    h = undo(undo(h));
    expect(h.present).toBe('a');
    expect(undo(h)).toBe(h);
    expect(redo(redo(h)).present).toBe('c');
    h = commit(redo(h), 'd');
    expect(h.present).toBe('d');
    expect(redo(h)).toBe(h);
    expect(undo(h).present).toBe('b');
  });

  it('typing is one step until something else happens', () => {
    let h = commit(commit(commit(startHistory(''), 'x', 'note'), 'xy', 'note'), 'xyz', 'note');
    expect(undo(h).present).toBe('');
    h = commit(seal(h), 'xyz!', 'note');
    expect(undo(h).present).toBe('xyz');
    expect(commit(undo(h), 'new', 'note').past.at(-1)).toBe('xyz');
  });

  it('a change to every state is not a step', () => {
    const h = mapHistory(undo(commit(startHistory(1), 2)), (n) => n * 10);
    expect(everyState(h)).toEqual([10, 20]);
    expect(redo(h).present).toBe(20);
  });
});

describe("the AI's version and the doctor's", () => {
  it('tells where a finding comes from', () => {
    const [first] = started.findings;
    expect(originOf(first!, ai)).toBe('ai');
    expect(originOf({ ...first!, note: 'x' }, ai)).toBe('ai');
    expect(originOf({ ...first!, label: 'ILD' }, ai)).toBe('ai_edited');
    expect(originOf({ ...first!, box: [0, 0, 50, 50] }, ai)).toBe('ai_edited');
    expect(originOf({ ...first!, aiId: null }, ai)).toBe('doctor');
  });

  it('lists what was removed', () => {
    expect(removedFrom(started, ai)).toEqual([]);
    expect(removedFrom({ ...started, findings: started.findings.slice(1) }, ai).map((f) => f.id)).toEqual(['F1']);
    expect(removedFrom(started, null)).toEqual([]);
  });

  it('does not reuse a number that undo could bring back', () => {
    const h = commit(startHistory(started), { ...started, findings: [] });
    expect(freeId([h.present])).toBe(1);
    expect(freeId(everyState(h))).toBe(started.findings.length + 1);
  });

  it('shows an edited box as edited, and the original only when asked', () => {
    const moved = reviewBoxes(started.findings, ai, null, false, (f) => (f.id === 'D1' ? [0, 0, 60, 60] : f.box));
    expect(moved.map((b) => b.kind)).toEqual(['ai_edited', 'ai', 'ai']);
    const all = reviewBoxes([], ai, [1, 2, 30, 40], true, (f) => f.box);
    expect(all.map((b) => b.kind)).toEqual(['original', 'original', 'original', 'pending']);
  });
});

describe('the review that is sent', () => {
  const save = { status: 'draft', reviewer: ' dr. A ', baseRevision: 3 } as const;

  it('follows API.md', () => {
    const edits = { ...edit(started, 'D1', { label: 'ILD', box: [1500, 100, 1700, 300], note: 'kecil' }), note: 'umum' };
    edits.findings.push({ id: 'D4', label: 'Calcification', box: [10, 20, 60, 70], note: '', aiId: null });
    const input = buildReview(edits, frame, ai, save);
    expect(Object.keys(input).sort()).toEqual(
      ['ai', 'base_revision', 'findings', 'height', 'midline_px', 'note', 'reviewer', 'status', 'width'].sort(),
    );
    expect(input).toMatchObject({ base_revision: 3, status: 'draft', reviewer: 'dr. A', note: 'umum', ...frame });
    expect(input.findings[0]).toEqual({
      id: 'D1',
      label: 'ILD',
      box_xyxy_px: [1500, 100, 1700, 300],
      side: 'kiri',
      zone: 'atas',
      note: 'kecil',
      ai_id: 'F1',
    });
    expect(input.findings[3]).toMatchObject({ id: 'D4', side: 'kanan', ai_id: null });
    expect(input.ai).toBe(ai);
  });

  it('comes back the same', () => {
    const input = buildReview({ ...started, note: 'n' }, frame, ai, save);
    const { base_revision, ...rest } = input;
    const stored = { ...rest, study_id: 'a'.repeat(64), revision: base_revision + 1, saved_at: '2026-12-27T08:00:00Z' };
    expect(fromReview(stored)).toEqual({ ...started, note: 'n' });
  });

  it('may have no findings: a normal X-ray', () => {
    expect(buildReview(EMPTY, frame, null, save)).toMatchObject({ findings: [], ai: null });
  });
});

describe('searching a finding', () => {
  it('knows the same Indonesian words as the Python code', () => expect(ALIASES).toEqual(python.aliases));

  it('finds by part of either name', () => {
    expect(searchLabels('')).toEqual(FINDINGS);
    expect(searchLabels('efusi')).toEqual(['Pleural effusion']);
    expect(searchLabels('PLEURA ')).toEqual(['Pleural effusion', 'Pleural thickening']);
    expect(searchLabels('jantung besar')).toEqual(['Cardiomegaly']);
    expect(searchLabels('zzz')).toEqual([]);
  });
});
