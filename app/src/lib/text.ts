/** Wording that more than one component needs, or that follows from data. */
import { leadOf, needsCheck, topLabels, type Case, type Filter } from './cases';
import { FINDINGS, type CheckedAnswer, type ClassScore, type Finding, type Label, type Level, type Levels, type Pointed, type Study } from './contracts';
import type { Origin } from './review';

/**
 * The big word above an answer. "Tidak ditemukan" and not "Tidak ada": only a doctor can say that.
 */
export const HEADING: Record<NonNullable<CheckedAnswer['verdict']>, string> = {
  found: 'Ditemukan',
  possible: 'Mungkin ada',
  not_found: 'Tidak ditemukan',
  cannot_judge: 'Tidak bisa dinilai',
  general: 'Jawaban AI',
};

const and = new Intl.ListFormat('id-ID');

export const headingOf = ({ verdict }: CheckedAnswer, about: Pointed[]): string =>
  about.length ? `Tentang kotak ${and.format(about.map((p) => `${p.number}`))}` : verdict === null ? 'Tidak ada jawaban' : HEADING[verdict];

export const NO_ANSWER_TEXT = 'AI tidak bisa menjawab ini. Coba tanyakan lagi, atau ubah pertanyaannya.';

/** What a suspicion is worth. The same words as in an answer (src/cxr/decision.py). */
export const worthText = ({ right, hints }: ClassScore): string => {
  const share = right === 0 ? 'tidak satu pun foto' : right === hints ? 'semua foto' : `sekitar ${Math.min(99, Math.max(1, Math.round((100 * right) / hints)))} dari 100 foto`;
  return `Saat diuji, dugaan seperti ini benar pada ${share}.`;
};

/** The numbers of the boxes that a question names, as in "Apa arti kotak 2 dan 3?". */
export const numbersIn = (question: string): number[] =>
  [...question.matchAll(/\b(?:kotak|box|temuan)\s+(?:nomor\s+|no\.?\s*)?(\d{1,4}(?:\s*(?:,|dan|&|and)\s*\d{1,4})*)\b/gi)].flatMap(([, run]) =>
    [...run!.matchAll(/\d+/g)].map(Number),
  );

/** The service names its versions. Saved reviews keep the name, so old boxes stay recognisable. */
export const isUntrained = (version: string | null | undefined): boolean => version?.includes('untrained') ?? false;

export const versionText = (version: string | null): string =>
  version === null ? 'belum tersedia' : isUntrained(version) ? `${version} (belum dilatih)` : version;

export const UNTRAINED_TEXT = {
  findings: 'AI belum dilatih. Temuannya hanya untuk mencoba aplikasi dan biasanya salah.',
  list: 'AI belum dilatih. Temuan dan urutannya hanya untuk mencoba aplikasi.',
};

export const sideText = (side: Finding['side']) => (side === 'tengah' ? 'garis tengah' : `${side} pasien`);
export const scoreText = (score: number) => score.toFixed(2).replace('.', ',');

export const placeText = (f: Pick<Finding, 'side' | 'zone'>) => `${sideText(f.side)}, zona ${f.zone}`;

export const ORIGIN_TEXT: Record<Origin, string> = {
  ai: 'Dari AI, belum diubah',
  ai_edited: 'Dari AI, diubah dokter',
  doctor: 'Ditambahkan dokter',
};

export const KIND_TEXT: Record<Study['kind'], string> = { dicom: 'DICOM', png: 'PNG', jpeg: 'JPEG' };

export const LEVEL_TEXT: Record<Level, string> = { high: 'Tinggi', medium: 'Sedang', low: 'Rendah' };

export const FILTER_TEXT: Record<Filter, string> = { all: 'Semua', open: 'Belum ditinjau', final: 'Selesai', check: 'Perlu dicek' };

export interface CaseText {
  /** What was found, by the doctor if there is a saved review, else by the AI. */
  summary: string;
  /** Who says so. null: nobody yet. */
  by: 'ai' | 'doctor' | null;
  state: string;
  /** What gives the case its place in the order. */
  place: string;
  /** Why someone has to look at this case. */
  check: string;
}

const PHASE_TEXT: Record<Case['state'], string> = { waiting: 'Menunggu', checking: 'Sedang diperiksa', done: 'Diperiksa AI', failed: 'Gagal diperiksa' };

/** No findings by the AI is never called normal. Only a doctor can say that. */
export function caseText(c: Case, levels: Levels): CaseText {
  const check = c.state === 'failed' ? c.problem : needsCheck(c) ? c.warnings.join(' ') : '';
  const lead = leadOf(c, levels);
  const ai = lead ? `AI ${scoreText(lead.score)}` : '';
  if (c.review) {
    const { status, labels } = c.review;
    const nothing = status === 'final' ? 'Normal, tidak ada temuan' : 'Belum ada temuan';
    const state = status === 'final' ? 'Selesai, oleh dokter' : 'Draf dokter';
    return { summary: labels.join(', ') || nothing, by: 'doctor', state, place: ai, check };
  }
  if (!c.ai) return { summary: '', by: null, state: c.state === 'done' ? 'Belum ditinjau' : PHASE_TEXT[c.state], place: '', check };
  const found = topLabels(c, levels).join(', ');
  const maybe = c.hints?.length ? `ungkin ${c.hints.join(', ')}` : '';
  return {
    summary: maybe ? (found ? `${found}; m${maybe}` : `M${maybe}`) : found || 'AI tidak menemukan kelainan',
    by: 'ai',
    state: ai ? `${ai}, ${c.ai.findings.length} temuan` : 'Diperiksa AI',
    place: lead?.level ? `Prioritas ${LEVEL_TEXT[lead.level].toLowerCase()}` : '',
    check,
  };
}

