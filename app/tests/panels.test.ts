import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import AskPanel from '../src/components/AskPanel.svelte';
import FindingsPanel from '../src/components/FindingsPanel.svelte';
import SaveBar from '../src/components/SaveBar.svelte';
import { checkAnalysis } from '../src/lib/client';
import type { Classification, Description, DetectorOutput, Pointed, Study } from '../src/lib/contracts';
import type { Desktop } from '../src/lib/desktop';
import { startHistory } from '../src/lib/history';
import { addAiFindings, EMPTY } from '../src/lib/review';
import { UNTRAINED_TEXT } from '../src/lib/text';
import { Workspace } from '../src/lib/workspace.svelte';
import python from './fixtures/contracts.json';

type Case = keyof typeof python.analyses;

function workspace(name: Case = 'found') {
  const ai = python.analyses[name].detector as DetectorOutput;
  const study: Study = {
    study_id: 'a'.repeat(64),
    kind: 'dicom',
    width: ai.width,
    height: ai.height,
    midline_px: ai.midline_px,
    warnings: ['Foto ini tampaknya bukan tampak depan.'],
    tag_groups: [{ title: 'Pasien', tags: [{ tag: '(0010,0010)', name: 'Nama', value: 'RAHASIA' }] }],
    all_tags: [],
    review: null,
  };
  const ws = new Workspace({} as Desktop);
  ws.current = { file: new Blob(), name: 'RAHASIA.dcm', url: '', study };
  ws.ai = ai;
  ws.detect = 'done';
  ws.history = startHistory(addAiFindings(EMPTY, ai, 1));
  return ws;
}
const noop = () => {};
const findings = (ws: Workspace) =>
  render(FindingsPanel, { props: { ws, drawing: false, onadd: noop, onaddmiddle: noop, onreveal: noop, onask: noop, onrestart: noop } }).body;

function answer(name: Case) {
  const ws = workspace(name);
  ws.models = { detector: 'd', classifier: 'c', vlm: 'm' };
  const { analysis, about } = { analysis: checkAnalysis(python.analyses[name], ws.current!.study), about: [] as Pointed[] };
  if (name.startsWith('about'))
    for (const box of analysis.checked.boxes) about.push({ number: Number(box.id.slice(1)), label: box.label, box_xyxy_px: box.box_xyxy_px });
  ws.answer = { question: 'Pertanyaan uji?', about, analysis };
  return render(AskPanel, { props: { ws, onrestart: noop } }).body;
}
/** What the doctor reads, without the markup. */
const read = (html: string) => html.replace(/<!--.*?-->|<[^>]+>/g, '').replace(/\s+/g, ' ');

