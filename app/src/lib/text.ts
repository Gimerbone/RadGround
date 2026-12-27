/** What the screen says about a result. */
import type { CheckedAnswer, Finding, VlmAnswer } from './contracts';

const FLAG_EXPLANATION: Record<NonNullable<CheckedAnswer['flag_reason']>, string> = {
  not_located: 'Jawaban menyatakan ada, tetapi detektor tidak menemukan lokasinya.',
  not_cited: 'Jawaban menyatakan ada tanpa merujuk kotak, padahal detektor punya temuan yang sesuai.',
  detector_disagrees: 'Jawaban menyatakan tidak ada, tetapi detektor menemukannya.',
  finding_mismatch: 'Jawaban menyebut temuan yang tidak ada pada kotak yang dirujuk.',
  zone_mismatch: 'Tinggi (atas/bawah) yang disebut jawaban berbeda dari kotak yang dirujuk.',
  side_mismatch: 'Sisi yang disebut jawaban berbeda dari sisi kotak yang dirujuk.',
  model_unsure: 'Model tidak yakin dengan jawabannya.',
};

export function flagOf(checked: CheckedAnswer): { title: string; explanation: string } | null {
  if (checked.flag === null || checked.flag_reason === null) return null;
  return {
    title: checked.flag.charAt(0).toUpperCase() + checked.flag.slice(1),
    explanation: FLAG_EXPLANATION[checked.flag_reason],
  };
}

export const STATUS_TEXT: Record<VlmAnswer['status'], string> = {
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
  other: 'Tidak dirujuk',
};

export const sideText = (side: Finding['side']) => (side === 'tengah' ? 'garis tengah' : `${side} pasien`);
export const scoreText = (score: number) => score.toFixed(2).replace('.', ',');

export const EXAMPLE_QUESTIONS = [
  'Apakah ada efusi pleura?',
  'Apakah ada pembesaran jantung?',
  'Kelainan apa yang tampak pada foto ini?',
  'Di mana letak nodul?',
];
