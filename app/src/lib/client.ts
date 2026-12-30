import * as v from 'valibot';
import {
  AnalysisSchema,
  ClassificationSchema,
  DescriptionSchema,
  DetectorOutputSchema,
  type Analysis,
  type Classification,
  type Description,
  type DetectorOutput,
  type ERROR_CODES,
  type Health,
  type Prepared,
  type Priorities,
  type PrioritiesInput,
  type Review,
  type Pointed,
  type ReviewInput,
  type Study,
} from './contracts';

/** See API.md. Every method checks its response before returning it. */
export interface CxrClient {
  health(signal?: AbortSignal): Promise<Health>;
  study(file: Blob, signal?: AbortSignal): Promise<Study>;
  render(file: Blob, signal?: AbortSignal): Promise<Blob>;
  detect(file: Blob, study: Study, signal?: AbortSignal): Promise<DetectorOutput>;
  /** The second opinion on the whole picture. */
  classify(file: Blob, signal?: AbortSignal): Promise<Classification>;
  /** The photo in words. Gives way to any other request: then it fails with `interrupted`. */
  describe(file: Blob, signal?: AbortSignal): Promise<Description>;
  /** `about`: the boxes that the question points to. */
  analyze(file: Blob, question: string, about: Pointed[], study: Study, signal?: AbortSignal): Promise<Analysis>;
  saveReview(study: Study, input: ReviewInput, signal?: AbortSignal): Promise<Review>;
}

/** The real service. The demo has no batch, so it does not need the rest. */
export interface ServiceClient extends CxrClient {
  /** Loads the models. Takes up to a minute, and nothing has to wait for it. */
  prepare(signal?: AbortSignal): Promise<Prepared>;
  priorities(signal?: AbortSignal): Promise<Priorities>;
  savePriorities(input: PrioritiesInput, signal?: AbortSignal): Promise<Priorities>;
}

export type ErrorKind = (typeof ERROR_CODES)[number] | 'server' | 'unreachable' | 'timeout' | 'bad_response';

/** Used when the service did not send its own message. */
const MESSAGES: Record<ErrorKind, string> = {
  unreachable: 'Layanan tidak merespons. Jalankan ulang layanan, lalu coba lagi.',
  timeout: 'Layanan terlalu lama menjawab. Coba lagi, atau jalankan ulang layanan.',
  bad_response: 'Jawaban layanan tidak sesuai kontrak, jadi tidak dipakai.',
  server: 'Layanan mengalami kesalahan. Coba lagi, atau jalankan ulang layanan.',
  forbidden: 'Layanan menolak aplikasi ini. Jalankan ulang layanan.',
  not_found: 'Belum ada tinjauan tersimpan untuk foto ini.',
  conflict: 'Ada versi yang lebih baru.',
  too_large: 'Berkas lebih besar dari 200 MB. Pilih berkas yang lebih kecil.',
  not_an_image: 'Berkas ini bukan DICOM, PNG, atau JPEG yang dapat dibaca. Pilih berkas lain.',
  unsupported_image: 'DICOM ini tidak berisi satu foto hitam-putih. Pilih berkas lain.',
  invalid: 'Layanan menolak permintaan ini.',
  no_model: 'Fitur ini belum tersedia di komputer ini.',
  no_room: 'Memori kartu grafis tidak cukup untuk menjawab. Tutup aplikasi lain yang memakainya, lalu coba lagi.',
  interrupted: 'Dihentikan karena ada permintaan lain.',
};

export class ServiceError extends Error {
  constructor(
    readonly kind: ErrorKind,
    readonly detail = '',
    message = MESSAGES[kind],
    /** What is stored, for a conflict. */
    readonly current: Review | Priorities | null = null,
  ) {
    super(message);
    this.name = 'ServiceError';
  }

  /** Starting the service again may help. */
  get restartHelps(): boolean {
    return ['unreachable', 'timeout', 'server', 'forbidden'].includes(this.kind);
  }
}

export function parse<S extends v.GenericSchema>(schema: S, body: unknown, what: string): v.InferOutput<S> {
  const result = v.safeParse(schema, body);
  if (result.success) return result.output;
  const issue = result.issues[0];
  throw new ServiceError('bad_response', `${what}: ${v.getDotPath(issue) ?? 'isi'}: ${issue.message}`);
}

/** The detector must have seen the picture that is on screen, with the same midline. */
export function checkDetector(body: unknown, study: Study): DetectorOutput {
  const detector = parse(DetectorOutputSchema, body, '/detect');
  if (detector.width !== study.width || detector.height !== study.height || detector.midline_px !== study.midline_px) {
    throw new ServiceError(
      'bad_response',
      `/detect: ${detector.width} x ${detector.height}, ${detector.midline_px}; /study: ${study.width} x ${study.height}, ${study.midline_px}`,
    );
  }
  return detector;
}

export const checkClasses = (body: unknown): Classification => parse(ClassificationSchema, body, '/classify');

export const checkDescription = (body: unknown): Description => parse(DescriptionSchema, body, '/describe');

export function checkAnalysis(body: unknown, study: Study): Analysis {
  const analysis = parse(AnalysisSchema, body, '/analyze');
  checkDetector(analysis.detector, study);
  return analysis;
}
