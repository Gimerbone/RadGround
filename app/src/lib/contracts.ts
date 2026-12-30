/**
 * Runtime schemas and types for what the service returns. They mirror src/cxr/contracts.py
 * (A, B), src/cxr/checker.py (C) and API.md (the rest). tests/contracts.test.ts compares A, B
 * and C with fixtures that the Python code generated.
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

export const NOTE_LIMIT = 4000;
export const REVIEWER_LIMIT = 100;
export const QUESTION_LIMIT = 500;
export const FILE_LIMIT = 200 * 1024 * 1024;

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
    detector: v.optional(v.nullable(v.string()), null),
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

/** What the classifier says about one finding in the whole picture. */
export const ClassScoreSchema = v.strictObject({
  label: v.picklist(FINDINGS),
  score: v.pipe(v.number(), v.minValue(0), v.maxValue(1)),
  limit: v.pipe(v.number(), v.minValue(0), v.maxValue(1)),
  /** Above the limit, and the AI shows no box of it. */
  possible: v.boolean(),
  /** When tested, `right` of `hints` such hints were right. */
  right: v.pipe(v.number(), v.integer(), v.minValue(0)),
  hints: v.pipe(v.number(), v.integer(), v.minValue(1)),
});

/** Contract D. A second opinion on the whole picture. It cannot say where a finding is. */
export const ClassificationSchema = v.pipe(
  v.strictObject({ image_id: v.string(), classifier: v.pipe(v.string(), v.minLength(1)), findings: v.array(ClassScoreSchema) }),
  v.check(
    ({ findings }) => findings.length === FINDINGS.length && findings.every((f, i) => f.label === FINDINGS[i]),
    'every finding must be there once, in the usual order',
  ),
  v.check(({ findings }) => findings.every((f) => f.right <= f.hints && (!f.possible || f.score > f.limit)), 'the numbers contradict each other'),
);

/** Contract B. */
export const VlmAnswerSchema = v.strictObject({
  status: v.picklist(['ada', 'tidak_ada', 'tidak_yakin']),
  jawaban: v.pipe(v.string(), v.minLength(1)),
  alasan: v.string(),
  temuan_id: v.array(v.string()),
});

/** On how many validation pictures with this finding the box model showed a box. label null: any finding, perhaps of one region. */
export const HitRateSchema = v.strictObject({
  label: v.nullable(v.picklist(FINDINGS)),
  region: v.nullable(v.picklist(['parenkim paru', 'paru', 'pleura', 'mediastinum'])),
  found: v.pipe(v.number(), v.integer(), v.minValue(0)),
  images: v.pipe(v.number(), v.integer(), v.minValue(1)),
});

/** Contract C. */
export const CheckedAnswerSchema = v.strictObject({
  state: v.picklist(['ok', 'error']),
  answer: v.nullable(VlmAnswerSchema),
  /** Instead of `answer`: MedGemma's own sentences about something that the boxes cannot answer. */
  free: v.nullable(v.pipe(v.string(), v.minLength(1))),
  boxes: v.array(FindingSchema),
  flag: v.nullable(v.string()),
  flag_reason: v.nullable(
    v.picklist(['contradicts_itself', 'not_located', 'not_cited', 'detector_disagrees', 'finding_mismatch', 'side_mismatch', 'zone_mismatch', 'model_unsure', 'explanation_disagrees', 'possible', 'cannot_judge', 'not_checked', 'unsupported', 'denies_box', 'advice']),
  ),
  dropped_ids: v.array(v.string()),
  decided_by: v.picklist(['boxes', 'model']),
  hit_rates: v.array(HitRateSchema),
  hints: v.array(ClassScoreSchema),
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
    checked: CheckedAnswerSchema,
  }),
  v.check(
    ({ checked: { state, answer, free } }) => [answer, free].filter((given) => given !== null).length === (state === 'ok' ? 1 : 0),
    'state and answers do not belong together',
  ),
  v.check(({ checked }) => checked.free === null || checked.decided_by === 'model', 'the boxes do not write free answers'),
  v.check(({ checked }) => (checked.flag === null) === (checked.flag_reason === null), 'flag and flag_reason do not belong together'),
  v.check(
    ({ detector, checked }) =>
      checked.boxes.every((box) => detector.findings.some((f) => f.id === box.id && sameFinding(f, box))),
    'a checked box is not a detector box',
  ),
  v.check(({ checked }) => checked.flag_reason !== 'possible' || checked.hints.length > 0, 'a suspicion without a finding'),
  v.check(
    ({ checked }) => (checked.answer?.temuan_id ?? []).every((id) => checked.boxes.some((box) => box.id === id)),
    'the answer cites a box that is not there',
  ),
);

const modelName = v.nullable(v.pipe(v.string(), v.minLength(1)));

export const HealthSchema = v.strictObject({
  status: v.literal('ok'),
  models: v.strictObject({ detector: modelName, classifier: modelName, vlm: modelName }),
});

/** Which models are loaded, after `POST /prepare`. */
export const PreparedSchema = v.strictObject({
  ready: v.strictObject({ detector: v.boolean(), classifier: v.boolean(), vlm: v.boolean() }),
});

export const ReviewFindingSchema = v.strictObject({
  id: v.pipe(v.string(), v.regex(/^D[1-9]\d*$/)),
  label: v.picklist(FINDINGS),
  box_xyxy_px: FindingSchema.entries.box_xyxy_px,
  side: FindingSchema.entries.side,
  zone: FindingSchema.entries.zone,
  note: v.pipe(v.string(), v.maxLength(NOTE_LIMIT)),
  ai_id: v.nullable(FindingSchema.entries.id),
});

