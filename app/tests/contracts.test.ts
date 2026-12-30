import * as v from 'valibot';
import { describe, expect, it } from 'vitest';
import { checkAnalysis, checkClasses, checkDescription, checkDetector, parse, ServiceError } from '../src/lib/client';
import {
  AnalysisSchema,
  CheckedAnswerSchema,
  ClassificationSchema,
  ClassScoreSchema,
  DescriptionSchema,
  DetectorOutputSchema,
  DISCLAIMER,
  FINDINGS,
  FindingSchema,
  HealthSchema,
  PARTS,
  ReviewSchema,
  StudySchema,
  PointedSchema,
  type DetectorOutput,
  type Pointed,
  type Study,
} from '../src/lib/contracts';
import { createDemoClient, DEMO_POINTED, DEMO_QUESTIONS } from '../src/lib/demo';
import { patientSide, zone, type Box } from '../src/lib/geometry';
import python from './fixtures/contracts.json';

const WIDTH = 2336;
const HEIGHT = 2836;
const study = (midline_px: number | null = python.analyses.found.detector.midline_px): Study => ({
  study_id: 'a'.repeat(64),
  kind: 'dicom',
  width: WIDTH,
  height: HEIGHT,
  midline_px,
  warnings: ['Foto ini tampaknya bukan tampak depan.'],
  tag_groups: [{ title: 'Pasien', tags: [{ tag: '(0010,0010)', name: 'Nama', value: 'X' }] }],
  all_tags: [{ tag: '(0008,0060)', name: 'Modality', value: 'DX' }],
  review: null,
});

/** A valid response with one change made to it. */
function changed(edit: (body: any) => void, from: keyof typeof python.analyses = 'found'): unknown {
  const body = structuredClone(python.analyses[from]);
  edit(body);
  return body;
}

describe('same as the Python contracts', () => {
  it('names and wording', () => {
    expect(FINDINGS).toEqual(python.findings);
    expect(DISCLAIMER).toBe(python.disclaimer);
  });

  it('field names and choices', () => {
    const { DetectorOutput, Classification, CheckedAnswer, Pointed, Description } = python.schemas;
    expect(Object.keys(ClassificationSchema.pipe[0].entries)).toEqual(Object.keys(Classification.properties));
    expect(Object.keys(DescriptionSchema.entries)).toEqual(Object.keys(Description.properties));
    expect(PARTS).toEqual(Description.$defs.Described.properties.part.enum);
    expect(Object.keys(ClassScoreSchema.entries)).toEqual(Object.keys(Classification.$defs.ClassScore.properties));
    const detector = DetectorOutputSchema.pipe[0].entries;
    expect(Object.keys(detector)).toEqual(Object.keys(DetectorOutput.properties));
    expect(Object.keys(FindingSchema.entries)).toEqual(Object.keys(DetectorOutput.$defs.Finding.properties));
    expect(Object.keys(PointedSchema.entries)).toEqual(Object.keys(Pointed.properties));
    expect(Object.keys(CheckedAnswerSchema.entries)).toEqual(Object.keys(CheckedAnswer.properties));

    expect(FindingSchema.entries.side.options).toEqual(DetectorOutput.$defs.Finding.properties.side.enum);
    expect(FindingSchema.entries.zone.options).toEqual(DetectorOutput.$defs.Finding.properties.zone.enum);
    const verdicts = CheckedAnswer.properties.verdict.anyOf.flatMap((option) => ('enum' in option ? option.enum : 'const' in option ? [option.const] : []));
    expect(CheckedAnswerSchema.entries.verdict.wrapped.options).toEqual(verdicts);
  });

  it.each(Object.entries(python.analyses))('accepts %s from the real checker unchanged', (_, body) => {
    expect(v.parse(AnalysisSchema, body)).toEqual(body);
  });

  it('side and zone', () => {
    for (const [box, width, height, midline, side, where] of python.geometry as [Box, number, number, number | null, string, string][]) {
      expect([patientSide(box, width, midline), zone(box, height)]).toEqual([side, where]);
    }
  });
});

describe("the patient's side", () => {
  it('is mirrored: the left of the picture is the right of the patient', () => {
    expect(patientSide([0, 0, 10, 10], 100)).toBe('kanan');
    expect(patientSide([90, 0, 100, 10], 100)).toBe('kiri');
  });
});

