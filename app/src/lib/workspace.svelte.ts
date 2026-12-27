/**
 * Everything that happens on the screen, without the screen itself: the service, the open
 * picture, the doctor's changes, saving, and questions. Components only read it and call it.
 */
import { ServiceError, type CxrClient } from './client';
import type { Analysis, DetectorOutput, Label, Review, Study } from './contracts';
import { createDemoClient, drawDemoPicture } from './demo';
import { StartError, type Desktop } from './desktop';
import type { Box } from './geometry';
import { commit, everyState, mapHistory, redo, seal, startHistory, undo } from './history';
import { createHttpClient } from './http';
import {
  addAiFindings,
  aiFindingOf,
  buildReview,
  EMPTY,
  freeId,
  fromAi,
  fromReview,
  sameEdits,
  type DoctorFinding,
  type Edits,
} from './review';

export type ServiceState =
  | { kind: 'starting' }
  | { kind: 'ready' }
  | { kind: 'failed'; message: string; detail: string };

export interface OpenStudy {
  file: Blob;
  name: string;
  url: string;
  study: Study;
}

export interface Problem {
  message: string;
  detail: string;
  restart: boolean;
}

/** no_model: there is no detector yet. offered: it found something after the review was saved. */
export type DetectState = 'idle' | 'running' | 'no_model' | 'done' | 'offered' | 'failed';

export interface Saved {
  revision: number;
  at: string;
  status: Review['status'];
  reviewer: string;
}

export type LeaveChoice = 'save' | 'discard' | 'stay';

const isAbort = (error: unknown) => error instanceof DOMException && error.name === 'AbortError';

const NOT_RUNNING: Problem = { message: 'Layanan belum berjalan.', detail: '', restart: true };

function problemOf(error: unknown): Problem {
  if (error instanceof ServiceError) return { message: error.message, detail: error.detail, restart: error.restartHelps };
  return { message: 'Terjadi kesalahan yang tidak dikenal.', detail: String(error), restart: false };
}

export class Workspace {
  service = $state.raw<ServiceState>({ kind: 'starting' });
  models = $state.raw<{ detector: string | null; vlm: string | null }>({ detector: null, vlm: null });
  demo = $state(false);

  current = $state.raw<OpenStudy | null>(null);
  opening = $state(false);
  /** Dropped or picked while the service was still starting. */
  queued = $state.raw<File | null>(null);
  problem = $state.raw<Problem | null>(null);

  detect = $state<DetectState>('idle');
  detectProblem = $state.raw<Problem | null>(null);
  /** The AI's version. Never changed after it arrives. */
  ai = $state.raw<DetectorOutput | null>(null);
  offer = $state.raw<DetectorOutput | null>(null);

  history = $state.raw(startHistory(EMPTY));
  selected = $state<string | null>(null);
  hovered = $state<string | null>(null);
  /** A box while it is being dragged. Not a change yet. */
  preview = $state.raw<{ id: string; box: Box } | null>(null);
  /** A drawn box that has no finding name yet, so it is not part of the review. */
  pending = $state.raw<Box | null>(null);

  /** Typed by the doctor at this screen. Never taken from a stored review: it may be someone else's. */
  reviewer = $state('');
  saved = $state.raw<Saved | null>(null);
  saving = $state(false);
  saveProblem = $state.raw<Problem | null>(null);
  conflict = $state.raw<{ current: Review; status: Review['status'] } | null>(null);
  leaving = $state.raw<((choice: LeaveChoice) => void) | null>(null);

  answer = $state.raw<{ question: string; analysis: Analysis } | null>(null);
  asking = $state(false);
  askProblem = $state.raw<Problem | null>(null);

  #baseline = $state.raw<Edits>(EMPTY);
  #midline = $state.raw<number | null>(null);
  #serviceClient: CxrClient | null = null;
  #demoClient: CxrClient | null = null;
  #jobs = { open: new AbortController(), detect: new AbortController(), ask: new AbortController() };
  #desktop: Desktop;
  #makeClient: typeof createHttpClient;

