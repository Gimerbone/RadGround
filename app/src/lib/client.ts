import * as v from 'valibot';
import { AnalysisSchema, type Analysis, type Health } from './contracts';

export interface AnalyzeRequest {
  /** The file the user opened, unchanged. */
  image: Blob;
  question: string;
  /** Size of the picture on screen. A response for another size is refused. */
  width: number;
  height: number;
}

export interface CxrClient {
  analyze(request: AnalyzeRequest, signal: AbortSignal): Promise<Analysis>;
  /** DICOM to an 8-bit PNG of the same pixel size. */
  render(dicom: Blob, signal: AbortSignal): Promise<Blob>;
  health(signal: AbortSignal): Promise<Health>;
}

export type ErrorKind = 'unreachable' | 'timeout' | 'rejected' | 'server' | 'bad_response' | 'dicom_needs_service';

const MESSAGES: Record<ErrorKind, string> = {
  unreachable: 'Layanan lokal tidak dapat dihubungi. Pastikan layanan sudah berjalan dan alamatnya benar, lalu coba lagi.',
  timeout: 'Layanan lokal terlalu lama menjawab. Periksa apakah layanan masih bekerja, lalu coba lagi.',
  rejected: 'Layanan menolak gambar atau pertanyaan ini. Periksa berkas dan pertanyaannya.',
  server: 'Layanan lokal mengalami kesalahan. Lihat catatan layanan, lalu coba lagi.',
  bad_response: 'Jawaban layanan tidak sesuai kontrak, jadi tidak ditampilkan.',
  dicom_needs_service:
    'Berkas DICOM belum bisa dibuka dalam mode contoh. DICOM dibaca oleh layanan lokal. Untuk mencoba tampilan, buka PNG atau JPEG.',
};

export class ServiceError extends Error {
  constructor(
    readonly kind: ErrorKind,
    readonly detail = '',
  ) {
    super(MESSAGES[kind]);
    this.name = 'ServiceError';
  }
}

/** Both clients pass every response through here. Nothing unchecked reaches the screen. */
export function checkAnalysis(body: unknown, width: number, height: number): Analysis {
  const result = v.safeParse(AnalysisSchema, body);
  if (!result.success) {
    const issue = result.issues[0];
    throw new ServiceError('bad_response', `${v.getDotPath(issue) ?? 'isi'}: ${issue.message}`);
  }
  const { detector } = result.output;
  if (detector.width !== width || detector.height !== height) {
    throw new ServiceError(
      'bad_response',
      `ukuran gambar ${width} x ${height}, ukuran di jawaban ${detector.width} x ${detector.height}`,
    );
  }
  return result.output;
}
