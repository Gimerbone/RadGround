/**
 * Many pictures at once: the AI looks at them one by one in the background, and the doctor goes
 * through the list. Keeps per picture only what the list shows, never pixels or DICOM tags.
 */
import { arrange, FITS, isFinal, sameLayout, type Case, type Filter, type Layout } from './cases';
import { possibleOf } from './classes';
import { ServiceError, type ServiceClient } from './client';
import type { Classification, DetectorOutput, Review, Study } from './contracts';
import { ReadError, type Source } from './files';
import type { PriorityBook } from './priorities.svelte';

export interface BatchLinks {
  /** null while the service is starting or down. */
  client: () => ServiceClient | null;
  restart: () => Promise<void>;
  priorities: PriorityBook;
}

/** What the doctor wants. Waiting for the service is `blocked`, not a state of its own. */
export type Run = 'running' | 'paused' | 'stopped' | 'done';

/** After this many stops of the service without one success in between, a person has to look. */
const MAX_CRASHES = 3;

const summaryOf = ({ status, findings }: Review): Case['review'] => ({ status, labels: [...new Set(findings.map((f) => f.label))] });

export class Batch {
  /** In file order. Replaced, never changed in place. */
  cases = $state.raw<readonly Case[]>([]);
  skipped = $state(0);
  layout = $state.raw<Layout>({ order: [], checks: 0 });
  /** false: still the file order that the list started with. */
  sorted = $state(false);
  filter = $state<Filter>('all');
  /** The case on screen. */
  open = $state<number | null>(null);

  run = $state<Run>('done');
  /** The service is not there. Goes on by itself when it is. */
  blocked = $state(false);
  /** Why the screening paused by itself. */
  trouble = $state('');
  /** null: not known yet. */
  hasDetector = $state<boolean | null>(null);

  #hasClassifier = false;

  #links: BatchLinks;
  #loop: AbortController | null = null;
  /** The client whose models are known. */
  #known: ServiceClient | null = null;
  #urgent = 0;
  #wake: () => void = () => {};
  #checking: { number: number; result: Promise<DetectorOutput> } | null = null;
  #crashes = 0;
  #culprit: number | null = null;

  constructor(links: BatchLinks) {
    this.#links = links;
  }

  // ---- the list ----

  start(sources: Source[], skipped: number): void {
    this.#end();
    this.cases = sources.map((source, i) => ({
      number: i + 1,
      source,
      state: 'waiting',
      problem: '',
      retry: false,
      studyId: null,
      warnings: [],
      ai: null,
      hints: null,
      review: null,
    }));
    this.skipped = skipped;
    this.layout = { order: this.cases.map((c) => c.number), checks: 0 };
    this.sorted = false;
    this.filter = 'all';
    this.open = null;
    this.trouble = '';
    this.#crashes = 0;
    this.resume();
  }

  get active(): boolean {
    return this.cases.length > 0;
  }

  find = (number: number | null): Case | undefined => (number === null ? undefined : this.cases[number - 1]);

  count = (filter: Filter): number => this.cases.filter(FITS[filter]).length;

