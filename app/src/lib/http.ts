import * as v from 'valibot';
import { checkAnalysis, checkClasses, checkDescription, checkDetector, parse, ServiceError, type ServiceClient } from './client';
import { ErrorSchema, FILE_LIMIT, HealthSchema, PreparedSchema, PrioritiesSchema, ReviewSchema, StudySchema, type Pointed, type Priorities, type Review } from './contracts';

const LOOPBACK = new Set(['127.0.0.1', 'localhost']);
const SECOND = 1000;
// The first question or detection also loads a model, which is slow on a small card.
const TIMEOUT = { health: 10, file: 90, model: 600, save: 20 };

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

export function createHttpClient(baseUrl: string, token: string): ServiceClient {
  const origin = parseBaseUrl(baseUrl);
  if (!origin) throw new Error('only http://127.0.0.1 and http://localhost are allowed');

  async function call<T>(
    path: string,
    seconds: number,
    signal: AbortSignal | undefined,
    init: RequestInit,
    read: (response: Response) => Promise<T>,
    stored?: StoredSchema,
  ): Promise<T> {
    const timeout = AbortSignal.timeout(seconds * SECOND);
    try {
      const response = await fetch(origin + path, {
        ...init,
        headers: { ...init.headers, 'X-CXR-Token': token },
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
        redirect: 'error', // a redirect could point away from this computer
        credentials: 'omit',
        cache: 'no-store',
        referrerPolicy: 'no-referrer',
      });
      if (!response.ok) throw await readError(response, path, stored);
      return await read(response);
    } catch (error) {
      if (error instanceof ServiceError) throw error;
      if (signal?.aborted) throw signal.reason;
      if (timeout.aborted) throw new ServiceError('timeout', path);
      if (error instanceof SyntaxError) throw new ServiceError('bad_response', `${path}: bukan JSON`);
      throw new ServiceError('unreachable', `${path}: ${String(error)}`);
    }
  }

  const json = (response: Response): Promise<unknown> => response.json();

  function form(file: Blob, question?: string, about?: Pointed[]): RequestInit {
    if (file.size > FILE_LIMIT) throw new ServiceError('too_large');
    const body = new FormData();
    // A fixed name: file names often hold a patient's name or number.
    body.set('image', file, 'image');
    if (question !== undefined) body.set('question', question);
    if (about?.length) body.set('about', JSON.stringify(about));
    return { method: 'POST', body };
  }

  const put = (path: string, input: object, signal: AbortSignal | undefined, stored: StoredSchema) =>
    call(path, TIMEOUT.save, signal, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) }, json, stored);

  return {
    health: async (signal) => parse(HealthSchema, await call('/health', TIMEOUT.health, signal, {}, json), '/health'),

    prepare: async (signal) => parse(PreparedSchema, await call('/prepare', TIMEOUT.model, signal, { method: 'POST' }, json), '/prepare'),

    study: async (file, signal) => parse(StudySchema, await call('/study', TIMEOUT.file, signal, form(file), json), '/study'),

    async render(file, signal) {
      const png = await call('/render', TIMEOUT.file, signal, form(file), (response) => response.blob());
      if (png.type !== 'image/png') throw new ServiceError('bad_response', `/render: ${png.type || 'tanpa jenis'}`);
      return png;
    },

    detect: async (file, study, signal) => checkDetector(await call('/detect', TIMEOUT.model, signal, form(file), json), study),

    classify: async (file, signal) => checkClasses(await call('/classify', TIMEOUT.model, signal, form(file), json)),

    describe: async (file, signal) => checkDescription(await call('/describe', TIMEOUT.model, signal, form(file), json)),

    analyze: async (file, question, about, study, signal) =>
      checkAnalysis(await call('/analyze', TIMEOUT.model, signal, form(file, question, about), json), study),

    async saveReview(study, input, signal) {
      const review = parse(ReviewSchema, await put(`/reviews/${study.study_id}`, input, signal, ReviewSchema), '/reviews');
      if (review.study_id !== study.study_id || review.revision <= input.base_revision) {
        throw new ServiceError('bad_response', '/reviews: tinjauan lain');
      }
      return review;
    },

    priorities: async (signal) => parse(PrioritiesSchema, await call('/priorities', TIMEOUT.health, signal, {}, json), '/priorities'),

    async savePriorities(input, signal) {
      const priorities = parse(PrioritiesSchema, await put('/priorities', input, signal, PrioritiesSchema), '/priorities');
      if (priorities.revision <= input.base_revision) throw new ServiceError('bad_response', '/priorities: versi lain');
      return priorities;
    },
  };
}

/** What a conflict brings along. */
type StoredSchema = v.GenericSchema<unknown, Review | Priorities>;

async function readError(response: Response, path: string, stored?: StoredSchema): Promise<ServiceError> {
  const detail = `HTTP ${response.status} ${path.replace(/[0-9a-f]{64}/, '...')}`;
  const body: unknown = await response.json().catch(() => null);
  const known = v.safeParse(ErrorSchema, body);
  if (!known.success) return new ServiceError(response.status < 500 ? 'invalid' : 'server', detail);
  const { code, message } = known.output;
  if (code !== 'conflict' || !stored) return new ServiceError(code, detail, message);
  const current = parse(stored, (body as { current?: unknown }).current, '409 current');
  return new ServiceError('conflict', detail, message, current);
}
