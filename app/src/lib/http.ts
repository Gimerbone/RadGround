import * as v from 'valibot';
import { checkAnalysis, ServiceError, type CxrClient } from './client';
import { HealthSchema } from './contracts';

export const DEFAULT_BASE_URL = 'http://127.0.0.1:8000';

const LOOPBACK = new Set(['127.0.0.1', 'localhost']);
// The first answer can wait for the models to load on a small card.
const ANALYZE_TIMEOUT_MS = 5 * 60_000;
const RENDER_TIMEOUT_MS = 60_000;
const HEALTH_TIMEOUT_MS = 5_000;

/** Returns the origin, or null. X-rays must never leave this computer. */
export function parseBaseUrl(text: string): string | null {
  let url: URL;
  try {
    url = new URL(text.trim());
  } catch {
    return null;
  }
  const plain = url.pathname === '/' && !url.search && !url.hash && !url.username && !url.password;
  return url.protocol === 'http:' && LOOPBACK.has(url.hostname) && plain ? url.origin : null;
}

export function createHttpClient(baseUrl: string): CxrClient {
  const origin = parseBaseUrl(baseUrl);
  if (!origin) throw new Error('only http://127.0.0.1 and http://localhost are allowed');

  async function call<T>(
    path: string,
    init: RequestInit,
    timeoutMs: number,
    signal: AbortSignal,
    read: (response: Response) => Promise<T>,
  ): Promise<T> {
    const timeout = AbortSignal.timeout(timeoutMs);
    const fail = (error: unknown): never => {
      if (signal.aborted) throw signal.reason;
      if (timeout.aborted) throw new ServiceError('timeout');
      throw new ServiceError('unreachable', String(error));
    };
    const response = await fetch(origin + path, {
      ...init,
      signal: AbortSignal.any([signal, timeout]),
      redirect: 'error', // a redirect could point away from this computer
      credentials: 'omit',
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
    }).catch(fail);
    if (!response.ok) {
      throw new ServiceError(response.status < 500 ? 'rejected' : 'server', `HTTP ${response.status} ${path}`);
    }
    return read(response).catch((error: unknown) => {
      if (error instanceof SyntaxError) throw new ServiceError('bad_response', 'bukan JSON');
      return fail(error);
    });
  }

  const form = (image: Blob) => {
    const body = new FormData();
    // A fixed name: file names often hold a patient's name or number.
    body.set('image', image, 'image');
    return body;
  };

  return {
    async analyze({ image, question, width, height }, signal) {
      const body = form(image);
      body.set('question', question);
      const json = await call<unknown>('/analyze', { method: 'POST', body }, ANALYZE_TIMEOUT_MS, signal, (r) => r.json());
      return checkAnalysis(json, width, height);
    },
    async render(dicom, signal) {
      const png = await call('/render', { method: 'POST', body: form(dicom) }, RENDER_TIMEOUT_MS, signal, (r) => r.blob());
      if (png.type !== 'image/png') throw new ServiceError('bad_response', `jenis berkas ${png.type || 'kosong'}`);
      return png;
    },
    async health(signal) {
      const json = await call<unknown>('/health', {}, HEALTH_TIMEOUT_MS, signal, (r) => r.json());
      const result = v.safeParse(HealthSchema, json);
      if (!result.success) throw new ServiceError('bad_response', '/health');
      return result.output;
    },
  };
}
