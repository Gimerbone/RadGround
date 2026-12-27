/**
 * Made-up answers for trying the screen without a model. Neither the picture nor the question
 * is read. Every text starts with MOCK_PREFIX, so a copied answer still says what it is.
 */
import { checkAnalysis, ServiceError, type CxrClient } from './client';
import { DISCLAIMER, type CheckedAnswer, type DetectorOutput, type Finding, type VlmAnswer } from './contracts';
import { patientSide, zone, type Box } from './geometry';

export const MOCK_PREFIX = '[CONTOH]';

/** Label, score, and box as shares of the picture. */
type Shape = [Finding['label'], number, Box];

const EFFUSION: Shape = ['Pleural effusion', 0.81, [0.14, 0.62, 0.4, 0.84]];
const HEART: Shape = ['Cardiomegaly', 0.74, [0.36, 0.5, 0.76, 0.78]];
const NODULE: Shape = ['Nodule/Mass', 0.46, [0.68, 0.24, 0.76, 0.31]];
const MIDLINE = 0.51;

interface Scenario {
  name: string;
  /** A question this scenario would fit. */
  question: string;
  shapes: Shape[];
  /** null: the model gave no valid answer. */
  vlm: VlmAnswer | null;
  /** IDs in Contract C `boxes`. */
  boxes: string[];
  flag?: [string, NonNullable<CheckedAnswer['flag_reason']>];
  dropped?: string[];
}

const answer = (status: VlmAnswer['status'], jawaban: string, alasan: string, temuan_id: string[] = []): VlmAnswer => ({
  status,
  jawaban: `${MOCK_PREFIX} ${jawaban}`,
  alasan: `${MOCK_PREFIX} ${alasan}`,
  temuan_id,
});

export const SCENARIOS = {
  agree: {
    name: 'Teks dan detektor sejalan',
    question: 'Apakah ada efusi pleura?',
    shapes: [EFFUSION, HEART, NODULE],
    vlm: answer('ada', 'Ya, tampak efusi pleura di sisi kanan bawah.', 'Temuan F1 berada di sisi kanan pasien, bagian bawah.', ['F1']),
    boxes: ['F1'],
  },
  no_findings: {
    name: 'Tidak ada temuan',
    question: 'Apakah ada kelainan pada foto ini?',
    shapes: [],
    vlm: answer('tidak_ada', 'Tidak tampak kelainan.', 'Detektor tidak menemukan temuan.'),
    boxes: [],
  },
  not_located: {
    name: 'Lokasi tidak ditemukan',
    question: 'Apakah ada pneumotoraks?',
    shapes: [HEART],
    vlm: answer('ada', 'Ya, tampak pneumotoraks.', 'Tidak ada temuan detektor yang dapat dirujuk.', ['F9']),
    boxes: [],
    flag: ['lokasi tidak ditemukan detektor', 'not_located'],
    dropped: ['F9'],
  },
  disagree: {
    name: 'Teks bilang tidak ada, detektor menemukan',
    question: 'Apakah ada efusi pleura?',
    shapes: [EFFUSION, HEART],
    vlm: answer('tidak_ada', 'Tidak tampak efusi pleura.', 'Sudut paru terlihat tajam.'),
    boxes: ['F1'],
    flag: ['perlu ditinjau', 'detector_disagrees'],
  },
  side: {
    name: 'Sisi di teks berbeda dari kotak',
    question: 'Apakah ada efusi pleura?',
    shapes: [EFFUSION, HEART],
    vlm: answer('ada', 'Ya, tampak efusi pleura di sisi kiri.', 'Mengacu pada temuan F1.', ['F1']),
    boxes: ['F1'],
    flag: ['perlu ditinjau', 'side_mismatch'],
  },
  not_cited: {
    name: 'Jawaban tanpa rujukan kotak',
    question: 'Apakah ada kardiomegali?',
    shapes: [EFFUSION, HEART],
    vlm: answer('ada', 'Ya, tampak kardiomegali.', 'Bayangan jantung tampak lebar.'),
    boxes: [],
    flag: ['perlu ditinjau', 'not_cited'],
  },
  unsure: {
    name: 'Model tidak yakin',
    question: 'Apakah ada nodul?',
    shapes: [NODULE],
    vlm: answer('tidak_yakin', 'Tidak dapat dipastikan apakah ada nodul.', 'Temuan detektor memiliki skor rendah.'),
    boxes: [],
    flag: ['perlu ditinjau', 'model_unsure'],
  },
  invalid: {
    name: 'Model gagal menjawab',
    question: 'Apakah ada efusi pleura?',
    shapes: [EFFUSION],
    vlm: null,
    boxes: [],
  },
} satisfies Record<string, Scenario>;

export type ScenarioId = keyof typeof SCENARIOS;

export function buildMockAnalysis(id: ScenarioId, width: number, height: number): unknown {
  const scenario: Scenario = SCENARIOS[id];
  const midline = width * MIDLINE;
  const findings: Finding[] = scenario.shapes.map(([label, score, [x0, y0, x1, y1]], i) => {
    const box: Box = [x0 * width, y0 * height, x1 * width, y1 * height];
    return {
      id: `F${i + 1}`,
      label,
      score,
      box_xyxy_px: box,
      side: patientSide(box, width, midline),
      zone: zone(box, height),
    };
  });
  const detector: DetectorOutput = { image_id: 'contoh', width, height, midline_px: midline, findings };
  const { vlm, boxes, flag, dropped = [] } = scenario;
  const checked: CheckedAnswer = {
    state: vlm ? 'ok' : 'error',
    answer: vlm && { ...vlm, temuan_id: vlm.temuan_id.filter((cited) => boxes.includes(cited)) },
    boxes: findings.filter((f) => boxes.includes(f.id)),
    flag: flag?.[0] ?? null,
    flag_reason: flag?.[1] ?? null,
    dropped_ids: dropped,
    disclaimer: DISCLAIMER,
  };
  return { detector, vlm, checked };
}

export function createMockClient(scenario: () => ScenarioId, delayMs = 700): CxrClient {
  return {
    async analyze({ width, height }, signal) {
      await new Promise<void>((resolve, reject) => {
        signal.throwIfAborted();
        const timer = setTimeout(resolve, delayMs);
        signal.addEventListener('abort', () => (clearTimeout(timer), reject(signal.reason)), { once: true });
      });
      return checkAnalysis(buildMockAnalysis(scenario(), width, height), width, height);
    },
    render: () => Promise.reject(new ServiceError('dicom_needs_service')),
    health: async () => ({ status: 'ok', models: { detector: 'contoh', vlm: 'contoh' } }),
  };
}
