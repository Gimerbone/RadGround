/** Which boxes the film shows. */
import type { Analysis, DetectorOutput, Label } from './contracts';
import type { Box } from './geometry';
import { originOf, type DoctorFinding, type Origin } from './review';

export interface FilmBox {
  key: string;
  box: Box;
  /** Short name that is always on the box. */
  tag: string;
  /** null: drawn, no name yet. */
  label: Label | null;
  /**
   * original: the AI's own box, for comparison. cited: the answer rests on it. other: found by the
   * AI, but not part of this answer.
   */
  kind: Origin | 'pending' | 'original' | 'cited' | 'other';
}

export const PENDING_KEY = 'pending';

export const reviewBoxes = (
  findings: DoctorFinding[],
  ai: DetectorOutput | null,
  pending: Box | null,
  showOriginals: boolean,
  boxOf: (finding: DoctorFinding) => Box,
): FilmBox[] => [
  ...(showOriginals ? (ai?.findings ?? []) : []).map((f) => ({
    key: `ai-${f.id}`,
    box: f.box_xyxy_px as Box,
    tag: `AI ${f.id.slice(1)}`,
    label: f.label,
    kind: 'original' as const,
  })),
  ...findings.map((f) => ({
    key: f.id,
    box: boxOf(f),
    tag: f.id.slice(1),
    label: f.label,
    kind: originOf({ ...f, box: boxOf(f) }, ai),
  })),
  ...(pending ? [{ key: PENDING_KEY, box: pending, tag: 'Baru', label: null, kind: 'pending' as const }] : []),
];

/**
 * The question is answered from the AI's findings, so those are what the film shows with it. They
 * keep the numbers of the list, so that "2" is the same box everywhere.
 */
export const answerBoxes = ({ detector, checked }: Analysis, findings: DoctorFinding[]): FilmBox[] =>
  detector.findings.map((f) => ({
    key: f.id,
    box: f.box_xyxy_px as Box,
    tag: (findings.find((own) => own.aiId === f.id)?.id ?? f.id).slice(1),
    label: f.label,
    kind: checked.verdict === 'general' ? 'ai' : checked.boxes.some((box) => box.id === f.id) ? 'cited' : 'other',
  }));
