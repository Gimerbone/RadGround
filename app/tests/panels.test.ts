import { render } from 'svelte/server';
import { describe, expect, it } from 'vitest';
import AskPanel from '../src/components/AskPanel.svelte';
import FindingsPanel from '../src/components/FindingsPanel.svelte';
import SaveBar from '../src/components/SaveBar.svelte';
import { checkAnalysis } from '../src/lib/client';
import type { Classification, DetectorOutput, Study } from '../src/lib/contracts';
import type { Desktop } from '../src/lib/desktop';
import { startHistory } from '../src/lib/history';
import { addAiFindings, EMPTY } from '../src/lib/review';
import { UNTRAINED_TEXT } from '../src/lib/text';
import { Workspace } from '../src/lib/workspace.svelte';
import python from './fixtures/contracts.json';

type Case = keyof typeof python.analyses;

function workspace(name: Case = 'agree') {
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
  render(FindingsPanel, { props: { ws, drawing: false, onadd: noop, onaddmiddle: noop, onreveal: noop, onrestart: noop } }).body;

function answer(name: Case) {
  const ws = workspace(name);
  ws.models = { detector: 'd', classifier: 'c', vlm: 'm' };
  ws.answer = { question: 'Pertanyaan uji?', analysis: checkAnalysis(python.analyses[name], ws.current!.study) };
  return render(AskPanel, { props: { ws, onrestart: noop } }).body;
}

describe('answer', () => {
  it.each([
    ['not_located', 'Lokasi tidak ditemukan detektor'],
    ['not_cited', 'Perlu ditinjau'],
    ['detector_disagrees', 'Perlu ditinjau'],
    ['finding_mismatch', 'Perlu ditinjau'],
    ['side_mismatch', 'Perlu ditinjau'],
    ['zone_mismatch', 'Perlu ditinjau'],
    ['model_unsure', 'Perlu ditinjau'],
    ['contradicts_itself', 'Perlu ditinjau'],
    ['explanation_disagrees', 'Perlu ditinjau'],
    ['cannot_judge', 'Perlu ditinjau'],
    ['possible', 'Perlu ditinjau'],
    ['not_checked', 'Perlu ditinjau'],
    ['unsupported', 'Perlu ditinjau'],
    ['denies_box', 'Perlu ditinjau'],
    ['advice', 'Perlu ditinjau'],
  ] as const)('%s: the flag comes before the answer', (reason, title) => {
    const html = answer(reason);
    expect(html).toContain('role="alert"');
    expect(html).toContain(title);
    expect(html.indexOf(title)).toBeLessThan(html.lastIndexOf('Pertanyaan uji?'));
  });

  it.each(['agree', 'agree_no', 'boxes_yes', 'boxes_no', 'region_yes', 'region_no', 'free'] as const)('%s has no flag', (name) => expect(answer(name)).not.toContain('role="alert"'));

  it('a model that contradicts itself gets no big "Ada"', () => {
    expect(answer('agree')).toMatch(/class="status[^>]*>Ada</);
    expect(answer('contradicts_itself')).toMatch(/class="status[^>]*>Tidak jelas</);
  });

  it('says who decided, and a "no" of the boxes never sounds like a finding of a doctor', () => {
    const headed = (name: Case, heading: string) => expect(answer(name)).toMatch(new RegExp(`class="status[^>]*>${heading}<`));
    headed('boxes_yes', 'Ditemukan');
    headed('boxes_no', 'Tidak ditemukan');
    headed('cannot_judge', 'Tidak bisa dinilai');
    headed('explanation_disagrees', 'Ditemukan'); // the explanation does not change what the boxes say
    expect(answer('boxes_yes')).toContain('Ditentukan dari kotak AI');
    expect(answer('agree')).toContain('Dijawab MedGemma, tanpa kotak AI');
  });

  it.each(['free', 'not_checked', 'unsupported', 'denies_box', 'advice'] as const)('%s: a free answer always says whose it is and that it can be wrong', (name) => {
    const html = answer(name);
    expect(html).toMatch(/class="status[^>]*>Jawaban MedGemma</);
    expect(html).toContain('bukan dari kotak AI. Bisa salah');
    expect(html).not.toMatch(/Ditemukan|Tidak ada<|dirujuk jawaban/i);
  });

  it('a free answer is shown as it is, and none is an error', () => {
    expect(answer('free')).toContain('Di tengah dada terdapat jantung.');
    expect(answer('free_invalid')).toContain('Model tidak memberi jawaban yang sah');
  });

  it('a question about one region names what lies outside, and what "no box" there is worth', () => {
    expect(answer('region_yes')).toContain('Temuan lain pada foto: Pleural effusion');
    expect(answer('region_no')).toContain('menemukan kelainan di parenkim paru pada 771 dari 1749 foto');
  });

  it('says what "no box" is worth', () => {
    expect(answer('boxes_no')).toContain('AI penanda menemukan Pulmonary fibrosis pada 288 dari 826 foto');
    expect(answer('cannot_judge')).toContain('AI penanda menemukan Pneumothorax pada 0 dari 47 foto');
    expect(answer('boxes_yes')).not.toContain('Saat diuji');
  });

  it('a suspicion is "Mungkin ada", with what it is worth and that nobody knows where', () => {
    const html = answer('possible');
    expect(html).toMatch(/class="status[^>]*>Mungkin ada</);
    expect(html).toContain('Ditentukan dari kotak dan klasifikasi AI');
    expect(html).toContain('32% dugaan Atelectasis seperti ini benar (27 dari 85)');
    expect(html).toContain('AI tidak tahu lokasinya');
    expect(html).not.toContain('Penjelasan MedGemma');
  });

  it('a suspicion next to boxes does not change "Ditemukan"', () => {
    const html = answer('possible_too');
    expect(html).toMatch(/class="status[^>]*>Ditemukan</);
    expect(html).toContain('Mungkin juga ada Atelectasis');
    expect(html).not.toContain('role="alert"');
  });

  it('an invalid model answer is not an answer', () => expect(answer('invalid')).toContain('Model tidak memberi jawaban yang sah'));

  it('says which findings it cites and which contradict it', () => {
    expect(answer('agree').match(/Dirujuk jawaban/g)).toHaveLength(1);
    expect(answer('detector_disagrees')).toContain('Bertentangan dengan jawaban');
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

  it('shows the suspicion first, then the highest scores, and what has a box', () => {
    const html = findings(classified());
    expect(labels(html)).toEqual(['Atelectasis', 'Pleural effusion', 'Cardiomegaly', 'Nodule/Mass', 'Lung Opacity']);
    expect(html.match(/Mungkin ada, tanpa kotak</g)).toHaveLength(1);
    expect(html.match(/Ada kotak AI/g)).toHaveLength(3);
    expect(html).toContain('Tampilkan semua 14 jenis');
    expect(html).toMatch(/Mungkin ada, tanpa kotak: <b[^>]*>Atelectasis</); // above the list too
  });

  it('never hides a suspicion', () => {
    const ws = classified();
    for (const f of ws.classes!.findings) Object.assign(f, { possible: f.score > 0.03, limit: 0.03 });
    ws.ai = { ...ws.ai!, findings: [] };
    expect(labels(findings(ws))).toHaveLength(13);
  });

  it('is left out without a classifier, and a failure can be tried again', () => {
    const ws = workspace();
    ws.classify = 'no_model';
    expect(findings(ws)).not.toContain('Klasifikasi');
    ws.classify = 'failed';
    ws.classifyProblem = { message: 'Rusak.', detail: '', restart: false };
    expect(findings(ws)).toContain('Klasifikasi gagal dibuat. Rusak.');
    expect(findings(ws)).toContain('Coba lagi');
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

  it('answers', () => {
    const ws = workspace();
    const panel = () => render(AskPanel, { props: { ws, onrestart: noop } }).body;
    ws.models = { detector: old, classifier: null, vlm: 'medgemma-1.5-4b-untrained-20261229' };
    expect(panel()).toContain(UNTRAINED_TEXT.ask);
    ws.models = { detector: old, classifier: null, vlm: 'ft-r2-20270105' };
    expect(panel()).not.toContain(UNTRAINED_TEXT.ask);
  });
});