describe('answer', () => {
  it.each([
    ['found', 'Ditemukan', false],
    ['nothing_added', 'Ditemukan', false],
    ['region_found', 'Ditemukan', false],
    ['possible_too', 'Ditemukan', false], // a suspicion next to boxes changes nothing
    ['not_found', 'Tidak ditemukan', false],
    ['region_not_found', 'Tidak ditemukan', false],
    ['possible', 'Mungkin ada', true],
    ['cannot_judge', 'Tidak bisa dinilai', true],
    ['general', 'Jawaban AI', false],
    ['look', 'Jawaban AI', true],
    ['advice', 'Jawaban AI', true],
    ['about_box', 'Tentang kotak 1', false],
    ['about_boxes', 'Tentang kotak 2 dan 4', true],
    ['no_answer', 'Tidak ada jawaban', false],
  ] as const)('%s: one heading, "%s"', (name, heading, warns) => {
    const html = answer(name);
    expect(html.match(/class="status/g)).toHaveLength(1);
    expect(read(html)).toContain(`Pertanyaan uji? ${heading} `);
    expect(html.includes('role="alert"')).toBe(warns);
  });

  it('is one paragraph, with what it is worth at its end', () => {
    const { text, note } = python.analyses.not_found.checked;
    expect(read(answer('not_found'))).toContain(`${text} ${note}`);
    expect(note).toContain('melewatkan Pulmonary fibrosis pada sekitar 65 dari 100 foto');
    expect(read(answer('no_answer'))).toContain('AI tidak bisa menjawab ini.');
  });

  it.each(Object.keys(python.analyses) as Case[])('%s: nobody has to know which models work here', (name) => {
    expect(read(answer(name))).not.toMatch(/medgemma|kotak ai\b(?! seperti)|penanda|klasifikasi|model/i);
  });

  it('says that it does not know the changes of the doctor', () => {
    const ws = workspace();
    ws.models = { detector: 'd', classifier: 'c', vlm: 'm' };
    ws.answer = { question: 'Uji?', about: [], analysis: checkAnalysis(python.analyses.found, ws.current!.study) };
    const panel = () => render(AskPanel, { props: { ws, onrestart: noop } }).body;
    expect(panel()).not.toContain('temuan asli AI');
    ws.remove('D3');
    expect(panel()).toContain('temuan asli AI, belum perubahan Anda');
  });

  it('offers every box to point to, and questions that fit', () => {
    const ws = workspace();
    ws.models = { detector: 'd', classifier: 'c', vlm: 'm' };
    const panel = () => render(AskPanel, { props: { ws, onrestart: noop } }).body;
    expect(panel().match(/aria-pressed="false"/g)).toHaveLength(3);
    expect(panel()).toContain('aria-label="Kotak 2, Cardiomegaly"');
    expect(panel()).toContain('Apa saja penyebab pembesaran jantung?');
    ws.point('D2');
    expect(panel().match(/aria-pressed="true"/g)).toHaveLength(1);
    expect(panel()).toContain('Jelaskan temuan ini.');
    expect(panel()).not.toContain('penyebab pembesaran jantung');
  });

  it('is switched off with an explanation while there is no model', () => {
    const html = render(AskPanel, { props: { ws: workspace(), onrestart: noop } }).body;
    expect(html).toContain('Tanya jawab belum tersedia');
    expect(html).toMatch(/<textarea[^>]*disabled/);
  });
});

describe('finding list', () => {
  it('shows a score only for what the AI really scored', () => {
    const ws = workspace();
    expect(findings(ws).match(/Skor AI/g)).toHaveLength(3);
    ws.change('D1', { box: [0, 0, 50, 50] });
    const html = findings(ws);
    expect(html.match(/Skor AI/g)).toHaveLength(2);
    expect(html).toContain('Dari AI, diubah dokter');
    ws.preview = { id: 'D2', box: [1, 1, 60, 60] };
    expect(findings(ws).match(/Skor AI/g)).toHaveLength(1); // already while dragging
  });

  it('lists removed AI findings with a way back', () => {
    const ws = workspace();
    ws.remove('D1');
    expect(findings(ws)).toContain('Pulihkan Pleural effusion');
  });

  it('shows warnings, but nothing that names the patient', () => {
    const html = findings(workspace());
    expect(html).toContain('bukan tampak depan');
    expect(html).not.toContain('RAHASIA');
  });

  it('says it when the AI found nothing, without calling it normal', () => {
    const ws = workspace();
    ws.ai = { ...ws.ai!, findings: [] };
    ws.history = startHistory(EMPTY);
    expect(findings(ws)).toContain('Ini tidak berarti foto normal');
  });
});

describe('classification of the whole picture', () => {
  const classified = () => {
    const ws = workspace();
    ws.classes = structuredClone(python.classification) as Classification;
    ws.classify = 'done';
    return ws;
  };
  const labels = (html: string) => [...html.matchAll(/class="name[^>]*>([^<]+)<\/span> <span class="bar/g)].map((m) => m[1]);

  it('lists the kinds without a box: the suspicion first, then the highest scores', () => {
    const shown = labels(findings(classified()));
    expect(shown.slice(0, 3)).toEqual(['Atelectasis', 'Lung Opacity', 'Pleural thickening']);
    expect(shown).toHaveLength(11); // the other three have a box, and its score
  });

  it('a suspicion is said above the list, with what it is worth', () => {
    const text = read(findings(classified()));
    expect(text).toMatch(/Kemungkinan Atelectasis\. .*lokasinya belum dapat ditandai dengan kotak\. .*Saat diuji, dugaan serupa benar pada sekitar 32 dari 100 foto\./);
  });

  it('never says "nothing found" next to a suspicion, or before everything was looked at', () => {
    const ws = classified();
    ws.ai = { ...ws.ai!, findings: [] };
    ws.history = startHistory(EMPTY);
    expect(findings(ws)).not.toContain('Tidak ada temuan');
    for (const f of ws.classes!.findings) f.possible = false;
    expect(findings(ws)).toContain('Tidak ada temuan yang dapat ditandai dengan kotak. Ini tidak berarti foto normal.');
    ws.classify = 'running';
    expect(findings(ws)).not.toContain('Tidak ada temuan');
  });

  it('is left out without a classifier, and a failure can be tried again', () => {
    const ws = workspace();
    ws.classify = 'no_model';
    expect(findings(ws)).not.toContain('Peluang jenis temuan lain');
    ws.classify = 'failed';
    ws.classifyProblem = { message: 'Rusak.', detail: '', restart: false };
    expect(findings(ws)).toContain('AI gagal memeriksa kemungkinan temuan lain. Rusak.');
    expect(findings(ws)).toContain('Coba lagi');
  });
});

describe('the photo in words', () => {
  const described = (state: Workspace['describe'], description = python.description as Description | null) => {
    const ws = workspace();
    ws.describe = state;
    ws.description = state === 'done' ? description : null;
    return ws;
  };

  it('shows every part with its name, and that it needs to be confirmed', () => {
    const text = read(findings(described('done')));
    for (const { text: said } of python.description.parts) expect(text).toContain(said);
    expect(text).toMatch(/Deskripsi foto .*Paru: .*Pleura dan diafragma: .*Jantung dan mediastinum: .*Tulang dan jaringan lunak: /);
    expect(text).toContain('Ditulis AI dan bisa keliru. Mohon dikonfirmasi pada foto.');
    expect(text).not.toMatch(/medgemma|belum diuji/i);
  });

  it('says what is going on while there is none', () => {
    expect(findings(described('idle'))).not.toContain('Deskripsi foto');
    for (const state of ['waiting', 'running'] as const) expect(findings(described(state))).toContain('AI sedang membaca foto');
    expect(findings(described('no_room'))).toContain('Buat deskripsi');
    expect(findings(described('done', { image_id: 'x', vlm: 'm', parts: [] }))).toContain('AI tidak dapat mendeskripsikan foto ini.');
    const ws = described('failed');
    ws.describeProblem = { message: 'Rusak.', detail: '', restart: false };
    expect(findings(ws)).toContain('Deskripsi foto gagal dibuat. Rusak.');
  });

  it('stays folded for the next photo when the doctor folds it', () => {
    const ws = described('done');
    expect(findings(ws)).toMatch(/<details open/);
    ws.descriptionOpen = false;
    expect(findings(ws)).not.toMatch(/<details open/);
  });
});

describe('save state', () => {
  const bar = (ws: Workspace) => render(SaveBar, { props: { ws, onfinish: noop, onrestart: noop } }).body;

  it('tells saved from unsaved', () => {
    const ws = workspace();
    expect(bar(ws)).toContain('Perubahan belum disimpan');
    const clean = new Workspace({} as Desktop);
    expect(bar(clean)).toContain('Belum ada tinjauan tersimpan');
    clean.saved = { revision: 2, at: new Date().toISOString(), status: 'final', reviewer: 'dr. A' };
    expect(bar(clean)).toMatch(/Selesai ditinjau, dr\. A/);
  });
});

describe('untrained models', () => {
  const old = 'mm-gdino-t-untrained-20261229';
  it('old boxes keep their warning after a switch to a trained model', () => {
    const ws = workspace();
    ws.models = { detector: 'mm-gdino-t-fold0-fold1-20261229', classifier: null, vlm: null };
    expect(findings(ws)).not.toContain(UNTRAINED_TEXT.findings);
    ws.ai = { ...ws.ai!, detector: old };
    expect(findings(ws)).toContain(UNTRAINED_TEXT.findings);
  });
});
