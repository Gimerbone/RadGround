import * as v from 'valibot';
import { describe, expect, it } from 'vitest';
import { checkAnalysis, ServiceError } from '../src/lib/client';
import {
  AnalysisSchema,
  CheckedAnswerSchema,
  DetectorOutputSchema,
  DISCLAIMER,
  FINDINGS,
  FindingSchema,
  VlmAnswerSchema,
} from '../src/lib/contracts';
import { patientSide, zone, type Box } from '../src/lib/geometry';
import python from './fixtures/contracts.json';

const WIDTH = 2336;
const HEIGHT = 2836;

/** A valid response with one change made to it. */
function changed(edit: (body: any) => void, from: keyof typeof python.analyses = 'agree'): unknown {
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
    const { DetectorOutput, VlmAnswer, CheckedAnswer } = python.schemas;
    const detector = DetectorOutputSchema.pipe[0].entries;
    expect(Object.keys(detector)).toEqual(Object.keys(DetectorOutput.properties));
    expect(Object.keys(FindingSchema.entries)).toEqual(Object.keys(DetectorOutput.$defs.Finding.properties));
    expect(Object.keys(VlmAnswerSchema.entries)).toEqual(Object.keys(VlmAnswer.properties));
    expect(Object.keys(CheckedAnswerSchema.entries)).toEqual(Object.keys(CheckedAnswer.properties));

    expect(FindingSchema.entries.side.options).toEqual(DetectorOutput.$defs.Finding.properties.side.enum);
    expect(FindingSchema.entries.zone.options).toEqual(DetectorOutput.$defs.Finding.properties.zone.enum);
    expect(VlmAnswerSchema.entries.status.options).toEqual(VlmAnswer.properties.status.enum);
    expect(CheckedAnswerSchema.entries.state.options).toEqual(CheckedAnswer.properties.state.enum);
    const reasons = CheckedAnswer.properties.flag_reason.anyOf.find((option) => 'enum' in option);
    expect(CheckedAnswerSchema.entries.flag_reason.wrapped.options).toEqual(reasons?.enum);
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
    ['a missing field', changed((b) => delete b.checked.flag)],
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
    ['a citation without a box', changed((b) => (b.checked.boxes = []))],
    ['an error state with an answer', changed((b) => (b.checked.state = 'error'))],
    ['a flag without a reason', changed((b) => (b.checked.flag_reason = null), 'side_mismatch')],
    ['a checked answer the model did not give', changed((b) => (b.checked.answer.status = 'tidak_ada'))],
    ['no body', null],
  ];
  it.each(cases)('%s', (_, body) => {
    expect(() => checkAnalysis(body, WIDTH, HEIGHT)).toThrow(ServiceError);
  });

  it('a response for a picture of another size', () => {
    expect(() => checkAnalysis(python.analyses.agree, HEIGHT, WIDTH)).toThrow(ServiceError);
    expect(() => checkAnalysis(python.analyses.agree, WIDTH, HEIGHT)).not.toThrow();
  });
});

it('midline_px may be left out', () => {
  const body = changed((b) => delete b.detector.midline_px);
  expect(checkAnalysis(body, WIDTH, HEIGHT).detector.midline_px).toBeNull();
});
