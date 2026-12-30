/**
 * Everything that happens on the screen, without the screen itself: the service, the open
 * picture, the doctor's changes, saving, and questions. Components only read it and call it.
 */
import { Batch, faultOfFile, type Fault } from './batch.svelte';
import { ServiceError, type CxrClient, type ServiceClient } from './client';
import { MOST_POINTED, type Analysis, type Classification, type Description, type DetectorOutput, type Health, type Label, type Pointed, type Review, type Study } from './contracts';
import { createDemoClient, drawDemoPicture } from './demo';
import { StartError, type Desktop } from './desktop';
import type { Disk } from './disk';
import { ReadError, type Found, type Source } from './files';
import type { Box } from './geometry';
import { commit, everyState, mapHistory, redo, seal, startHistory, undo } from './history';
import { createHttpClient } from './http';
import { PriorityBook } from './priorities.svelte';
import { Shelf } from './shelf.svelte';
import {
  addAiFindings,
  aiFindingOf,
  buildReview,
  EMPTY,
  freeId,
  fromAi,
  fromReview,
  numberOf,
  originOf,
  removedFrom,
  sameEdits,
  type DoctorFinding,
  type Edits,
} from './review';
import type { Asked } from './suggest';
import { numbersIn } from './text';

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

export type ClassifyState = 'idle' | 'running' | 'no_model' | 'done' | 'failed';

/** no_room: other programs use the graphics card, so nothing is wrong and the doctor may ask for it. */
export type DescribeState = 'idle' | 'waiting' | 'running' | 'no_room' | 'done' | 'failed';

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
  if (error instanceof ReadError) return { message: error.message, detail: '', restart: false };
  return { message: 'Terjadi kesalahan yang tidak dikenal.', detail: String(error), restart: false };
}

export class Workspace {
  service = $state.raw<ServiceState>({ kind: 'starting' });
  models = $state.raw<Health['models']>({ detector: null, classifier: null, vlm: null });
  /** MedGemma: not loaded, so the first question waits for it; being loaded; ready. */
  warm = $state<'cold' | 'loading' | 'ready'>('cold');
  demo = $state(false);

  /** The doctor went back to the home screen. What is open stays open. */
  home = $state(true);
  current = $state.raw<OpenStudy | null>(null);
  opening = $state(false);
  /** The case of the list that is being opened. */
  openingCase = $state<number | null>(null);
  /** Looking which files of a folder can be X-rays. */
  gathering = $state(false);
  /** Dropped or picked while the service was still starting. */
  queued = $state.raw<Source | number | null>(null);
  problem = $state.raw<Problem | null>(null);

  detect = $state<DetectState>('idle');
  detectProblem = $state.raw<Problem | null>(null);
  /** The AI's version. Never changed after it arrives. */
  ai = $state.raw<DetectorOutput | null>(null);
  offer = $state.raw<DetectorOutput | null>(null);

  /** The second opinion on the whole picture. It has no boxes, so it never enters the review by itself. */
  classes = $state.raw<Classification | null>(null);
  classify = $state<ClassifyState>('idle');
  classifyProblem = $state.raw<Problem | null>(null);

  /** The photo in words. Like the second opinion it never enters the review by itself. */
  description = $state.raw<Description | null>(null);
  describe = $state<DescribeState>('idle');
  describeProblem = $state.raw<Problem | null>(null);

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

  answer = $state.raw<{ question: string; about: Pointed[]; analysis: Analysis } | null>(null);
  /** Every question about this photo that was answered. Only for suggesting the next one, never stored. */
  asked = $state.raw<Asked[]>([]);
  /** The boxes that the next question points to, by the ID of the finding. */
  about = $state.raw<string[]>([]);
  /** Those of them that the last question named. The next question may name others. */
  #named: string[] = [];
  asking = $state(false);
  askProblem = $state.raw<Problem | null>(null);

  /** The doctor may fold the description away, and it stays so for the next photos. */
  descriptionOpen = $state(true);

