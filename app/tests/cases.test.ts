import { describe, expect, it } from 'vitest';
import { arrange, FITS, leadOf, rank, sameLayout, topLabels, type Case, type Layout } from '../src/lib/cases';
import type { DetectorOutput, Label, Levels, Review } from '../src/lib/contracts';
import { mayBeXray, sift, sourceOf } from '../src/lib/files';
import { caseText } from '../src/lib/text';

/** undefined: not checked yet. []: the AI found nothing. */
type Found = [Label, number][];
let last = 0;
function make(found?: Found, more: Partial<Case> = {}): Case {
  const findings = found?.map(([label, score], i) => ({ id: `F${i + 1}`, label, score }));
  return {
    number: ++last,
    source: sourceOf({ file: new File([], 'x'), path: 'x' }),
    state: found ? 'done' : 'waiting',
    problem: '',
    retry: false,
    studyId: null,
    warnings: [],
    ai: findings ? ({ findings } as unknown as DetectorOutput) : null,
    hints: null,
    review: null,
    ...more,
  };
}
const list = (...items: (Found | undefined | [Found | undefined, Partial<Case>])[]) => {
  last = 0;
  return items.map((item) => (item && Array.isArray(item) && item.length === 2 && !Array.isArray(item[1]) ? make(item[0] as Found, item[1] as Partial<Case>) : make(item as Found)));
};
const failed = { state: 'failed', problem: 'rusak' } as const;
const warned = { warnings: ['Bukan tampak depan.'] };
const review = (status: Review['status'], ...labels: Label[]) => ({ review: { status, labels } });

describe('order', () => {
  it('without levels only the score counts, and ties keep the file order', () => {
    const cases = list([['ILD', 0.4]], [['Pneumothorax', 0.4]], [['Calcification', 0.9]], [['ILD', 0.2], ['Atelectasis', 0.7]]);
    expect(rank(cases, {})).toEqual([3, 4, 1, 2]);
  });

  it('a level of the doctor goes before any score', () => {
    const levels: Levels = { Pneumothorax: 'high', Cardiomegaly: 'medium', Calcification: 'low' };
    const cases = list([['Calcification', 0.99]], [['ILD', 0.9]], [['Cardiomegaly', 0.3]], [['Pneumothorax', 0.1], ['Calcification', 0.2]]);
    expect(rank(cases, levels)).toEqual([4, 3, 2, 1]);
  });

  it('a finding without a level stands between medium and low', () => {
    const cases = list([['ILD', 0.9], ['Calcification', 0.9]], [['Calcification', 0.9]]);
    expect(leadOf(cases[0]!, { Calcification: 'low' })).toEqual({ label: 'ILD', score: 0.9, level: undefined });
    expect(leadOf(cases[1]!, { Calcification: 'low' })?.level).toBe('low');
    expect(leadOf(cases[0]!, { Calcification: 'medium' })?.level).toBe('medium');
  });

  it('within a level the score of the urgent finding counts, not a higher one of something else', () => {
    const cases = list([['Pleural thickening', 0.96], ['Pneumothorax', 0.41]], [['Pneumothorax', 0.81], ['ILD', 0.5]]);
    expect(rank(cases, {})).toEqual([1, 2]);
    expect(rank(cases, { Pneumothorax: 'high' })).toEqual([2, 1]);
  });

  it('what needs a check is on top, and what the AI found nothing in is last', () => {
    const cases = list([], undefined, [['ILD', 0.1]], [undefined, failed], [[['ILD', 0.9]], warned], [[], warned]);
    expect(rank(cases, { ILD: 'high' })).toEqual([4, 5, 6, 3, 2, 1]);
  });

  it('a review does not move a case', () => {
    const cases = list([['ILD', 0.1]], [['ILD', 0.8]], [[['ILD', 0.9]], review('final')]);
    expect(rank(cases, {})).toEqual([3, 2, 1]);
  });

  it('without a detector it is the file order', () => {
    expect(rank(list([undefined, { state: 'done' }], [undefined, { state: 'done' }], [undefined, { state: 'done' }]), {})).toEqual([1, 2, 3]);
  });
});

describe('a new order', () => {
  const byFile: Layout = { order: [1, 2, 3, 4, 5], checks: 0 };

  it('leaves the open case where it is', () => {
    const cases = list([['ILD', 0.1]], [['ILD', 0.2]], [['ILD', 0.3]], [['ILD', 0.4]], [['ILD', 0.5]]);
    expect(arrange(cases, {}, byFile, null).order).toEqual([5, 4, 3, 2, 1]);
    for (const open of [1, 2, 3, 4, 5]) {
      const { order } = arrange(cases, {}, byFile, open);
      expect(order.indexOf(open)).toBe(open - 1);
      expect(order.filter((n) => n !== open)).toEqual([5, 4, 3, 2, 1].filter((n) => n !== open));
      expect(sameLayout(arrange(cases, {}, { order, checks: 0 }, open), { order, checks: 0 })).toBe(true);
    }
  });

  it('counts how many rows stand under "needs a check"', () => {
    const cases = list([undefined, failed], [['ILD', 0.2]], [undefined, failed], [['ILD', 0.4]], [undefined, failed]);
    expect(arrange(cases, {}, byFile, null)).toEqual({ order: [1, 3, 5, 4, 2], checks: 3 });
    // A normal case that is open inside that group counts with it.
    expect(arrange(cases, {}, byFile, 2)).toEqual({ order: [1, 2, 3, 5, 4], checks: 4 });
    // One that needs a check but is open further down does not.
    expect(arrange(cases, {}, byFile, 5)).toEqual({ order: [1, 3, 4, 2, 5], checks: 2 });
    expect(arrange(cases, {}, byFile, 3)).toEqual({ order: [1, 5, 3, 4, 2], checks: 3 });
    expect(arrange(cases, {}, byFile, 4)).toEqual({ order: [1, 3, 5, 4, 2], checks: 3 });
  });
});