  constructor(desktop: Desktop, makeClient = createHttpClient) {
    this.#desktop = desktop;
    this.#makeClient = makeClient;
  }

  // ---- service ----

  async connect(restart = false): Promise<void> {
    this.service = { kind: 'starting' };
    this.problem = this.saveProblem = null;
    try {
      const { port, token } = await this.#desktop.connect(restart);
      await this.useService(`http://127.0.0.1:${port}`, token);
    } catch (error) {
      this.#serviceClient = null;
      const detail = error instanceof StartError || error instanceof ServiceError ? error.detail : String(error);
      this.service = { kind: 'failed', message: error instanceof Error ? error.message : 'Layanan tidak dapat dijalankan.', detail };
    }
  }

  /** Also used by the developer setting, for a service that was started by hand. */
  async useService(baseUrl: string, token: string): Promise<void> {
    const client = this.#makeClient(baseUrl, token);
    const { models } = await client.health();
    this.#serviceClient = client;
    if (!this.demo) this.models = models;
    this.service = { kind: 'ready' };
    const file = this.queued;
    this.queued = null;
    if (file) await this.openFile(file);
  }

  get #client(): CxrClient | null {
    return this.demo ? this.#demoClient : this.#serviceClient;
  }

  // ---- opening ----

  async openFile(file: File): Promise<void> {
    if (!this.#serviceClient) {
      if (this.service.kind === 'starting') this.queued = file;
      else this.problem = NOT_RUNNING;
      return;
    }
    if (await this.guard()) await this.#open(file, file.name, this.#serviceClient, false);
  }

  async openDemo(): Promise<void> {
    if (!(await this.guard())) return;
    const picture = await drawDemoPicture();
    this.#demoClient = createDemoClient(picture);
    await this.#open(picture, 'Gambar demo', this.#demoClient, true);
  }

  /** What is on screen stays until the new picture is ready. */
  async #open(file: Blob, name: string, client: CxrClient, demo: boolean): Promise<void> {
    const { signal } = this.#restartJob('open');
    this.opening = true;
    this.problem = null;
    try {
      const [study, png] = await Promise.all([client.study(file, signal), client.render(file, signal)]);
      if (signal.aborted) return;
      this.#show({ file, name, url: URL.createObjectURL(png), study }, demo);
      void this.#runDetector();
    } catch (error) {
      if (!signal.aborted) this.problem = problemOf(error);
    } finally {
      if (!signal.aborted) this.opening = false;
    }
  }

  #show(next: OpenStudy, demo: boolean): void {
    this.close();
    this.demo = demo;
    this.current = next;
    const { review, midline_px } = next.study;
    if (review) this.#load(review);
    else this.#midline = midline_px;
  }

  close(): void {
    this.#restartJob('detect');
    this.#restartJob('ask');
    if (this.current) URL.revokeObjectURL(this.current.url);
    this.current = null;
    this.demo = false;
    this.ai = this.offer = null;
    this.detect = 'idle';
    this.detectProblem = null;
    this.saved = null;
    this.saveProblem = null;
    this.conflict = null;
    this.answer = null;
    this.asking = false;
    this.askProblem = null;
    this.#reset(EMPTY);
  }

  #reset(edits: Edits): void {
    this.history = startHistory(edits);
    this.#baseline = edits;
    this.selected = this.hovered = null;
    this.preview = null;
    this.pending = null;
  }

  #load(review: Review): void {
    this.#reset(fromReview(review));
    this.ai = review.ai;
    // The stored sides were measured from this midline.
    this.#midline = review.midline_px;
    this.#remember(review);
  }

  #remember({ revision, saved_at, status, reviewer }: Review): void {
    this.saved = { revision, at: saved_at, status, reviewer };
  }

  #restartJob(name: 'open' | 'detect' | 'ask'): AbortController {
    this.#jobs[name].abort();
    return (this.#jobs[name] = new AbortController());
  }

  // ---- automatic findings ----

  async #runDetector(): Promise<void> {
    const { current } = this;
    const client = this.#client;
    if (!current || !client || this.ai) return;
    const { signal } = this.#restartJob('detect');
    this.detect = 'running';
    this.detectProblem = null;
    try {
      const { models } = await client.health(signal);
      if (signal.aborted) return;
      this.models = models;
      if (!models.detector) {
        this.detect = 'no_model';
        return;
      }
      const ai = await client.detect(current.file, current.study, signal);
      if (!signal.aborted) this.#receive(ai);
    } catch (error) {
      if (signal.aborted) return;
      const noModel = error instanceof ServiceError && error.kind === 'no_model';
      this.detect = noModel ? 'no_model' : 'failed';
      if (!noModel) this.detectProblem = problemOf(error);
    }
  }

  retryDetector = (): Promise<void> => this.#runDetector();

  /**
   * Before the first save, AI findings join the list behind everything the doctor did, so undo
   * never removes them. A saved review is a statement by the doctor: then they are only offered.
   */
  #receive(ai: DetectorOutput): void {
    if (this.saved || this.saving) {
      this.offer = ai;
      this.detect = 'offered';
      return;
    }
    const first = freeId(everyState(this.history));
    this.history = mapHistory(this.history, (state) => addAiFindings(state, ai, first));
    this.#baseline = addAiFindings(this.#baseline, ai, first);
    this.ai = ai;
    this.detect = 'done';
  }

  acceptOffer = (): void => {
    const ai = this.offer;
    if (!ai) return;
    this.offer = null;
    this.ai = ai;
    this.detect = 'done';
    this.#commit(addAiFindings(this.edits, ai, this.#freeId()));
  };

  // ---- editing ----

  get edits(): Edits {
    return this.history.present;
  }

  get selectedFinding(): DoctorFinding | undefined {
    return this.edits.findings.find((f) => f.id === this.selected);
  }

  get midline(): number | null {
    return this.#midline;
  }

  boxOf(finding: DoctorFinding): Box {
    return this.preview?.id === finding.id ? this.preview.box : finding.box;
  }

  #freeId(): number {
    return freeId(everyState(this.history));
  }

  #commit(next: Edits, key: string | null = null): void {
    this.history = commit(this.history, next, key);
  }

  select(id: string | null): void {
    if (id === this.selected) return;
    this.selected = id;
    this.history = seal(this.history);
  }

  /** The same `key` in a row counts as one step for undo. */
  change(id: string, change: Partial<Pick<DoctorFinding, 'label' | 'box' | 'note'>>, key: string | null = null): void {
    const { edits } = this;
    this.#commit({ ...edits, findings: edits.findings.map((f) => (f.id === id ? { ...f, ...change } : f)) }, key && `${key}:${id}`);
  }

  setNote(note: string): void {
    this.#commit({ ...this.edits, note }, 'note');
  }

  /** The drawn box becomes a finding once it has a name. */
  addPending(label: Label): void {
    if (!this.pending) return;
    const finding: DoctorFinding = { id: `D${this.#freeId()}`, label, box: this.pending, note: '', aiId: null };
    this.pending = null;
    this.#commit({ ...this.edits, findings: [...this.edits.findings, finding] });
    this.selected = finding.id;
  }

  remove(id: string): void {
    this.#commit({ ...this.edits, findings: this.edits.findings.filter((f) => f.id !== id) });
    if (this.selected === id) this.selected = null;
    if (this.hovered === id) this.hovered = null;
  }

  /** Brings back an AI finding the doctor removed. */
  restore(aiId: string): void {
    const source = this.ai?.findings.find((f) => f.id === aiId);
    if (!source) return;
    const finding = fromAi(source, this.#freeId());
    this.#commit({ ...this.edits, findings: [...this.edits.findings, finding] });
    this.selected = finding.id;
  }

  /** Undoes the doctor's changes to one AI finding. The note stays. */
  revert(id: string): void {
    const finding = this.edits.findings.find((f) => f.id === id);
    const source = finding && aiFindingOf(finding, this.ai);
    if (source) this.change(id, { label: source.label, box: [...source.box_xyxy_px] });
  }

  undo = (): void => this.#travel(undo(this.history));
  redo = (): void => this.#travel(redo(this.history));

  #travel(history: typeof this.history): void {
    this.history = history;
    this.preview = null;
    if (!this.selectedFinding) this.selected = null;
  }

  // ---- saving ----

  get dirty(): boolean {
    return this.pending !== null || !sameEdits(this.edits, this.#baseline);
  }

  /** Returns true when the review is stored. `base` is given when the doctor decided about a conflict. */
  async save(status: Review['status'], base = this.saved?.revision ?? 0): Promise<boolean> {
    const { current, edits } = this;
    const client = this.#client;
    if (!current || this.saving) return false;
    if (!client) {
      this.saveProblem = NOT_RUNNING;
      return false;
    }
    if (this.pending) {
      this.saveProblem = { message: 'Pilih jenis temuan untuk kotak baru dulu, lalu simpan lagi.', detail: '', restart: false };
      return false;
    }
    this.saving = true;
    this.saveProblem = null;
    this.conflict = null;
    this.history = seal(this.history);
    try {
      const frame = { ...current.study, midline_px: this.#midline };
      const input = buildReview(edits, frame, this.ai, { status, reviewer: this.reviewer, baseRevision: base });
      const review = await client.saveReview(current.study, input);
      if (this.current !== current) return false;
      this.#remember(review);
      this.#baseline = edits; // changes made while saving stay unsaved
      return true;
    } catch (error) {
      if (this.current !== current) return false;
      if (error instanceof ServiceError && error.current) this.conflict = { current: error.current, status };
      else this.saveProblem = problemOf(error);
      return false;
    } finally {
      this.saving = false;
    }
  }

  resolveConflict(choice: 'load' | 'mine' | 'later'): Promise<boolean> | void {
    const { conflict } = this;
    this.conflict = null;
    if (!conflict || choice === 'later') return;
    if (choice === 'mine') return this.save(conflict.status, conflict.current.revision);
    this.offer = null;
    this.#restartJob('detect');
    this.#load(conflict.current);
    this.detect = this.ai ? 'done' : 'idle';
    if (!this.ai) void this.#runDetector();
  }

  // ---- leaving ----

  /** Resolves to true when it is fine to replace or close what is on screen. */
  async guard(): Promise<boolean> {
    if (!this.dirty) return true;
    if (this.leaving) return false; // already asking
    const choice = await new Promise<LeaveChoice>((resolve) => (this.leaving = resolve));
    this.leaving = null;
    if (choice === 'save') return this.save('draft');
    return choice === 'discard';
  }

  async closeWindow(): Promise<void> {
    await this.#desktop.setUnsaved(true); // tells main.rs that the question is on screen
    if (await this.guard()) await this.#desktop.closeWindow();
  }

  reportUnsaved(unsaved: boolean): void {
    void this.#desktop.setUnsaved(unsaved);
  }

  // ---- questions ----

  get canAsk(): boolean {
    return this.models.vlm !== null && this.models.detector !== null;
  }

  async ask(question: string): Promise<void> {
    const { current } = this;
    const client = this.#client;
    if (!current || !question) return;
    if (!client) {
      this.askProblem = NOT_RUNNING;
      return;
    }
    const { signal } = this.#restartJob('ask');
    this.answer = null;
    this.askProblem = null;
    this.asking = true;
    try {
      const analysis = await client.analyze(current.file, question, current.study, signal);
      if (!signal.aborted) this.answer = { question, analysis };
    } catch (error) {
      if (!signal.aborted && !isAbort(error)) this.askProblem = problemOf(error);
    } finally {
      if (!signal.aborted) this.asking = false;
    }
  }

  stopAsking = (): void => {
    this.#restartJob('ask');
    this.asking = false;
  };
}