  readonly shelf: Shelf;
  readonly priorities = new PriorityBook(() => this.#readyClient);
  readonly batch = new Batch({
    client: () => this.#readyClient,
    restart: () => this.connect(true),
    priorities: this.priorities,
  });

  /** Loading the models early once ended the service. Then they load when they are needed. */
  #loadLate = false;
  #preparing: Promise<void> = Promise.resolve();
  #baseline = $state.raw<Edits>(EMPTY);
  #midline = $state.raw<number | null>(null);
  #serviceClient: ServiceClient | null = null;
  #demoClient: CxrClient | null = null;
  #jobs = { open: new AbortController(), detect: new AbortController(), classify: new AbortController(), describe: new AbortController(), ask: new AbortController() };
  #desktop: Desktop;
  #makeClient: typeof createHttpClient;

  constructor(desktop: Desktop, makeClient = createHttpClient, disk: Disk | null = null) {
    this.#desktop = desktop;
    this.#makeClient = makeClient;
    this.shelf = new Shelf(disk);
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
    this.#preparing = this.#prepare(client);
    this.batch.serviceReady();
    if (this.batch.active && this.priorities.state !== 'ready') void this.priorities.load();
    const file = this.queued;
    this.queued = null;
    if (typeof file === 'number') await this.openCase(file);
    else if (file) await this.openFile(file);
  }

  /** Loads the models while the doctor is still choosing a file. */
  async #prepare(client: ServiceClient): Promise<void> {
    this.warm = 'cold';
    if (this.#loadLate) return;
    this.warm = 'loading';
    let ready = false;
    try {
      ready = (await client.prepare()).ready.vlm;
    } catch {
      // What is wrong is said when the model is really needed.
      if (client === this.#readyClient) this.#loadLate = true;
    }
    if (client === this.#serviceClient) this.warm = ready ? 'ready' : 'cold';
  }

  /** Not while it is being started again. */
  get #readyClient(): ServiceClient | null {
    return this.service.kind === 'ready' ? this.#serviceClient : null;
  }

  get #client(): CxrClient | null {
    return this.demo ? this.#demoClient : this.#serviceClient;
  }

  // ---- opening ----

  /** There is something to go back to from the home screen. */
  get busyWithPictures(): boolean {
    return this.current !== null || this.batch.active;
  }

  async openFile(source: Source): Promise<void> {
    const client = this.#clientFor(source);
    if (client && (await this.guard())) await this.#open(source, client);
  }

  /** null: not now. The file waits for a service that is starting. */
  #clientFor(wanted: Source | number): ServiceClient | null {
    if (this.service.kind === 'starting') this.queued = wanted;
    else if (!this.#readyClient) this.problem = NOT_RUNNING;
    return this.#readyClient;
  }

  /** One file is opened. Several become a list, which the AI goes through in the background. */
  async openFiles(gather: Promise<Found> | Found): Promise<void> {
    this.gathering = true;
    this.problem = null;
    let found: Found;
    try {
      found = await gather;
    } catch (error) {
      this.problem = { message: 'Folder ini tidak dapat dibaca.', detail: String(error), restart: false };
      return;
    } finally {
      this.gathering = false;
    }
    const { kept, skipped } = found;
    if (kept.length === 0) this.problem = { message: 'Tidak ada foto DICOM, PNG, atau JPEG di sana.', detail: '', restart: false };
    else if (kept.length === 1) await this.openFile(kept[0]!);
    else if (await this.guard()) {
      this.#cancelOpening();
      this.close();
      this.batch.start(kept, skipped);
      this.home = false;
      if (this.#readyClient) void this.priorities.load();
    }
  }

  /** null: there is no such case, for example after the last one. */
  async openCase(number: number | null): Promise<void> {
    const item = this.batch.find(number);
    if (!item) return;
    if (this.current && number === this.batch.open) return this.#cancelOpening();
    const client = this.#clientFor(item.number);
    if (client && (await this.guard())) await this.#open(item.source, client, item.number);
  }

  #cancelOpening(): void {
    this.#restartJob('open');
    this.opening = false;
    this.openingCase = null;
    this.queued = null;
  }

  async openDemo(): Promise<void> {
    if (!(await this.guard())) return;
    const picture = await drawDemoPicture();
    this.#demoClient = createDemoClient(picture);
    const name = 'Gambar demo';
    await this.#open({ path: name, name, modified: null, disk: null, read: async () => picture }, this.#demoClient);
  }

  /** What is on screen stays until the new picture is ready. */
  async #open(source: Source, client: CxrClient, number: number | null = null): Promise<void> {
    const { signal } = this.#restartJob('open');
    this.opening = true;
    this.openingCase = number;
    this.problem = null;
    try {
      await this.batch.urgent(async () => {
        const file = await source.read();
        if (signal.aborted) return;
        const [study, png] = await Promise.all([client.study(file, signal), client.render(file, signal)]);
        if (signal.aborted) return;
        const demo = client === this.#demoClient;
        this.#show({ file, name: source.path, url: URL.createObjectURL(png), study }, demo, number);
        if (!demo) this.shelf.remember(source);
        void this.#runAi();
      });
    } catch (error) {
      const fault = !signal.aborted && number !== null && this.#serviceClient ? await faultOfFile(error, this.#serviceClient) : null;
      if (signal.aborted) return;
      if (fault) this.#showUnreadable(number!, fault);
      else this.problem = problemOf(error);
    } finally {
      if (!signal.aborted) {
        this.opening = false;
        this.openingCase = null;
      }
    }
  }