describe('filters', () => {
  it('a draft is not finished, and a finished case needs no check', () => {
    const cases = list(undefined, [[], review('draft')], [[], review('final')], [undefined, failed], [[], { ...warned, ...review('final') }]);
    const fit = (filter: keyof typeof FITS) => cases.filter(FITS[filter]).map((c) => c.number);
    expect(fit('all')).toEqual([1, 2, 3, 4, 5]);
    expect(fit('open')).toEqual([1, 2, 4]);
    expect(fit('final')).toEqual([3, 5]);
    expect(fit('check')).toEqual([4]);
  });
});

describe('row', () => {
  it('names each finding once, the surest first', () => {
    const c = make([['ILD', 0.3], ['Nodule/Mass', 0.5], ['ILD', 0.8]]);
    expect(topLabels(c, {})).toEqual(['ILD', 'Nodule/Mass']);
    expect(caseText(c, {})).toMatchObject({ summary: 'ILD, Nodule/Mass', by: 'ai', state: 'AI 0,80, 3 temuan', place: '', check: '' });
  });

  it('names the finding that decides the place first, with its own score', () => {
    const c = make([['Pneumothorax', 0.2], ['ILD', 0.9], ['Calcification', 0.8], ['Atelectasis', 0.5]]);
    const levels: Levels = { Pneumothorax: 'high', Calcification: 'low' };
    expect(topLabels(c, levels)).toEqual(['Pneumothorax', 'ILD', 'Atelectasis', 'Calcification']);
    expect(caseText(c, levels)).toMatchObject({ state: 'AI 0,20, 4 temuan', place: 'Prioritas tinggi' });
  });

  it('only a doctor can call a picture normal', () => {
    expect(caseText(make([]), {}).summary).toBe('AI tidak menemukan kelainan');
    expect(caseText(make([], { hints: [] }), {}).summary).toBe('AI tidak menemukan kelainan');
    expect(caseText(make([], { hints: ['Pneumothorax', 'ILD'] }), {}).summary).toBe('Mungkin Pneumothorax, ILD');
    expect(caseText(make([], review('final')), {})).toMatchObject({ summary: 'Normal, tidak ada temuan', by: 'doctor', state: 'Selesai, oleh dokter' });
    expect(caseText(make([], review('draft')), {})).toMatchObject({ summary: 'Belum ada temuan', state: 'Draf dokter' });
    for (const c of [make([]), make(), make([], warned), make(undefined, failed)]) expect(JSON.stringify(caseText(c, {}))).not.toMatch(/normal/i);
  });

  it("the doctor's findings replace the AI's", () => {
    expect(caseText(make([['ILD', 0.9]], review('draft', 'Atelectasis')), {})).toMatchObject({ summary: 'Atelectasis', by: 'doctor', place: 'AI 0,90' });
  });

  it('a warning in the header hides no AI finding', () => {
    expect(caseText(make([['ILD', 0.9]], warned), {})).toMatchObject({ summary: 'ILD', by: 'ai', check: 'Bukan tampak depan.' });
    expect(caseText(make(undefined, failed), {})).toMatchObject({ summary: '', by: null, check: 'rusak' });
  });
});

describe('files of a folder', () => {
  const dicom = new Uint8Array(140);
  dicom.set([0x44, 0x49, 0x43, 0x4d], 128);

  it.each([
    ['foto.DCM', 'x', true],
    ['rusak.png', '', true],
    ['IM000001', dicom, true],
    ['tanpa_ekstensi', new Uint8Array([0xff, 0xd8, 0xff, 0xe0]), true],
    ['1.2.840.113619', dicom, true],
    ['DICOMDIR', dicom, false],
    ['._foto.dcm', 'x', false],
    ['Thumbs.db', 'x', false],
    ['catatan.txt', 'x'.repeat(500), false],
    ['kosong', '', false],
  ])('%s', async (name, content, wanted) => expect(await mayBeXray(new File([content], name))).toBe(wanted));

  it('a file that cannot be read does not disappear', async () => {
    const file = { name: 'IM1', slice: () => ({ arrayBuffer: () => Promise.reject(new Error('locked')) }) } as unknown as File;
    expect(await mayBeXray(file)).toBe(true);
  });

  it('are put in reading order, and the rest is counted', async () => {
    const source = (path: string) => ({ file: new File(['x'], path.split('/').at(-1)!), path });
    const { kept, skipped } = await sift(['b/2.png', 'a/10.png', 'a/9.png', 'a/x.pdf'].map(source));
    expect(kept.map((s) => s.path)).toEqual(['a/9.png', 'a/10.png', 'b/2.png']);
    expect(skipped).toBe(1);
  });
});
