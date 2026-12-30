/** The doctor's version of the findings, next to the AI's version, which never changes. */
import type { DetectorOutput, Finding, Label, Review, ReviewInput } from './contracts';
import { patientSide, zone, type Box } from './geometry';

export interface DoctorFinding {
  id: string;
  label: Label;
  box: Box;
  note: string;
  aiId: string | null;
}

/** Everything that undo and "unsaved" cover. */
export interface Edits {
  findings: DoctorFinding[];
  note: string;
}

export const EMPTY: Edits = { findings: [], note: '' };

/** ai: as the AI gave it. ai_edited: from the AI, changed. doctor: added by the doctor. */
export type Origin = 'ai' | 'ai_edited' | 'doctor';

export const aiFindingOf = (finding: DoctorFinding, ai: DetectorOutput | null): Finding | undefined =>
  finding.aiId === null ? undefined : ai?.findings.find((f) => f.id === finding.aiId);

const sameBox = (a: readonly number[], b: readonly number[]) => a.every((value, i) => value === b[i]);

export function originOf(finding: DoctorFinding, ai: DetectorOutput | null): Origin {
  const source = aiFindingOf(finding, ai);
  if (!source) return 'doctor';
  return source.label === finding.label && sameBox(source.box_xyxy_px, finding.box) ? 'ai' : 'ai_edited';
}

/** AI findings that no entry of the doctor points to. */
export const removedFrom = (edits: Edits, ai: DetectorOutput | null): Finding[] =>
  (ai?.findings ?? []).filter((source) => !edits.findings.some((f) => f.aiId === source.id));

/** What stands on its box. */
export const numberOf = (id: string) => Number(id.slice(1));

/** Never reuses a number that undo or redo could bring back. */
export const freeId = (states: Edits[]): number =>
  1 + Math.max(0, ...states.flatMap((state) => state.findings.map((f) => numberOf(f.id))));

export const fromAi = (source: Finding, number: number): DoctorFinding => ({
  id: `D${number}`,
  label: source.label,
  box: [...source.box_xyxy_px],
  note: '',
  aiId: source.id,
});

export const addAiFindings = (edits: Edits, ai: DetectorOutput, first: number): Edits => ({
  ...edits,
  findings: [...edits.findings, ...ai.findings.map((source, i) => fromAi(source, first + i))],
});

export const fromReview = (review: Review): Edits => ({
  note: review.note,
  findings: review.findings.map((f) => ({ id: f.id, label: f.label, box: [...f.box_xyxy_px], note: f.note, aiId: f.ai_id })),
});

export interface ReviewFrame {
  width: number;
  height: number;
  midline_px: number | null;
}

export function buildReview(
  edits: Edits,
  frame: ReviewFrame,
  ai: DetectorOutput | null,
  save: { status: ReviewInput['status']; reviewer: string; baseRevision: number },
): ReviewInput {
  const { width, height, midline_px } = frame;
  return {
    base_revision: save.baseRevision,
    width,
    height,
    midline_px,
    status: save.status,
    reviewer: save.reviewer.trim(),
    note: edits.note,
    findings: edits.findings.map((f) => ({
      id: f.id,
      label: f.label,
      box_xyxy_px: f.box,
      side: patientSide(f.box, width, midline_px),
      zone: zone(f.box, height),
      note: f.note,
      ai_id: f.aiId,
    })),
    ai,
  };
}

export const sameEdits = (a: Edits, b: Edits): boolean => a === b || JSON.stringify(a) === JSON.stringify(b);
