/**
 * Runtime schemas and types for what the service returns. They mirror src/cxr/contracts.py
 * (A, B) and src/cxr/checker.py (C). tests/contracts.test.ts compares them with fixtures that
 * the Python code generated.
 */
import * as v from 'valibot';
import { isInside, patientSide, zone, type Box } from './geometry';

export const FINDINGS = [
  'Aortic enlargement',
  'Atelectasis',
  'Calcification',
  'Cardiomegaly',
  'Consolidation',
  'ILD',
  'Infiltration',
  'Lung Opacity',
  'Nodule/Mass',
  'Other lesion',
  'Pleural effusion',
  'Pleural thickening',
  'Pneumothorax',
  'Pulmonary fibrosis',
] as const;

/** Always shown from here, so it cannot go missing with a bad response. */
export const DISCLAIMER = 'Prototipe riset. Bukan untuk diagnosis. Hasil harus ditinjau dokter.';

const finite = v.pipe(v.number(), v.finite());
const size = v.pipe(v.number(), v.integer(), v.minValue(1));

export const FindingSchema = v.strictObject({
  id: v.pipe(v.string(), v.regex(/^F[1-9]\d*$/)),
  label: v.picklist(FINDINGS),
  score: v.pipe(v.number(), v.minValue(0), v.maxValue(1)),
  box_xyxy_px: v.strictTuple([finite, finite, finite, finite]),
  side: v.picklist(['kanan', 'kiri', 'tengah']),
  zone: v.picklist(['atas', 'tengah', 'bawah']),
});

/** Contract A. */
export const DetectorOutputSchema = v.pipe(
  v.strictObject({
    image_id: v.string(),
    width: size,
    height: size,
    midline_px: v.optional(v.nullable(finite), null),
    findings: v.optional(v.array(FindingSchema), []),
  }),
  v.check((d) => new Set(d.findings.map((f) => f.id)).size === d.findings.length, 'finding IDs must be unique'),
  v.check((d) => d.midline_px === null || (0 < d.midline_px && d.midline_px < d.width), 'midline is outside the image'),
  v.check(
    (d) => d.findings.every((f) => isInside(f.box_xyxy_px as Box, d.width, d.height)),
    'box is empty, inverted or outside the image',
  ),
  v.check(
    (d) => d.findings.every((f) => f.side === patientSide(f.box_xyxy_px as Box, d.width, d.midline_px)),
    'side does not match the box',
  ),
  v.check((d) => d.findings.every((f) => f.zone === zone(f.box_xyxy_px as Box, d.height)), 'zone does not match the box'),
);

/** Contract B. */
export const VlmAnswerSchema = v.strictObject({
  status: v.picklist(['ada', 'tidak_ada', 'tidak_yakin']),
  jawaban: v.pipe(v.string(), v.minLength(1)),
  alasan: v.string(),
  temuan_id: v.array(v.string()),
});

/** Contract C. */
export const CheckedAnswerSchema = v.strictObject({
  state: v.picklist(['ok', 'error']),
  answer: v.nullable(VlmAnswerSchema),
  boxes: v.array(FindingSchema),
  flag: v.nullable(v.string()),
  flag_reason: v.nullable(
    v.picklist(['not_located', 'not_cited', 'detector_disagrees', 'finding_mismatch', 'side_mismatch', 'zone_mismatch', 'model_unsure']),
  ),
  dropped_ids: v.array(v.string()),
  disclaimer: v.optional(v.string(), DISCLAIMER),
});

const sameFinding = (a: Finding, b: Finding) =>
  a.label === b.label &&
  a.score === b.score &&
  a.side === b.side &&
  a.zone === b.zone &&
  a.box_xyxy_px.every((value, i) => value === b.box_xyxy_px[i]);

/** The body of `POST /analyze`: contracts A, B and C together. See API.md. */
export const AnalysisSchema = v.pipe(
  v.strictObject({
    detector: DetectorOutputSchema,
    vlm: v.nullable(VlmAnswerSchema),
    checked: CheckedAnswerSchema,
  }),
  v.check(
    ({ vlm, checked }) => (checked.state === 'ok') === (checked.answer !== null) && (vlm === null) === (checked.answer === null),
    'state and answers do not belong together',
  ),
  v.check(
    ({ vlm, checked: { answer } }) =>
      !vlm || !answer || (vlm.status === answer.status && vlm.jawaban === answer.jawaban && vlm.alasan === answer.alasan),
    'the checked answer is not the answer of the model',
  ),
  v.check(({ checked }) => (checked.flag === null) === (checked.flag_reason === null), 'flag and flag_reason do not belong together'),
  v.check(
    ({ detector, checked }) =>
      checked.boxes.every((box) => detector.findings.some((f) => f.id === box.id && sameFinding(f, box))),
    'a checked box is not a detector box',
  ),
  v.check(
    ({ checked }) => (checked.answer?.temuan_id ?? []).every((id) => checked.boxes.some((box) => box.id === id)),
    'the answer cites a box that is not there',
  ),
);

export const HealthSchema = v.object({
  status: v.literal('ok'),
  models: v.object({ detector: v.string(), vlm: v.string() }),
});

export type Finding = v.InferOutput<typeof FindingSchema>;
export type DetectorOutput = v.InferOutput<typeof DetectorOutputSchema>;
export type VlmAnswer = v.InferOutput<typeof VlmAnswerSchema>;
export type CheckedAnswer = v.InferOutput<typeof CheckedAnswerSchema>;
export type Analysis = v.InferOutput<typeof AnalysisSchema>;
export type Health = v.InferOutput<typeof HealthSchema>;
