import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import Result from '../src/components/Result.svelte';
import { checkAnalysis } from '../src/lib/client';
import { DISCLAIMER } from '../src/lib/contracts';
import { buildMockAnalysis, createMockClient, MOCK_PREFIX, SCENARIOS, type ScenarioId } from '../src/lib/mock';
import python from './fixtures/contracts.json';

function show(body: unknown, mock = false) {
  const { detector } = body as { detector: { width: number; height: number } };
  const analysis = checkAnalysis(body, detector.width, detector.height);
  return render(Result, { props: { analysis, question: 'Pertanyaan uji?', mock } }).body;
}
const mockBody = (id: ScenarioId) => buildMockAnalysis(id, 1000, 1200);

describe('flag', () => {
  it.each([
    ['not_located', 'Lokasi tidak ditemukan detektor'],
    ['not_cited', 'Perlu ditinjau'],
    ['detector_disagrees', 'Perlu ditinjau'],
    ['finding_mismatch', 'Perlu ditinjau'],
    ['side_mismatch', 'Perlu ditinjau'],
    ['zone_mismatch', 'Perlu ditinjau'],
    ['model_unsure', 'Perlu ditinjau'],
  ] as const)('%s is shown, before the answer', (reason, title) => {
    const html = show(python.analyses[reason]);
    expect(html).toContain(title);
    expect(html.indexOf('role="alert"')).toBeGreaterThan(-1);
    expect(html.indexOf(title)).toBeLessThan(html.indexOf('Pertanyaan uji?'));
  });

  it.each(['agree', 'agree_no'] as const)('%s has none', (name) => {
    expect(show(python.analyses[name])).not.toContain('role="alert"');
  });

  it('an invalid model answer is an error, not an answer', () => {
    const html = show(python.analyses.invalid);
    expect(html).toContain('Model tidak memberi jawaban yang sah');
    expect(html).toContain('Temuan detektor');
  });
});

describe('findings', () => {
  it('says which boxes the answer cites and which contradict it', () => {
    expect(show(python.analyses.agree).match(/Dirujuk jawaban/g)).toHaveLength(1);
    expect(show(python.analyses.agree).match(/Tidak dirujuk/g)).toHaveLength(2);
    expect(show(python.analyses.detector_disagrees)).toContain('Bertentangan dengan jawaban');
  });

  it('none found is not called normal', () => {
    expect(show(mockBody('no_findings'))).toContain('Ini tidak berarti foto normal');
  });
});

describe('mock', () => {
  const ids = Object.keys(SCENARIOS) as ScenarioId[];

  it.each(ids)('%s is valid and labelled as made up', (id) => {
    for (const [w, h] of [[1000, 1200], [37, 2999], [1, 1]] as const) {
      const { checked } = checkAnalysis(buildMockAnalysis(id, w, h), w, h);
      expect(checked.disclaimer).toBe(DISCLAIMER);
      if (checked.answer) expect(checked.answer.jawaban.startsWith(MOCK_PREFIX)).toBe(true);
    }
    expect(show(mockBody(id), true)).toContain('Jawaban contoh, bukan hasil nyata');
  });

  it('stops when cancelled', async () => {
    const stop = new AbortController();
    const pending = createMockClient(() => 'agree', 10_000).analyze({ image: new Blob(), question: 'x', width: 1, height: 1 }, stop.signal);
    stop.abort();
    await expect(pending).rejects.toThrow();
  });
});
