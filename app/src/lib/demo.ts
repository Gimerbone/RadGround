/**
 * Trying the app without a model. It works on one picture only, drawn here, so invented
 * findings can never land on a real X-ray. demo.json was made by the real Python contracts
 * and checker (tests/fixtures/make_fixtures.py) from made-up detections and answers.
 */
import { checkAnalysis, checkClasses, checkDescription, checkDetector, ServiceError, type CxrClient } from './client';
import type { Review, Study } from './contracts';
import demo from './demo.json';

const { width: WIDTH, height: HEIGHT } = demo.detector;

const STUDY_ID = '0'.repeat(64);

const TAGS = [
  { title: 'Pasien', tags: [['(0010,0010)', 'Nama', 'CONTOH^BUKAN PASIEN'], ['(0010,0020)', 'Nomor pasien', 'DEMO-0000']] },
  { title: 'Pemeriksaan', tags: [['(0008,0060)', 'Modalitas', 'DX'], ['(0018,5101)', 'Arah foto', 'PA']] },
  { title: 'Gambar', tags: [['(0028,0010)', 'Baris', `${HEIGHT}`], ['(0028,0011)', 'Kolom', `${WIDTH}`]] },
].map(({ title, tags }) => ({ title, tags: tags.map(([tag, name, value]) => ({ tag: tag!, name: name!, value: value! })) }));

export const DEMO_QUESTIONS = demo.answers.filter((a) => a.about === null).map((a) => a.question);
/** About a box. */
export const DEMO_POINTED = [...new Set(demo.answers.filter((a) => a.about !== null).map((a) => a.question))];

/** A made-up chest. The dark lungs, the heart and the letter L are only there to give a sense of place. */
export async function drawDemoPicture(): Promise<Blob> {
  const canvas = document.createElement('canvas');
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const c = canvas.getContext('2d')!;
  const grey = (value: number) => `rgb(${value} ${value} ${value})`;
  const ellipse = (x: number, y: number, rx: number, ry: number, value: number, blur: number) => {
    c.filter = `blur(${blur}px)`;
    c.fillStyle = grey(value);
    c.beginPath();
    c.ellipse(x, y, rx, ry, 0, 0, 2 * Math.PI);
    c.fill();
  };
  c.fillStyle = grey(18);
  c.fillRect(0, 0, WIDTH, HEIGHT);
  ellipse(500, 780, 430, 660, 118, 14);
  ellipse(500, 170, 120, 170, 130, 14);
  ellipse(318, 600, 150, 370, 34, 16);
  ellipse(690, 600, 150, 370, 34, 16);
  c.filter = 'blur(10px)';
  c.fillStyle = grey(150);
  c.fillRect(478, 90, 48, 1060);
  ellipse(555, 770, 180, 170, 168, 16);
  ellipse(300, 960, 150, 70, 128, 20);
  ellipse(720, 330, 26, 26, 92, 6);
  c.filter = 'blur(4px)';
  c.strokeStyle = 'rgb(190 190 190 / 0.22)';
  c.lineWidth = 15;
  for (let i = 0; i < 9; i++) {
    for (const [x, from, to] of [[325, 1.05, 1.85], [685, 1.15, 1.95]] as const) {
      c.beginPath();
      c.ellipse(x, 400 + i * 78, 190, 110, x < 500 ? -0.25 : 0.25, from * Math.PI, to * Math.PI);
      c.stroke();
    }
  }
  c.filter = 'none';
  c.fillStyle = grey(235);
  c.font = '600 64px "Segoe UI", sans-serif';
  c.fillText('L', 900, 90);
  c.font = '600 30px "Segoe UI", sans-serif';
  c.textAlign = 'center';
  c.fillText('GAMBAR BUATAN, BUKAN PASIEN', 500, 1170);
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('canvas'))), 'image/png'),
  );
}

export function createDemoClient(picture: Blob, delayMs = 500): CxrClient {
  let stored: Review | null = null;

  const only = (file: Blob) => {
    if (file !== picture) throw new ServiceError('invalid', 'demo', 'Mode demo hanya bekerja dengan gambar demo.');
  };
  const wait = (signal?: AbortSignal) =>
    new Promise<void>((resolve, reject) => {
      signal?.throwIfAborted();
      const timer = setTimeout(resolve, delayMs);
      signal?.addEventListener('abort', () => (clearTimeout(timer), reject(signal.reason)), { once: true });
    });

  return {
    health: async () => ({ status: 'ok', models: { detector: 'demo', classifier: 'demo', vlm: 'demo' } }),
    async study(file) {
      only(file);
      const study: Study = {
        study_id: STUDY_ID,
        kind: 'dicom',
        width: WIDTH,
        height: HEIGHT,
        midline_px: demo.detector.midline_px,
        warnings: [],
        tag_groups: TAGS,
        all_tags: TAGS.flatMap((group) => group.tags),
        review: stored,
      };
      return study;
    },
    async render(file) {
      only(file);
      return file;
    },
    async detect(file, study, signal) {
      only(file);
      await wait(signal);
      return checkDetector(demo.detector, study);
    },
    async classify(file, signal) {
      only(file);
      await wait(signal);
      return checkClasses(demo.classification);
    },
    async describe(file, signal) {
      only(file);
      await wait(signal);
      return checkDescription(demo.description);
    },
    async analyze(file, question, about, study, signal) {
      only(file);
      await wait(signal);
      if (about.length > 1) throw new ServiceError('invalid', 'demo', 'Mode demo hanya menjawab tentang satu kotak.');
      const found = demo.answers.find((a) => a.question === question && a.about === (about[0]?.label ?? null));
      if (!found) throw new ServiceError('invalid', 'demo', 'Mode demo hanya menjawab pertanyaan yang tersedia.');
      return checkAnalysis(found.analysis, study);
    },
    async saveReview(study, { base_revision, ...input }) {
      if (base_revision !== (stored?.revision ?? 0)) throw new ServiceError('conflict', 'demo', undefined, stored);
      stored = { ...input, study_id: study.study_id, revision: base_revision + 1, saved_at: new Date().toISOString() };
      return stored;
    },
  };
}
