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

/** In the order in which they are shown. */
export const PARTS = ['lungs', 'pleura', 'heart', 'bones'] as const;

/** Contract E: what the photo looks like, in words. A part that nothing fits to is left out. */
export const DescriptionSchema = v.strictObject({
  image_id: v.string(),
  vlm: v.pipe(v.string(), v.minLength(1)),
  parts: v.pipe(
    v.array(v.strictObject({ part: v.picklist(PARTS), text: v.pipe(v.string(), v.trim(), v.minLength(1)) })),
    v.check((parts) => parts.every((p, i) => i === 0 || PARTS.indexOf(parts[i - 1]!.part) < PARTS.indexOf(p.part)), 'a part twice or out of order'),
  ),
});

/**
 * Contract C: one verdict and one text. Which model said what stays in the service.
 * `text` and `note` are one paragraph; the note says what the answer is worth.
 */
export const CheckedAnswerSchema = v.strictObject({
  /** general: not about findings. null: no usable answer. */
  verdict: v.nullable(v.picklist(['found', 'possible', 'not_found', 'cannot_judge', 'general'])),
  text: v.string(),
  note: v.string(),
  /** The doctor has to look for themselves. */
  warn: v.boolean(),
  /** What the answer rests on, or the boxes that the question pointed to. */
  boxes: v.array(FindingSchema),
  disclaimer: v.optional(v.string(), DISCLAIMER),
});

/** A box on the screen that a question points to. `number` is what stands on it. */
export const PointedSchema = v.strictObject({
  number: v.pipe(v.number(), v.integer(), v.minValue(1)),
  label: v.picklist(FINDINGS),
  box_xyxy_px: FindingSchema.entries.box_xyxy_px,
});
/** In one question. */
export const MOST_POINTED = 10;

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
  v.check(({ checked }) => (checked.verdict === null) === (checked.text.trim() === ''), 'a verdict and a text belong together'),
  v.check(
    ({ checked: { verdict, boxes } }) => verdict === 'general' || (verdict === 'found') === boxes.length > 0,
    'found and boxes belong together',
  ),
  v.check(({ checked: { verdict, warn } }) => warn || (verdict !== 'possible' && verdict !== 'cannot_judge'), 'a doubtful verdict needs a warning'),
  v.check(
    ({ detector, checked }) =>
      checked.verdict === 'general' || checked.boxes.every((box) => detector.findings.some((f) => f.id === box.id && sameFinding(f, box))),
    'a checked box is not a detector box',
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
  'interrupted',
] as const;

/** Extra fields are allowed: a conflict also carries `current`, checked on its own. */
export const ErrorSchema = v.object({ code: v.picklist(ERROR_CODES), message: v.pipe(v.string(), v.minLength(1)) });

export type Label = (typeof FINDINGS)[number];
export type Finding = v.InferOutput<typeof FindingSchema>;
export type DetectorOutput = v.InferOutput<typeof DetectorOutputSchema>;
export type ClassScore = v.InferOutput<typeof ClassScoreSchema>;
export type Classification = v.InferOutput<typeof ClassificationSchema>;
export type Pointed = v.InferOutput<typeof PointedSchema>;
export type Description = v.InferOutput<typeof DescriptionSchema>;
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