  /** The AI has nothing left to do for these. */
  get finished(): number {
    return this.cases.filter((c) => c.state !== 'checking' && !this.#pending(c)).length;
  }

  get retryable(): number {
    return this.cases.filter((c) => c.retry).length;
  }

  /** The rows on screen, in order. The open case always stays, also when it no longer fits the filter. */
  get visible(): Case[] {
    return this.layout.order.map((n) => this.find(n)!).filter((c) => c.number === this.open || FITS[this.filter](c));
  }

  get #fresh(): Layout {
    return arrange(this.cases, this.#links.priorities.levels, this.layout, this.open);
  }

  /** The order on screen is no longer the right one. After the first order it changes only when the doctor says so. */
  get stale(): boolean {
    return this.active && !sameLayout(this.#fresh, this.layout);
  }

  updateOrder = (): void => {
    this.layout = this.#fresh;
    this.sorted = true;
  };

  /** The case before (-1) or after (1) this one. */
  neighbour(step: -1 | 1, from = this.open): number | null {
    const { visible } = this;
    const at = visible.findIndex((c) => c.number === from);
    return visible[at < 0 ? 0 : at + step]?.number ?? null;
  }

  /** The next picture without a finished review, from the open one on and then from the top. */
  get nextUnreviewed(): number | null {
    const { order } = this.layout;
    const at = this.open === null ? -1 : order.indexOf(this.open);
    const round = [...order.slice(at + 1), ...order.slice(0, Math.max(at, 0))];
    // A file that cannot be read has no picture to review.
    return round.find((n) => !isFinal(this.find(n)!) && !(this.find(n)!.state === 'failed' && !this.find(n)!.studyId)) ?? null;
  }

  // ---- what became known about a case ----

  /** The doctor opened this case, maybe before its turn. */
  opened(number: number, study: Study): void {
    this.open = number;
    this.#recordStudy(number, study);
    const { state, studyId, ai } = this.find(number)!;
    if (state !== 'failed') return;
    // It can be read after all, or its AI result is there after all.
    if (studyId) this.#update(number, { state: ai ? 'done' : 'waiting', problem: '', retry: false });
    if (this.run === 'done') this.resume();
  }

  #update(number: number, change: Partial<Case>): void {
    this.cases = this.cases.with(number - 1, { ...this.find(number)!, ...change });
  }

  #recordStudy(number: number, { study_id, warnings, review }: Study): void {
    const known = this.find(number)!;
    this.#update(number, {
      studyId: study_id,
      warnings,
      review: review && summaryOf(review),
      // The AI's version that the doctor worked from. It does not have to be made again.
      ai: review?.ai ?? (known.studyId === study_id ? known.ai : null),
      hints: known.studyId === study_id ? known.hints : null,
    });
  }

  recordAi(number: number, ai: DetectorOutput): void {
    this.#update(number, { ai, state: 'done', problem: '', retry: false });
  }

  recordClasses(number: number, classes: Classification): void {
    this.#update(number, { hints: possibleOf(classes).map((f) => f.label) });
  }

  recordFailure(number: number, fault: Fault): void {
    this.#update(number, { state: 'failed', ...fault });
  }

  /** The same picture can be in the list twice. */
  recordReview(review: Review): void {
    this.cases = this.cases.map((c) => (c.studyId === review.study_id ? { ...c, review: summaryOf(review) } : c));
  }

  /** The AI's result for the open picture, if it is there or on its way. */
  aiFor(number: number, studyId: string): Promise<DetectorOutput> | null {
    const known = this.find(number);
    if (known?.ai && known.studyId === studyId) return Promise.resolve(known.ai);
    return this.#checking?.number === number ? this.#checking.result : null;
  }

  // ---- screening ----

  /** Work for the picture the doctor is looking at. The screening starts nothing new meanwhile. */
  async urgent<T>(work: () => Promise<T>): Promise<T> {
    this.#urgent++;
    try {
      return await work();
    } finally {
      this.#urgent--;
      this.#wake();
    }
  }

  /** The service is there again, or is a new one. */
  serviceReady(): void {
    this.#wake();
    if (this.run === 'done' && this.active) this.resume(); // perhaps it has a detector now
  }

  resume = (): void => {
    if (!this.active) return;
    this.run = 'running';
    this.trouble = '';
    this.#wake();
    if (this.#loop) return;
    this.#loop = new AbortController();
    void this.#work(this.#loop.signal);
  };

  /** The file at hand is finished first. */
  pause = (): void => {
    this.run = 'paused';
    this.#wake();
  };

  stop = (): void => {
    this.#end();
    this.run = 'stopped';
  };

  retryFailed = (): void => {
    this.cases = this.cases.map((c) => (c.retry ? { ...c, state: 'waiting', problem: '', retry: false } : c));
    this.#culprit = null;
    this.resume();
  };

  #end(): void {
    this.#loop?.abort();
    this.#loop = null;
    this.#checking = null;
    this.blocked = false;
    this.cases = this.cases.map((c) => (c.state === 'checking' ? { ...c, state: 'waiting' } : c));
    this.#wake();
  }

  #pending = (c: Case): boolean => c.state === 'waiting' || (c.state === 'done' && c.ai === null && this.hasDetector === true);

  async #work(signal: AbortSignal): Promise<void> {
    while (!signal.aborted && this.run === 'running') {
      const client = this.#links.client();
      this.blocked = client === null;
      if (!client || this.#urgent) {
        await new Promise<void>((resolve) => (this.#wake = resolve));
        continue;
      }
      if (client !== this.#known && !(await this.#learnModels(client, signal))) continue;
      const next = this.cases.find(this.#pending);
      if (signal.aborted || this.#urgent) continue;
      if (next) await this.#check(next, client, signal);
      else this.#finish();
    }
    if (signal.aborted) return;
    this.#loop = null;
    this.blocked = false;
  }

  /** The first order comes by itself, unless the doctor is already working with the list. */
  #finish(): void {
    this.run = 'done';
    if (this.hasDetector && !this.sorted && this.open === null) this.updateOrder();
  }

  async #learnModels(client: ServiceClient, signal: AbortSignal): Promise<boolean> {
    try {
      const { models } = await client.health(signal);
      if (signal.aborted) return false;
      this.hasDetector = models.detector !== null;
      this.#hasClassifier = this.hasDetector && models.classifier !== null;
      this.#known = client;
      return true;
    } catch {
      if (!signal.aborted) await this.#recover(client, null);
      return false;
    }
  }

  async #check({ number, source }: Case, client: ServiceClient, signal: AbortSignal): Promise<void> {
    this.#update(number, { state: 'checking' });
    try {
      const file = await source.read();
      if (signal.aborted) return;
      const study = await client.study(file, signal);
      if (signal.aborted) return;
      this.#recordStudy(number, study);
      if (this.hasDetector && !this.find(number)!.ai) {
        // The doctor may have opened a picture meanwhile. That one goes first.
        while (this.#urgent && !signal.aborted) await new Promise<void>((resolve) => (this.#wake = resolve));
        if (signal.aborted) return;
        if (!this.find(number)!.ai) await this.#detect(number, file, study, client, signal);
        if (signal.aborted) return;
      }
      const { review, hints } = this.find(number)!;
      if (this.#hasClassifier && !review && !hints) {
        const classes = await client.classify(file, signal);
        if (signal.aborted) return;
        this.recordClasses(number, classes);
      }
      this.#update(number, { state: 'done', problem: '', retry: false });
      this.#crashes = 0;
    } catch (error) {
      if (!signal.aborted) await this.#failed(number, error, client, signal);
    }
  }

  async #detect(number: number, file: Blob, study: Study, client: ServiceClient, signal: AbortSignal): Promise<void> {
    const result = client.detect(file, study, signal);
    this.#checking = { number, result };
    try {
      const ai = await result;
      if (!signal.aborted) this.recordAi(number, ai);
    } catch (error) {
      if (signal.aborted || !(error instanceof ServiceError && error.kind === 'no_model')) throw error;
      this.hasDetector = false;
    } finally {
      if (this.#checking?.result === result) this.#checking = null;
    }
  }

  async #failed(number: number, error: unknown, client: ServiceClient, signal: AbortSignal): Promise<void> {
    const fault = await faultOfFile(error, client);
    if (signal.aborted) return;
    if (fault) return this.recordFailure(number, fault);
    this.#update(number, { state: 'waiting' });
    await this.#recover(client, number);
  }

  /** The service went away. Starts it again, unless that already happened or keeps failing. */
  async #recover(client: ServiceClient, number: number | null): Promise<void> {
    if (client !== this.#links.client()) return; // someone else saw it too
    this.#crashes++;
    if (number !== null && number === this.#culprit) {
      this.recordFailure(number, { problem: 'Layanan berhenti setiap kali memeriksa foto ini.', retry: true });
    }
    this.#culprit = number;
    if (this.#crashes >= MAX_CRASHES) {
      this.#crashes = 0;
      this.run = 'paused';
      this.trouble = 'Layanan terus berhenti, jadi pemeriksaan dijeda.';
      return;
    }
    this.blocked = true; // until the loop finds the new service
    await this.#links.restart();
  }
}

export type Fault = Pick<Case, 'problem' | 'retry'>;

/** null: it is not this file, the service is gone. One must not be taken for the other. */
export async function faultOfFile(error: unknown, client: ServiceClient): Promise<Fault | null> {
  if (error instanceof ReadError) return { problem: error.message, retry: true };
  if (!(error instanceof ServiceError)) return { problem: 'Terjadi kesalahan yang tidak dikenal.', retry: true };
  if (!error.restartHelps) return { problem: error.message, retry: error.kind === 'bad_response' };
  try {
    await client.health();
  } catch {
    return null;
  }
  // "unreachable" while the service answers: the browser could not read the file.
  const moved = 'Berkas tidak dapat dibaca. Mungkin sudah dipindahkan atau diubah.';
  return { problem: error.kind === 'unreachable' ? moved : error.message, retry: true };
}