const time = v.pipe(
  v.string(),
  v.check((text) => !Number.isNaN(Date.parse(text)), 'not a time'),
);

const studyId = v.pipe(v.string(), v.regex(/^[0-9a-f]{64}$/));

/** The doctor's version, as the service stores it. */
export const ReviewSchema = v.pipe(
  v.strictObject({
    study_id: studyId,
    revision: size,
    saved_at: time,
    width: size,
    height: size,
    midline_px: v.nullable(finite),
    status: v.picklist(['draft', 'final']),
    reviewer: v.pipe(v.string(), v.maxLength(REVIEWER_LIMIT)),
    note: v.pipe(v.string(), v.maxLength(NOTE_LIMIT)),
    findings: v.array(ReviewFindingSchema),
    ai: v.nullable(DetectorOutputSchema),
  }),
  v.check((r) => new Set(r.findings.map((f) => f.id)).size === r.findings.length, 'finding IDs must be unique'),
  v.check((r) => r.midline_px === null || (0 < r.midline_px && r.midline_px < r.width), 'midline is outside the image'),
  v.check(
    (r) => r.findings.every((f) => isInside(f.box_xyxy_px as Box, r.width, r.height)),
    'box is empty, inverted or outside the image',
  ),
  v.check(
    (r) =>
      r.findings.every(
        (f) =>
          f.side === patientSide(f.box_xyxy_px as Box, r.width, r.midline_px) && f.zone === zone(f.box_xyxy_px as Box, r.height),
      ),
    'side or zone does not match the box',
  ),
  v.check((r) => r.status !== 'final' || r.reviewer.trim() !== '', 'a final review needs a reviewer'),
  v.check((r) => !r.ai || (r.ai.width === r.width && r.ai.height === r.height), 'the AI version is of another picture'),
  v.check(
    (r) => r.findings.every((f) => f.ai_id === null || r.ai?.findings.some((source) => source.id === f.ai_id)),
    'ai_id points to nothing',
  ),
);

export const LEVELS = ['high', 'medium', 'low'] as const;

/** What the doctor calls urgent. Only orders the list of a batch. */
export const PrioritiesSchema = v.pipe(
  v.strictObject({
    revision: v.pipe(v.number(), v.integer(), v.minValue(0)),
    saved_at: v.nullable(time),
    set_by: v.pipe(v.string(), v.maxLength(REVIEWER_LIMIT)),
    levels: v.record(v.picklist(FINDINGS), v.picklist(LEVELS)),
  }),
  v.check(
    (p) => (p.revision === 0 ? p.saved_at === null && Object.keys(p.levels).length === 0 : p.saved_at !== null && p.set_by.trim() !== ''),
    'saved priorities need a time and a name',
  ),
);

const TagSchema = v.strictObject({ tag: v.string(), name: v.string(), value: v.string() });

export const StudySchema = v.pipe(
  v.strictObject({
    study_id: studyId,
    kind: v.picklist(['dicom', 'png', 'jpeg']),
    width: size,
    height: size,
    midline_px: v.nullable(finite),
    warnings: v.array(v.string()),
    tag_groups: v.array(v.strictObject({ title: v.string(), tags: v.array(TagSchema) })),
    all_tags: v.array(TagSchema),
    review: v.nullable(ReviewSchema),
  }),
  v.check((s) => s.midline_px === null || (0 < s.midline_px && s.midline_px < s.width), 'midline is outside the image'),
  v.check(
    ({ review, ...s }) => !review || (review.study_id === s.study_id && review.width === s.width && review.height === s.height),
    'the review is of another picture',
  ),
);

export const ERROR_CODES = [
  'forbidden',
  'not_found',
  'conflict',
  'too_large',
  'not_an_image',
  'unsupported_image',
  'invalid',
  'no_model',
  'no_room',
] as const;

/** Extra fields are allowed: a conflict also carries `current`, checked on its own. */
export const ErrorSchema = v.object({ code: v.picklist(ERROR_CODES), message: v.pipe(v.string(), v.minLength(1)) });

export type Label = (typeof FINDINGS)[number];
export type Finding = v.InferOutput<typeof FindingSchema>;
export type DetectorOutput = v.InferOutput<typeof DetectorOutputSchema>;
export type ClassScore = v.InferOutput<typeof ClassScoreSchema>;
export type Classification = v.InferOutput<typeof ClassificationSchema>;
export type VlmAnswer = v.InferOutput<typeof VlmAnswerSchema>;
export type CheckedAnswer = v.InferOutput<typeof CheckedAnswerSchema>;
export type Analysis = v.InferOutput<typeof AnalysisSchema>;
export type Health = v.InferOutput<typeof HealthSchema>;
export type Prepared = v.InferOutput<typeof PreparedSchema>;
export type Tag = v.InferOutput<typeof TagSchema>;
export type Study = v.InferOutput<typeof StudySchema>;
export type Review = v.InferOutput<typeof ReviewSchema>;
export type Level = (typeof LEVELS)[number];
export type Levels = Partial<Record<Label, Level>>;
export type Priorities = v.InferOutput<typeof PrioritiesSchema>;
export type PrioritiesInput = Pick<Priorities, 'set_by' | 'levels'> & { base_revision: number };
export type ReviewInput = Omit<Review, 'study_id' | 'revision' | 'saved_at'> & { base_revision: number };