describe('refuses', () => {
  const cases: [string, unknown][] = [
    ['an unknown field', changed((b) => (b.detector.extra = 1))],
    ['a missing field', changed((b) => delete b.checked.note)],
    ['an unknown finding name', changed((b) => (b.detector.findings[0].label = 'Efusi pleura'))],
    ['a score above 1', changed((b) => (b.detector.findings[0].score = 81))],
    ['a wrong side', changed((b) => (b.detector.findings[0].side = 'kiri'))],
    ['a wrong zone', changed((b) => (b.detector.findings[0].zone = 'atas'))],
    ['a box outside the image', changed((b) => (b.detector.findings[0].box_xyxy_px[3] = HEIGHT + 1))],
    ['an inverted box', changed((b) => b.detector.findings[0].box_xyxy_px.reverse())],
    ['a box with three numbers', changed((b) => b.detector.findings[0].box_xyxy_px.pop())],
    ['a midline outside the image', changed((b) => (b.detector.midline_px = WIDTH))],
    ['a double ID', changed((b) => (b.detector.findings[1].id = 'F1'))],
    ['an ID that is not F1, F2 ...', changed((b) => (b.detector.findings[1].id = 'F0'))],
    ['a checked box that differs from the detector', changed((b) => (b.checked.boxes[0].score = 0.5))],
    ['"found" without a box', changed((b) => (b.checked.boxes = []))],
    ['"not found" with a box', changed((b) => (b.checked.verdict = 'not_found'))],
    ['a verdict without a text', changed((b) => (b.checked.text = ' '))],
    ['a text without a verdict', changed((b) => (b.checked.text = 'Jantung.'), 'no_answer')],
    ['a doubtful verdict without a warning', changed((b) => (b.checked.warn = false), 'possible')],
    ['an unknown verdict', changed((b) => (b.checked.verdict = 'maybe'))],
    ['no body', null],
  ];
  it.each(cases)('%s', (_, body) => {
    expect(() => checkAnalysis(body, study())).toThrow(ServiceError);
  });

  it('a classification that contradicts itself', () => {
    const body = (edit: (findings: any[]) => void) => {
      const copy = structuredClone(python.classification);
      edit(copy.findings);
      return copy;
    };
    expect(checkClasses(python.classification)).toEqual(python.classification);
    for (const edit of [
      (f: any[]) => f.pop(),
      (f: any[]) => f.reverse(),
      (f: any[]) => (f[0].possible = true), // below its limit
      (f: any[]) => (f[0].right = 101),
    ])
      expect(() => checkClasses(body(edit))).toThrow(ServiceError);
  });

  it('a description with a part twice, out of order, empty or unknown', () => {
    const good = python.description;
    expect(checkDescription(good)).toEqual(good);
    expect(checkDescription({ ...good, parts: [] }).parts).toEqual([]);
    const [lungs, pleura] = good.parts;
    for (const parts of [[lungs, lungs], [pleura, lungs], [{ part: 'lungs', text: ' ' }], [{ part: 'brain', text: 'x' }]])
      expect(() => checkDescription({ ...good, parts })).toThrow(ServiceError);
  });

  it('a result for another picture', () => {
    const { found } = python.analyses;
    expect(() => checkAnalysis(found, study())).not.toThrow();
    expect(() => checkAnalysis(found, { ...study(), width: WIDTH + 1 })).toThrow(ServiceError);
    expect(() => checkDetector(found.detector, study(500))).toThrow(ServiceError);
  });
});

