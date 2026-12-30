import { describe, expect, it } from 'vitest';
import { FINDINGS, type Label } from '../src/lib/contracts';
import { suggest, suggestAbout, type Seen } from '../src/lib/suggest';

const seen = (found: [Label, string][] = [], possible: Label[] = [], ...asked: string[]): Seen => ({
  found: found.map(([label, side]) => ({ label, side })),
  possible,
  asked: asked.map((question) => ({ question, about: [] })),
});
const texts = (s: Seen, count = 5) => suggest(s, count).map((x) => x.text);
const EFFUSION: [Label, string] = ['Pleural effusion', 'kanan'];

describe('suggested questions', () => {
  it('a photo without findings gets the general ones', () => {
    expect(texts(seen())).toEqual([
      'Kelainan apa yang tampak pada foto ini?',
      'Apakah ada efusi pleura?',
      'Apakah ada kelainan pada parenkim paru kanan?',
      'Organ apa yang ada di bagian tengah dada?',
      'Apa perbedaan konsolidasi dan atelektasis?',
    ]);
  });

  it('what is on the photo comes first, with its colour', () => {
    const all = suggest(seen([EFFUSION, ['Cardiomegaly', 'tengah'], ['Nodule/Mass', 'kiri']], ['Atelectasis']), 5);
    expect(all).toEqual([
      { text: 'Kelainan apa yang tampak pada foto ini?', label: null },
      { text: 'Apakah ada atelektasis?', label: 'Atelectasis' },
      { text: 'Apa saja penyebab efusi pleura?', label: 'Pleural effusion' },
      { text: 'Apa saja penyebab pembesaran jantung?', label: 'Cardiomegaly' },
      { text: 'Apa perbedaan nodul dan massa?', label: 'Nodule/Mass' },
    ]);
  });

  it('asks about the lung on the side of a finding in the lung, not of one outside it', () => {
    expect(texts(seen([['Nodule/Mass', 'kiri']]))).toContain('Apakah ada kelainan pada parenkim paru kiri?');
    expect(texts(seen([['Pleural thickening', 'kiri']]))).toContain('Apakah ada kelainan pada parenkim paru kanan?');
  });

  it('what was asked is gone, however it was written, and another takes its place', () => {
    const after = texts(seen([], [], 'kelainan apa yang tampak pada foto ini', 'Ada efusi pleura kiri?'));
    expect(after).toHaveLength(5);
    expect(after.join()).not.toMatch(/Kelainan apa|ada efusi/);
    // Its causes are another question.
    expect(texts(seen([], ['Atelectasis'], 'Apa saja penyebab atelektasis?'))).toContain('Apakah ada atelektasis?');
  });

  it('follows up on the last question, also about something that is not there', () => {
    expect(texts(seen([EFFUSION], [], 'Kelainan apa yang tampak pada foto ini?', 'Apakah ada fibrosis paru?'), 3)).toEqual([
      'Apa perbedaan penyakit paru interstisial dan fibrosis paru?',
      'Apa saja penyebab efusi pleura?',
      'Apakah ada kelainan pada parenkim paru kanan?',
    ]);
    expect(texts(seen([EFFUSION], [], 'Apakah ada efusi pleura?'), 3)[0]).toBe('Apa saja penyebab efusi pleura?');
    expect(texts(seen([], [], 'Apakah ada pneumotoraks?'), 3)).toContain('Apa saja penyebab pneumotoraks?');
  });

  it('never twice the same, never one that was asked, for every finding', () => {
    for (const label of FINDINGS) {
      const asked: string[] = [];
      for (let turn = 0; turn < 12; turn++) {
        const now = texts(seen([[label, 'kiri']], ['Atelectasis', 'Consolidation'], ...asked), 5);
        expect(new Set(now).size).toBe(now.length);
        expect(now.filter((text) => asked.includes(text))).toEqual([]);
        expect(now.join()).not.toMatch(/undefined|\{\}/);
        if (!now.length) break;
        asked.push(now[0]!);
      }
      expect(asked.length).toBeGreaterThan(6);
    }
  });

  it('about boxes: only what was not asked about the same boxes', () => {
    const asked = [{ question: 'Jelaskan temuan ini.', about: [2] }];
    expect(suggestAbout([2], asked)).toHaveLength(2);
    expect(suggestAbout([1, 2], asked)).toHaveLength(3);
  });
});
