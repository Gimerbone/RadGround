/** Wording that more than one component needs, or that follows from data. */
import { leadOf, needsCheck, topLabels, type Case, type Filter } from './cases';
import { FINDINGS, type CheckedAnswer, type ClassScore, type Finding, type Label, type Level, type Levels, type Study, type VlmAnswer } from './contracts';
import type { Origin } from './review';

const FLAG_EXPLANATION: Record<NonNullable<CheckedAnswer['flag_reason']>, string> = {
  contradicts_itself: 'Status dan kalimat jawaban model saling bertentangan. Jangan dipakai.',
  not_located: 'Jawaban menyatakan ada, tetapi detektor tidak menemukan lokasinya.',
  not_cited: 'Jawaban menyatakan ada tanpa merujuk kotak, padahal detektor punya temuan yang sesuai.',
  detector_disagrees: 'Jawaban menyatakan tidak ada, tetapi detektor menemukannya.',
  finding_mismatch: 'Jawaban menyebut temuan yang tidak ada pada kotak yang dirujuk.',
  zone_mismatch: 'Tinggi (atas/bawah) yang disebut jawaban berbeda dari kotak yang dirujuk.',
  side_mismatch: 'Sisi yang disebut jawaban berbeda dari sisi kotak yang dirujuk.',
  model_unsure: 'Model tidak yakin dengan jawabannya.',
  explanation_disagrees: 'Penjelasan MedGemma berlawanan dengan kotak AI. Jawabannya tetap mengikuti kotak.',
  possible: 'Klasifikasi seluruh foto mencurigainya, tetapi tidak ada kotak. AI tidak tahu lokasinya, jadi periksa sendiri fotonya.',
  cannot_judge: 'AI penanda jarang atau tidak pernah menemukan jenis ini. Tidak ada kotak bukan berarti tidak ada kelainan.',
  not_checked: 'Pertanyaan ini di luar 14 jenis temuan AI penanda, jadi jawaban MedGemma tidak bisa dicocokkan dengan kotak.',
  unsupported: 'Jawaban MedGemma menyebut temuan yang tidak punya kotak AI.',
  denies_box: 'Jawaban MedGemma menyangkal temuan yang punya kotak AI.',
  advice: 'Kegawatan, pengobatan, dan pemeriksaan lanjutan adalah keputusan dokter, bukan AI.',
};

export function flagOf(checked: CheckedAnswer): { title: string; explanation: string } | null {
  if (checked.flag === null || checked.flag_reason === null) return null;
  return {
    title: checked.flag.charAt(0).toUpperCase() + checked.flag.slice(1),
    explanation: FLAG_EXPLANATION[checked.flag_reason],
  };
}

/**
 * The big word above an answer. A model that contradicts itself has not said either. When the
 * boxes decide, "Tidak ditemukan" and not "Tidak ada": only a doctor can say that.
 */
export const headingOf = ({ answer, free, flag_reason, decided_by }: CheckedAnswer) =>
  free !== null
    ? 'Jawaban MedGemma'
    : answer === null
    ? 'Tidak ada jawaban'
    : flag_reason === 'contradicts_itself'
      ? 'Tidak jelas'
      : flag_reason === 'possible'
        ? 'Mungkin ada'
      : (decided_by === 'boxes' ? BOXES_TEXT : STATUS_TEXT)[answer.status];

const BOXES_TEXT: Record<VlmAnswer['status'], string> = {
  ada: 'Ditemukan',
  tidak_ada: 'Tidak ditemukan',
  tidak_yakin: 'Tidak bisa dinilai',
};

export const decidedText = ({ decided_by, hints, free }: CheckedAnswer): string =>
  free !== null ? 'Kata-kata model bahasa, bukan dari kotak AI. Bisa salah, juga untuk pengetahuan umum.' : decided_by === 'model' ? 'Dijawab MedGemma, tanpa kotak AI' : hints.length ? 'Ditentukan dari kotak dan klasifikasi AI' : 'Ditentukan dari kotak AI';

