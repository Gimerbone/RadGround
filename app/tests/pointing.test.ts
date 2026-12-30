import { describe, expect, it, vi } from 'vitest';
import { checkAnalysis, type ServiceClient } from '../src/lib/client';
import { COLORS } from '../src/lib/colors';
import { FINDINGS, type DetectorOutput, type Pointed, type Study } from '../src/lib/contracts';
import type { Desktop } from '../src/lib/desktop';
import { sourceOf } from '../src/lib/files';
import { answerBoxes } from '../src/lib/film';
import { numbersIn } from '../src/lib/text';
import { Workspace } from '../src/lib/workspace.svelte';
import python from './fixtures/contracts.json';

const ai = python.analyses.about_box.detector as DetectorOutput;
const study: Study = {
  study_id: 'a'.repeat(64),
  kind: 'png',
  width: ai.width,
  height: ai.height,
  midline_px: ai.midline_px,
  warnings: [],
  tag_groups: [],
  all_tags: [],
  review: null,
};
const analysis = checkAnalysis(python.analyses.about_box, study);

/** A picture with three boxes, and a service that only writes down what it is asked. */
async function opened() {
  const asked: { question: string; about: Pointed[] }[] = [];
  const client = {
    health: async () => ({ status: 'ok', models: { detector: 'd', classifier: null, vlm: 'm' } }),
    prepare: async () => ({ ready: { detector: true, classifier: false, vlm: true } }),
    priorities: async () => ({ revision: 0, saved_at: null, set_by: '', levels: {} }),
    study: async () => study,
    render: async () => new Blob(['png']),
    detect: async () => ai,
    describe: async () => python.description,
    analyze: async (_: Blob, question: string, about: Pointed[]) => {
      asked.push({ question, about });
      return analysis;
    },
  } as unknown as ServiceClient;
  const desktop: Desktop = { connect: async () => ({ port: 1, token: 't' }), setUnsaved: async () => {}, closeWindow: async () => {} };
  const ws = new Workspace(desktop, () => client);
  await ws.connect();
  await ws.openFile(sourceOf({ file: new File(['x'], 'x.png'), path: 'x.png' }));
  await vi.waitFor(() => expect(ws.edits.findings).toHaveLength(3));
  return { ws, asked };
}

describe('pointing to a box', () => {
  it('sends the box as it is on the screen now', async () => {
    const { ws, asked } = await opened();
    ws.change('D2', { box: [10, 20, 300, 400], label: 'Nodule/Mass' });
    ws.point('D2');
    await ws.ask('Apa ini?');
    expect(asked).toEqual([{ question: 'Apa ini?', about: [{ number: 2, label: 'Nodule/Mass', box_xyxy_px: [10, 20, 300, 400] }] }]);
    expect(ws.answer?.about).toEqual(asked[0]!.about);
  });

  it('a second click takes it back, and a box of the AI leads to that of the doctor', async () => {
    const { ws } = await opened();
    ws.point('F3');
    expect(ws.about).toEqual(['D3']);
    ws.point('D3');
    ws.point('F9');
    expect(ws.about).toEqual([]);
  });

  it('a removed box is no longer pointed to', async () => {
    const { ws, asked } = await opened();
    ws.point('D1');
    ws.remove('D1');
    await ws.ask('Apa ini?');
    expect(asked[0]!.about).toEqual([]);
  });

  it('a number in the question points too, only for that question', async () => {
    const { ws, asked } = await opened();
    ws.point('D1');
    await ws.ask('Bandingkan dengan kotak 2');
    await ws.ask('Bandingkan dengan kotak 3');
    await ws.ask('Apa ini?');
    expect(asked.map((a) => a.about.map((p) => p.number))).toEqual([[1, 2], [1, 3], [1]]);
  });

  it('a number that no box has is said, not guessed', async () => {
    const { ws, asked } = await opened();
    await ws.ask('Apa arti kotak 9?');
    expect(asked).toEqual([]);
    expect(ws.askProblem?.message).toBe('Tidak ada kotak 9 pada foto ini.');
  });

  it.each([
    ['Apa arti kotak 2?', [2]],
    ['Jelaskan kotak nomor 1 dan 3', [1, 3]],
    ['Bandingkan temuan 1, 2 dan Kotak 4.', [1, 2, 4]],
    ['Apakah ada 2 nodul di kotak ini?', []],
    ['Berapa umur pasien 45 tahun?', []],
  ])('reads the numbers in "%s"', (question, numbers) => expect(numbersIn(question)).toEqual(numbers));
});

describe('boxes on the film', () => {
  it('with an answer keep the numbers of the list', async () => {
    const { ws } = await opened();
    ws.remove('D1');
    ws.restore('F1'); // it comes back as number 4
    const boxes = answerBoxes(checkAnalysis(python.analyses.found, { ...study, midline_px: null }), ws.edits.findings);
    expect(boxes.map((b) => [b.key, b.tag, b.kind])).toEqual([
      ['F1', '4', 'cited'],
      ['F2', '2', 'other'],
      ['F3', '3', 'other'],
    ]);
  });
});

describe('colours', () => {
  const linear = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  const light = (hex: string) => linear(hex).reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i]!, 0);
  const contrast = (a: string, b: string) => (Math.max(light(a), light(b)) + 0.05) / (Math.min(light(a), light(b)) + 0.05);
  const oklab = (hex: string) => {
    const [r, g, b] = linear(hex) as [number, number, number];
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
  };

  it('every kind has its own, readable under black and on the dark panels', () => {
    expect(Object.keys(COLORS)).toEqual([...FINDINGS]);
    for (const color of Object.values(COLORS)) {
      expect(contrast(color, '#000000')).toBeGreaterThan(4.5);
      expect(contrast(color, '#2b2d2e')).toBeGreaterThan(3);
    }
  });

  it('no two look the same', () => {
    const all = Object.values(COLORS).map(oklab);
    const apart = all.flatMap((a, i) => all.slice(i + 1).map((b) => 100 * Math.hypot(...a.map((c, k) => c - b[k]!))));
    expect(Math.min(...apart)).toBeGreaterThan(10);
  });
});