const timeOfDay = new Intl.DateTimeFormat('id-ID', { hour: '2-digit', minute: '2-digit' });
const dayAndTime = new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const wholeDay = new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', year: 'numeric' });

export function whenText(iso: string, now = new Date()): string {
  const time = new Date(iso);
  return (time.toDateString() === now.toDateString() ? timeOfDay : dayAndTime).format(time);
}

/** For files, which may be years old. */
export function dateText(time: number, now = new Date()): string {
  const date = new Date(time);
  if (date.toDateString() === now.toDateString()) return `Hari ini ${timeOfDay.format(date)}`;
  return (date.getFullYear() === now.getFullYear() ? dayAndTime : wholeDay).format(date);
}

/**
 * Indonesian words that also find a name in the search box. The names themselves stay as the
 * dataset writes them. Same list as `_ALIASES` in src/cxr/labels.py.
 */
export const ALIASES: Record<Label, string[]> = {
  'Aortic enlargement': ['pembesaran aorta', 'pelebaran aorta', 'aorta melebar', 'aorta membesar'],
  Atelectasis: ['atelektasis'],
  Calcification: ['kalsifikasi'],
  Cardiomegaly: ['kardiomegali', 'pembesaran jantung', 'jantung membesar'],
  Consolidation: ['konsolidasi'],
  ILD: ['interstitial lung disease', 'penyakit paru interstisial'],
  Infiltration: ['infiltrasi', 'infiltrat'],
  'Lung Opacity': ['opasitas paru', 'paru-paru opacity', 'opasitas', 'opacity'],
  'Nodule/Mass': ['nodul/massa', 'nodule/massa', 'nodul', 'nodule', 'massa', 'mass'],
  'Other lesion': ['lesi lain', 'lesi lainnya'],
  'Pleural effusion': ['efusi pleura', 'cairan pleura'],
  'Pleural thickening': ['penebalan pleura'],
  Pneumothorax: ['pneumotoraks', 'pneumothoraks', 'pneumotorax'],
  'Pulmonary fibrosis': ['fibrosis paru', 'fibrosis pulmonal'],
};

export function searchLabels(query: string): Label[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return FINDINGS.filter((label) => {
    const names = [label.toLowerCase(), ...ALIASES[label]];
    return words.every((word) => names.some((name) => name.includes(word)));
  });
}

/** How long an answer takes, and why. */
export const WAIT_TEXT = {
  cold: 'Biasanya 3 sampai 10 detik. Pertanyaan pertama lebih lama, karena AI disiapkan dulu.',
  loading: 'AI masih disiapkan, jadi jawaban ini bisa lebih lama.',
  ready: 'Biasanya 3 sampai 10 detik.',
} as const;

export const EXAMPLE_QUESTIONS = [
  'Kelainan apa yang tampak pada foto ini?',
  'Apakah ada efusi pleura?',
  'Apakah ada kelainan pada parenkim paru kanan?',
  'Organ apa yang ada di bagian tengah dada?',
  'Apa perbedaan konsolidasi dan atelektasis?',
];

export const POINTED_QUESTIONS = ['Jelaskan temuan ini.', 'Apa arti temuan ini?', 'Apa saja kemungkinan penyebabnya?'];

export const SHORTCUTS: [string, string][] = [
  ['Buka berkas', 'Ctrl O'],
  ['Cari berkas di beranda', 'Ctrl F'],
  ['Simpan draf', 'Ctrl S'],
  ['Urungkan, ulangi', 'Ctrl Z, Ctrl Y'],
  ['Pilih dan ubah kotak', 'V'],
  ['Tambah temuan', 'N'],
  ['Geser foto', 'H'],
  ['Kecerahan dan kontras', 'W'],
  ['Balik hitam-putih', 'X'],
  ['Perbesar, perkecil', '+, -'],
  ['Seluruh foto, ukuran asli', 'F, 1'],
  ['Temuan asli AI', 'A'],
  ['Rincian berkas', 'I'],
  ['Geser kotak terpilih', 'Panah'],
  ['Geser lebih jauh', 'Shift Panah'],
  ['Hapus kotak terpilih', 'Delete'],
  ['Batalkan, lepas pilihan', 'Esc'],
  ['Buka folder', 'Ctrl Shift O'],
  ['Daftar foto', 'L'],
  ['Foto sebelumnya, berikutnya', 'Page Up, Page Down'],
];