/** What "no box" is worth. */
export const hitRateText = ({ label, region, found, images }: CheckedAnswer['hit_rates'][number]) =>
  region !== null
    ? `Saat diuji, AI penanda menemukan kelainan di ${region} pada ${found} dari ${images} foto yang memilikinya.`
    : label === null
    ? `Saat diuji, AI penanda menemukan sesuatu pada ${found} dari ${images} foto yang ada kelainannya.`
    : `Saat diuji, AI penanda menemukan ${label} pada ${found} dari ${images} foto yang memilikinya.`;

/** What a suspicion is worth. */
export const hintRateText = ({ label, right, hints }: ClassScore) =>
  `Saat diuji, ${Math.round((100 * right) / hints)}% dugaan ${label} seperti ini benar (${right} dari ${hints}).`;

export const CLASS_MARK = { boxed: 'Ada kotak AI', possible: 'Mungkin ada, tanpa kotak' } as const;

const STATUS_TEXT: Record<VlmAnswer['status'], string> = {
  ada: 'Ada',
  tidak_ada: 'Tidak ada',
  tidak_yakin: 'Tidak yakin',
};

/**
 * cited: the answer points at this box. disputed: the checker shows it because the answer
 * says otherwise. other: found by the detector, but not part of this answer.
 */
export type Role = 'cited' | 'disputed' | 'other';

export function roleOf(id: string, checked: CheckedAnswer): Role {
  if (checked.answer?.temuan_id.includes(id)) return 'cited';
  return checked.boxes.some((box) => box.id === id) ? 'disputed' : 'other';
}

export const ROLE_TEXT: Record<Role, string> = {
  cited: 'Dirujuk jawaban',
  disputed: 'Bertentangan dengan jawaban',
  other: 'Tidak dirujuk jawaban',
};

/** The service names its versions. Saved reviews keep the name, so old boxes stay recognisable. */
export const isUntrained = (version: string | null | undefined): boolean => version?.includes('untrained') ?? false;

export const versionText = (version: string | null): string =>
  version === null ? 'belum tersedia' : isUntrained(version) ? `${version} (belum dilatih)` : version;

export const UNTRAINED_TEXT = {
  findings: 'Model penanda belum dilatih. Kotak AI ini hanya untuk mencoba aplikasi dan biasanya salah.',
  list: 'Model penanda belum dilatih. Temuan dan urutan AI hanya untuk mencoba aplikasi.',
  ask: 'Model bahasa belum dilatih khusus untuk aplikasi ini, jadi penjelasannya bisa keliru.',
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
  Pneumothorax: ['pneumotoraks'],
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
  cold: 'Biasanya 3 sampai 10 detik. Pertanyaan pertama lebih lama, karena model disiapkan dulu.',
  loading: 'Model bahasa masih disiapkan, jadi jawaban ini bisa lebih lama.',
  ready: 'Biasanya 3 sampai 10 detik.',
} as const;

export const EXAMPLE_QUESTIONS = [
  'Kelainan apa yang tampak pada foto ini?',
  'Apakah ada efusi pleura?',
  'Apakah ada kelainan pada parenkim paru kanan?',
  'Organ apa yang ada di bagian tengah dada?',
  'Apa perbedaan konsolidasi dan atelektasis?',
];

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
  ['Kotak asli AI', 'A'],
  ['Rincian berkas', 'I'],
  ['Geser kotak terpilih', 'Panah'],
  ['Geser lebih jauh', 'Shift Panah'],
  ['Hapus kotak terpilih', 'Delete'],
  ['Batalkan, lepas pilihan', 'Esc'],
  ['Buka folder', 'Ctrl Shift O'],
  ['Daftar foto', 'L'],
  ['Foto sebelumnya, berikutnya', 'Page Up, Page Down'],
];