  /** In a list, the old picture must not stay next to the number of another one. */
  #showUnreadable(number: number, fault: Fault): void {
    this.close();
    this.batch.recordFailure(number, fault);
    this.batch.open = number;
    this.home = false;
  }

  #show(next: OpenStudy, demo: boolean, number: number | null): void {
    this.close();
    this.demo = demo;
    this.current = next;
    this.home = false;
    if (number !== null) this.batch.opened(number, next.study);
    const { review, midline_px } = next.study;
    if (review) this.#load(review);
    else this.#midline = midline_px;
  }

  close(): void {
    this.#restartJob('detect');
    this.#restartJob('classify');
    this.#restartJob('describe');
    this.#restartJob('ask');
    if (this.current) URL.revokeObjectURL(this.current.url);
    this.current = null;
    this.batch.open = null;
    this.demo = false;
    this.ai = this.offer = null;
    this.detect = 'idle';
    this.detectProblem = null;
    this.classes = null;
    this.classify = 'idle';
    this.classifyProblem = null;
    this.description = null;
    this.describe = 'idle';
    this.describeProblem = null;
    this.saved = null;
    this.saveProblem = null;
    this.conflict = null;
    this.answer = null;
    this.asked = [];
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
    this.about = this.#named = [];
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

  #restartJob(name: 'open' | 'detect' | 'classify' | 'describe' | 'ask'): AbortController {
    this.#jobs[name].abort();
    return (this.#jobs[name] = new AbortController());
  }

  // ---- automatic findings ----

  /** The boxes first: they are what the doctor works with, and the other two need them. */
  async #runAi(): Promise<void> {
    const { current } = this;
    await this.#runDetector();
    if (this.current === current && (this.ai || this.offer)) await this.#runClassifier();
    if (this.current === current && (this.ai || this.offer)) await this.#runDescriber();
  }

  async #runClassifier(): Promise<void> {
    const { current } = this;
    const client = this.#client;
    if (!current || !client || this.classes) return;
    if (!this.models.classifier) {
      this.classify = 'no_model';
      return;
    }
    const { signal } = this.#restartJob('classify');
    this.classify = 'running';
    this.classifyProblem = null;
    try {
      const classes = await this.batch.urgent(() => client.classify(current.file, signal));
      if (signal.aborted) return;
      this.classes = classes;
      this.classify = 'done';
      if (this.batch.open !== null) this.batch.recordClasses(this.batch.open, classes);
    } catch (error) {
      if (signal.aborted) return;
      const noModel = error instanceof ServiceError && error.kind === 'no_model';
      this.classify = noModel ? 'no_model' : 'failed';
      if (!noModel) this.classifyProblem = problemOf(error);
    }
  }

  retryClassifier = (): Promise<void> => this.#runClassifier();

  /** Takes some seconds, so everything else comes first, also a question that is asked meanwhile. */
  async #runDescriber(asked = false, tries = 3): Promise<void> {
    const { current } = this;
    const client = this.#client;
    if (!current || !client || !this.canAsk || this.description || this.describe === 'waiting' || this.describe === 'running') return;
    const { signal } = this.#restartJob('describe');
    this.describe = 'waiting';
    this.describeProblem = null;
    if (!this.demo) await this.#preparing;
    if (signal.aborted) return;
    if (!this.demo && !asked && this.warm !== 'ready') {
      this.describe = 'no_room';
      return;
    }
    this.describe = 'running';
    try {
      const description = await this.batch.urgent(() => client.describe(current.file, signal));
      if (signal.aborted) return;
      this.description = description;
      this.describe = 'done';
      if (!this.demo) this.warm = 'ready';
    } catch (error) {
      if (signal.aborted) return;
      const kind = error instanceof ServiceError ? error.kind : null;
      this.describe = kind === 'interrupted' ? 'idle' : kind === 'no_room' ? 'no_room' : 'failed';
      if (this.describe !== 'idle') this.describeProblem = problemOf(error);
      else if (!this.asking && tries > 1) await this.#runDescriber(asked, tries - 1);
    }
  }

  /** The doctor wants it now, even when another program must make room first. */
  describeNow = (): Promise<void> => this.#runDescriber(true);

  async #runDetector(): Promise<void> {
    const { current } = this;
    const client = this.#client;
    if (!current || !client || this.ai) return;
    const { signal } = this.#restartJob('detect');
    this.detect = 'running';
    this.detectProblem = null;
    try {
      await this.batch.urgent(async () => {
        const ai = await this.#aiFromList(current.study);
        if (signal.aborted) return;
        if (ai) this.#receive(ai);
        const { models } = await client.health(signal);
        if (signal.aborted) return;
        this.models = models;
        if (ai) return;
        if (!models.detector) {
          this.detect = 'no_model';
          return;
        }
        const found = await client.detect(current.file, current.study, signal);
        if (!signal.aborted) this.#receive(found);
      });
    } catch (error) {
      if (signal.aborted || this.ai || this.offer) return;
      const noModel = error instanceof ServiceError && error.kind === 'no_model';
      this.detect = noModel ? 'no_model' : 'failed';
      if (!noModel) this.detectProblem = problemOf(error);
    }
  }

  /** The screening may have looked at this picture already, or be busy with it. */
  async #aiFromList({ study_id }: Study): Promise<DetectorOutput | null> {
    const { open } = this.batch;
    if (open === null) return null;
    return (await this.batch.aiFor(open, study_id)?.catch(() => null)) ?? null;
  }

  retryDetector = (): Promise<void> => this.#runAi();

  /**
   * Before the first save, AI findings join the list behind everything the doctor did, so undo
   * never removes them. A saved review is a statement by the doctor: then they are only offered.
   */
  #receive(ai: DetectorOutput): void {
    if (this.batch.open !== null) this.batch.recordAi(this.batch.open, ai);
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

  /** The doctor's list is no longer what the AI found. */
  get changedAi(): boolean {
    return this.edits.findings.some((f) => originOf(f, this.ai) !== 'ai') || removedFrom(this.edits, this.ai).length > 0;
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
      this.batch.recordReview(review);
      this.#baseline = edits; // changes made while saving stay unsaved
      return true;
    } catch (error) {
      if (this.current !== current) return false;
      if (error instanceof ServiceError && error.current && 'study_id' in error.current) this.conflict = { current: error.current, status };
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
    this.batch.recordReview(conflict.current);
    this.detect = this.ai ? 'done' : 'idle';
    if (!this.ai) void this.#runAi();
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

  /** The findings that the next question points to, in the order of the list. */
  get pointed(): DoctorFinding[] {
    return this.edits.findings.filter((f) => this.about.includes(f.id));
  }

  /** Points to a box, or no longer. `key`: of a finding, or of the AI's box that it came from. */
  point = (key: string): void => {
    const id = this.edits.findings.find((f) => f.id === key || f.aiId === key)?.id;
    if (!id) return;
    if (this.about.includes(id)) this.about = this.about.filter((other) => other !== id);
    else if (this.pointed.length < MOST_POINTED) this.about = [...this.about, id];
  };

  async ask(question: string): Promise<void> {
    const { current } = this;
    const client = this.#client;
    if (!current || !question) return;
    if (!client) {
      this.askProblem = NOT_RUNNING;
      return;
    }
    // "Apa arti kotak 2?" points to it like a click does.
    const numbers = numbersIn(question);
    const known = this.edits.findings.map((f) => f.id);
    const missing = numbers.find((number) => !known.includes(`D${number}`));
    if (missing !== undefined) {
      this.askProblem = { message: `Tidak ada kotak ${missing} pada foto ini.`, detail: '', restart: false };
      return;
    }
    this.about = this.about.filter((id) => !this.#named.includes(id));
    this.#named = numbers.map((number) => `D${number}`).filter((id) => !this.about.includes(id));
    this.about = [...new Set([...this.about, ...this.#named])].slice(0, MOST_POINTED);
    const about = this.pointed.map((f): Pointed => ({ number: numberOf(f.id), label: f.label, box_xyxy_px: f.box }));
    const { signal } = this.#restartJob('ask');
    this.answer = null;
    this.askProblem = null;
    this.asking = true;
    try {
      const analysis = await this.batch.urgent(() => client.analyze(current.file, question, about, current.study, signal));
      if (!signal.aborted) {
        this.answer = { question, about, analysis };
        this.asked = [...this.asked, { question, about: about.map((b) => b.number) }];
      }
      const { verdict } = analysis.checked; // the other two are given without waiting for the language model
      if (verdict !== 'possible' && verdict !== 'cannot_judge' && this.warm === 'cold') this.warm = 'ready';
    } catch (error) {
      if (!signal.aborted && !isAbort(error)) this.askProblem = problemOf(error);
    } finally {
      if (!signal.aborted) this.asking = false;
    }
    if (!signal.aborted) this.#describeAgain();
  }

  /** A question interrupts the description, which then starts anew. */
  #describeAgain(): void {
    if (this.describe === 'idle' && (this.ai || this.offer)) void this.#runDescriber();
  }

  stopAsking = (): void => {
    this.#restartJob('ask');
    this.asking = false;
    this.#describeAgain();
  };
}
