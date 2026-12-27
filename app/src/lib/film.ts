/** Which boxes the film shows. */
import type { Analysis, DetectorOutput } from './contracts';
import type { Box } from './geometry';
import { originOf, type DoctorFinding, type Origin } from './review';
import { roleOf, type Role } from './text';

export interface FilmBox {
  key: string;
  box: Box;
  /** Short name that is always on the box. */
  tag: string;
  label: string;
  /** pending: drawn, no name yet. original: the AI's own box, for comparison. */
  kind: Origin | Role | 'pending' | 'original';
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
  ...(pending ? [{ key: PENDING_KEY, box: pending, tag: 'Baru', label: 'pilih jenis temuan', kind: 'pending' as const }] : []),
];

/** The question is answered from the AI's findings, so those are what the film shows with it. */
export const answerBoxes = ({ detector, checked }: Analysis): FilmBox[] =>
  detector.findings.map((f) => ({
    key: f.id,
    box: f.box_xyxy_px as Box,
    tag: f.id,
    label: f.label,
    kind: roleOf(f.id, checked),
  }));