describe('API.md', () => {
  const ai = python.analyses.found.detector as DetectorOutput;
  const review = () => ({
    study_id: 'a'.repeat(64),
    revision: 2,
    saved_at: '2026-12-27T08:00:00.123456+00:00',
    width: WIDTH,
    height: HEIGHT,
    midline_px: 1190.5,
    status: 'final',
    reviewer: 'dr. A',
    note: '',
    findings: [
      { id: 'D1', label: 'Pleural effusion', box_xyxy_px: [312, 1804, 905, 2410], side: 'kanan', zone: 'bawah', note: '', ai_id: 'F1' },
    ],
    ai,
  });
  const edited = (edit: (r: any) => void) => {
    const r = structuredClone(review());
    edit(r);
    return r;
  };

  it('accepts health, study and review', () => {
    expect(parse(HealthSchema, { status: 'ok', models: { detector: null, classifier: null, vlm: 'x 1' } }, '')).toBeTruthy();
    expect(parse(StudySchema, study(), '')).toEqual(study());
    expect(parse(ReviewSchema, review(), '')).toEqual(review());
    expect(parse(StudySchema, { ...study(), review: review() }, '').review?.revision).toBe(2);
    expect(parse(ReviewSchema, { ...review(), findings: [] }, '').findings).toEqual([]);
  });

  it.each([
    ['a final review without a reviewer', edited((r) => (r.reviewer = ' '))],
    ['a side that is not that of the box', edited((r) => (r.findings[0].side = 'kiri'))],
    ['a zone that is not that of the box', edited((r) => (r.findings[0].zone = 'atas'))],
    ['a detector ID as review ID', edited((r) => (r.findings[0].id = 'F1'))],
    ['an ai_id that does not exist', edited((r) => (r.findings[0].ai_id = 'F9'))],
    ['an ai_id without an AI version', edited((r) => (r.ai = null))],
    ['a double ID', edited((r) => r.findings.push(r.findings[0]))],
    ['an AI version of another picture', edited((r) => ((r.width = 5000), (r.findings = [])))],
    ['a revision 0', edited((r) => (r.revision = 0))],
    ['a time that is none', edited((r) => (r.saved_at = 'kemarin'))],
    ['an unknown field', edited((r) => (r.base_revision = 1))],
    ['a note that is too long', edited((r) => (r.note = 'x'.repeat(4001)))],
  ])('refuses a review with %s', (_, body) => {
    expect(() => parse(ReviewSchema, body, '')).toThrow(ServiceError);
  });

  it.each([
    ['another study', { ...study(), review: edited((r) => (r.study_id = 'b'.repeat(64))) }],
    ['a midline outside', study(WIDTH)],
    ['a short ID', { ...study(), study_id: 'abc' }],
    ['a missing list', { ...study(), warnings: undefined }],
  ])('refuses a study with %s', (_, body) => {
    expect(() => parse(StudySchema, body, '')).toThrow(ServiceError);
  });
});

describe('demo', () => {
  const picture = new Blob(['demo']);
  const demo = createDemoClient(picture, 0);

  it('passes the same checks as the service, and every text says it is a demo', async () => {
    const opened = parse(StudySchema, await demo.study(picture), '');
    expect((await demo.detect(picture, opened)).findings).toHaveLength(3);
    for (const question of DEMO_QUESTIONS) {
      expect((await demo.analyze(picture, question, [], opened)).checked.text).toMatch(/^\[Demo\] /);
    }
  });

  it('answers about each of its boxes, but only about one', async () => {
    const opened = await demo.study(picture);
    const about = (await demo.detect(picture, opened)).findings.map((f, i): Pointed => ({ number: i + 1, label: f.label, box_xyxy_px: f.box_xyxy_px }));
    for (const box of about) {
      const { text } = (await demo.analyze(picture, DEMO_POINTED[0]!, [box], opened)).checked;
      expect(text).toContain(`[Demo] Kotak ${box.number}: ${box.label}`);
    }
    await expect(demo.analyze(picture, DEMO_POINTED[0]!, about, opened)).rejects.toThrow(ServiceError);
    await expect(demo.analyze(picture, DEMO_POINTED[0]!, [], opened)).rejects.toThrow(ServiceError);
  });

  it('never works on any other file', async () => {
    const own = new File(['demo'], 'pasien.dcm');
    const opened = await demo.study(picture);
    for (const call of [demo.study(own), demo.render(own), demo.detect(own, opened), demo.analyze(own, DEMO_QUESTIONS[0]!, [], opened)]) {
      await expect(call).rejects.toThrow(ServiceError);
    }
  });
});

it('midline_px may be left out', () => {
  const body = changed((b) => delete b.detector.midline_px);
  expect(checkAnalysis(body, study(null)).detector.midline_px).toBeNull();
});
