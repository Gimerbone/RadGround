import { describe, expect, it, vi } from 'vitest';
import { ServiceError, type ServiceClient } from '../src/lib/client';
import type { Analysis, Classification, Description, DetectorOutput, Priorities, Review, ReviewInput, Study } from '../src/lib/contracts';
import { StartError, type Desktop } from '../src/lib/desktop';
import { ReadError, siftToOpen, sourceOf, type Source } from '../src/lib/files';
import type { Box } from '../src/lib/geometry';
import { Workspace } from '../src/lib/workspace.svelte';
import python from './fixtures/contracts.json';

const ai = python.analyses.found.detector as DetectorOutput;
const study: Study = {
  study_id: 'a'.repeat(64),
  kind: 'png',
  width: ai.width,
  height: ai.height,
  midline_px: ai.midline_px,
  warnings: [],
  tag_groups: [],
  all_tags: [],
  review: null,
};
const file = (name = 'x.png') => new File(['x'], name);
const source = (name = 'x.png') => sourceOf({ file: file(name), path: name });
const stored = (input: ReviewInput, revision: number): Review => {
  const { base_revision: _, ...rest } = input;
  return { ...rest, study_id: study.study_id, revision, saved_at: '2026-12-27T08:00:00Z' };
};
/** A promise that the test settles. */
function later<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((a, b) => ([resolve, reject] = [a, b]));
  return { promise, resolve, reject };
}
const settle = () => new Promise((done) => setTimeout(done));

async function setup(options: { detector?: string | null; classifier?: string | null; vlm?: string | null; client?: Partial<ServiceClient>; desktop?: Partial<Desktop>; open?: boolean } = {}) {
  let revision = 0;
  const client = {
    health: vi.fn(async () => ({ status: 'ok' as const, models: { detector: options.detector ?? null, classifier: options.classifier ?? null, vlm: options.vlm ?? null } })),
    prepare: vi.fn(async () => ({ ready: { detector: false, classifier: false, vlm: options.vlm != null } })),
    study: vi.fn(async () => study),
    render: vi.fn(async () => new Blob(['png'])),
    detect: vi.fn(async () => ai),
    classify: vi.fn(async () => python.classification as Classification),
    describe: vi.fn(async () => python.description as Description),
    analyze: vi.fn(async () => Promise.reject(new ServiceError('no_model'))),
    priorities: vi.fn(async (): Promise<Priorities> => ({ revision: 0, saved_at: null, set_by: '', levels: {} })),
    savePriorities: vi.fn(async () => Promise.reject(new ServiceError('server'))),
    ...options.client,
    saveReview: vi.fn<ServiceClient['saveReview']>(options.client?.saveReview ?? (async (_, input) => stored(input, ++revision))),
  } satisfies ServiceClient;
  const desktop = {
    connect: vi.fn(async () => ({ port: 5000, token: 't'.repeat(64) })),
    setUnsaved: vi.fn(async () => {}),
    closeWindow: vi.fn(async () => {}),
    ...options.desktop,
  } satisfies Desktop;
  const makeClient = vi.fn(() => client);
  const ws = new Workspace(desktop, makeClient);
  if (options.open !== false) {
    await ws.connect();
    await ws.openFile(source());
    await settle();
  }
  return { ws, client, desktop, makeClient };
}

function draw(ws: Workspace, box: Box = [100, 100, 300, 300]) {
  ws.pending = box;
  ws.addPending('ILD');
}

describe('starting the service', () => {
  it('uses the port and token of the window', async () => {
    const { ws, makeClient } = await setup({ open: false });
    expect(ws.service.kind).toBe('starting');
    await ws.connect();
    expect(ws.service.kind).toBe('ready');
    expect(makeClient).toHaveBeenCalledWith('http://127.0.0.1:5000', 't'.repeat(64));
  });

  it('says why it failed, and can try again', async () => {
    const connect = vi.fn<Desktop['connect']>().mockRejectedValueOnce(new StartError('Python tidak ada', 'log'));
    connect.mockResolvedValue({ port: 1, token: 't'.repeat(64) });
    const { ws } = await setup({ open: false, desktop: { connect } });
    await ws.connect();
    expect(ws.service).toEqual({ kind: 'failed', message: 'Python tidak ada', detail: 'log' });
    await ws.openFile(source());
    expect(ws.problem?.restart).toBe(true);
    await ws.connect(true);
    expect(connect).toHaveBeenLastCalledWith(true);
    expect(ws.service.kind).toBe('ready');
  });

  it('a service that starts but does not answer is a failure', async () => {
    const health = vi.fn(async () => Promise.reject(new ServiceError('unreachable')));
    const { ws } = await setup({ open: false, client: { health } });
    await ws.connect();
    expect(ws.service.kind).toBe('failed');
  });

  it('loads the models at once, and nothing waits for them', async () => {
    const late = later<{ ready: { detector: boolean; classifier: boolean; vlm: boolean } }>();
    const prepare = vi.fn(() => late.promise);
    const { ws } = await setup({ client: { prepare } });
    expect(prepare).toHaveBeenCalledTimes(1);
    expect([ws.warm, ws.current?.name]).toEqual(['loading', 'x.png']);
    late.resolve({ ready: { detector: true, classifier: true, vlm: true } });
    await settle();
    expect(ws.warm).toBe('ready');
    await ws.connect(true); // a new service has to load them again
    expect(prepare).toHaveBeenCalledTimes(2);
  });

  it('does not try that again after it ended the service', async () => {
    const prepare = vi.fn(async () => Promise.reject(new ServiceError('unreachable')));
    const { ws } = await setup({ client: { prepare } });
    expect([ws.warm, ws.problem, ws.askProblem]).toEqual(['cold', null, null]);
    await ws.connect(true);
    expect(prepare).toHaveBeenCalledTimes(1);
    expect(ws.service.kind).toBe('ready');
  });

  it('a restart by the doctor meanwhile is not such a failure', async () => {
    const first = later<never>();
    const prepare = vi.fn<ServiceClient['prepare']>().mockReturnValueOnce(first.promise);
    prepare.mockResolvedValue({ ready: { detector: true, classifier: true, vlm: true } });
    const connect = vi.fn<Desktop['connect']>().mockImplementation(async (restart) => {
      if (restart) first.reject(new ServiceError('unreachable'));
      await settle();
      return { port: 5000, token: 't'.repeat(64) };
    });
    const { ws } = await setup({ client: { prepare }, desktop: { connect } });
    await ws.connect(true);
    await settle();
    expect(prepare).toHaveBeenCalledTimes(2);
    expect(ws.warm).toBe('ready');
  });

  it('opens a file that was dropped too early', async () => {
    const { ws } = await setup({ open: false });
    await ws.openFile(source());
    expect(ws.current).toBeNull();
    await ws.connect();
    expect(ws.current?.name).toBe('x.png');
  });

  it('keeps the open review when the service is started again', async () => {
    const { ws } = await setup();
    draw(ws);
    await ws.connect(true);
    expect(ws.edits.findings).toHaveLength(1);
    expect(await ws.save('draft')).toBe(true);
  });
});

describe('automatic findings', () => {
  it('are the starting point, and not a change by the doctor', async () => {
    const { ws } = await setup({ detector: 'd1' });
    expect(ws.edits.findings.map((f) => f.aiId)).toEqual(['F1', 'F2', 'F3']);
    expect(ws.dirty).toBe(false);
    expect(ws.history.past).toHaveLength(0);
  });

  it('without a model nothing is asked of it', async () => {
    const { ws, client } = await setup();
    expect(ws.detect).toBe('no_model');
    expect(client.detect).not.toHaveBeenCalled();
    draw(ws);
    expect(ws.dirty).toBe(true);
  });

  it('503 no_model is not an error', async () => {
    const detect = vi.fn(async () => Promise.reject(new ServiceError('no_model')));
    const { ws } = await setup({ detector: 'd1', client: { detect } });
    expect(ws.detect).toBe('no_model');
    expect(ws.detectProblem).toBeNull();
  });

  it('join the work that began before they came, and undo does not remove them', async () => {
    const late = later<DetectorOutput>();
    const { ws } = await setup({ detector: 'd1', client: { detect: () => late.promise } });
    draw(ws);
    late.resolve(ai);
    await settle();
    expect(ws.edits.findings.map((f) => f.id)).toEqual(['D1', 'D2', 'D3', 'D4']);
    ws.undo();
    expect(ws.edits.findings.map((f) => f.aiId)).toEqual(['F1', 'F2', 'F3']);
    expect(ws.dirty).toBe(false);
  });

  it('are only offered once a review is saved', async () => {
    const late = later<DetectorOutput>();
    const { ws, client } = await setup({ detector: 'd1', client: { detect: () => late.promise } });
    draw(ws);
    await ws.save('draft');
    late.resolve(ai);
    await settle();
    expect(ws.detect).toBe('offered');
    expect(ws.edits.findings).toHaveLength(1);
    expect(client.saveReview.mock.lastCall?.[1].ai).toBeNull();
    ws.acceptOffer();
    expect(ws.edits.findings).toHaveLength(4);
    expect(ws.dirty).toBe(true);
    await ws.save('draft');
    expect(client.saveReview.mock.lastCall?.[1].ai).toBe(ai);
  });

  it('the whole picture is judged after the boxes, also when a review is already stored', async () => {
    const detect = vi.fn(async () => ai);
    const classify = vi.fn(async () => python.classification as Classification);
    const { ws, client } = await setup({ detector: 'd1', classifier: 'k1', client: { detect, classify } });
    expect(ws.classify).toBe('done');
    expect(detect.mock.invocationCallOrder[0]).toBeLessThan(classify.mock.invocationCallOrder[0]!);
    expect(ws.dirty).toBe(false);
    expect(ws.edits.findings).toHaveLength(3); // a suspicion never becomes a finding by itself
    await ws.save('draft');
    expect(JSON.stringify(client.saveReview.mock.lastCall)).not.toContain('Atelectasis');

    const review = stored({ base_revision: 0, width: ai.width, height: ai.height, midline_px: ai.midline_px, status: 'final', reviewer: 'dr. A', note: '', findings: [], ai }, 1);
    const again = await setup({ detector: 'd1', classifier: 'k1', client: { study: vi.fn(async () => ({ ...study, review })) } });
    expect(again.client.detect).not.toHaveBeenCalled();
    expect(again.ws.classes).not.toBeNull();
  });

  it('without boxes there is no second opinion, and trying again brings both', async () => {
    const detect = vi.fn<ServiceClient['detect']>().mockRejectedValueOnce(new ServiceError('server')).mockResolvedValue(ai);
    const { ws, client } = await setup({ detector: 'd1', classifier: 'k1', client: { detect } });
    expect([ws.detect, ws.classify]).toEqual(['failed', 'idle']);
    expect(client.classify).not.toHaveBeenCalled();
    await ws.retryDetector();
    expect([ws.detect, ws.classify]).toEqual(['done', 'done']);
  });

  it('a classification that fails leaves the boxes alone, and one of a closed picture is dropped', async () => {
    const classify = vi.fn<ServiceClient['classify']>().mockRejectedValueOnce(new ServiceError('server'));
    const { ws } = await setup({ detector: 'd1', classifier: 'k1', client: { classify } });
    expect([ws.detect, ws.classify, ws.edits.findings.length]).toEqual(['done', 'failed', 3]);
    const late = later<Classification>();
    classify.mockReturnValueOnce(late.promise);
    void ws.retryClassifier();
    expect(ws.classify).toBe('running');
    ws.close();
    late.resolve(python.classification as Classification);
    await settle();
    expect([ws.classes, ws.classify]).toEqual([null, 'idle']);
  });

  it('the photo is put into words last, and never becomes part of the review', async () => {
    const classify = vi.fn(async () => python.classification as Classification);
    const describe = vi.fn(async () => python.description as Description);
    const { ws, client } = await setup({ detector: 'd1', classifier: 'k1', vlm: 'm1', client: { classify, describe } });
    expect([ws.describe, ws.description, ws.dirty]).toEqual(['done', python.description, false]);
    expect(classify.mock.invocationCallOrder[0]).toBeLessThan(describe.mock.invocationCallOrder[0]!);
    await ws.save('draft');
    expect(JSON.stringify(client.saveReview.mock.lastCall)).not.toContain('garis patah');
    ws.close();
    expect([ws.describe, ws.description]).toEqual(['idle', null]);
    const without = await setup({ detector: 'd1', classifier: 'k1' });
    expect(without.client.describe).not.toHaveBeenCalled();
  });

  it('a full graphics card is no error: the doctor can ask for the description later', async () => {
    const prepare = vi.fn(async () => ({ ready: { detector: true, classifier: true, vlm: false } }));
    const describe = vi.fn<ServiceClient['describe']>().mockRejectedValueOnce(new ServiceError('no_room')).mockResolvedValue(python.description as Description);
    const { ws } = await setup({ detector: 'd1', vlm: 'm1', client: { prepare, describe } });
    expect([ws.describe, ws.describeProblem]).toEqual(['no_room', null]);
    expect(describe).not.toHaveBeenCalled();
    await ws.describeNow();
    expect(ws.describe).toBe('no_room');
    await ws.describeNow();
    expect([ws.describe, ws.warm]).toEqual(['done', 'ready']);
  });

  it('a question interrupts the description, which then starts again', async () => {
    const first = later<Description>();
    const describe = vi.fn<ServiceClient['describe']>().mockReturnValueOnce(first.promise).mockResolvedValue(python.description as Description);
    const answer = later<Analysis>();
    const { ws } = await setup({ detector: 'd1', vlm: 'm1', client: { describe, analyze: vi.fn(() => answer.promise) } });
    expect(ws.describe).toBe('running');
    void ws.ask('Apakah ada pneumonia?');
    first.reject(new ServiceError('interrupted'));
    await settle();
    expect([ws.describe, ws.describeProblem, describe.mock.calls.length]).toEqual(['idle', null, 1]);
    answer.resolve(python.analyses.look as unknown as Analysis);
    await settle();
    expect([ws.asking, ws.describe, describe.mock.calls.length]).toEqual([false, 'done', 2]);
  });

  it('a description that is interrupted again and again is given up', async () => {
    const describe = vi.fn<ServiceClient['describe']>().mockRejectedValue(new ServiceError('interrupted'));
    const { ws } = await setup({ detector: 'd1', vlm: 'm1', client: { describe } });
    expect([ws.describe, describe.mock.calls.length]).toEqual(['idle', 3]);
  });

  it('of a picture that was closed are dropped', async () => {
    const late = later<DetectorOutput>();
    const detect = vi.fn<ServiceClient['detect']>().mockReturnValueOnce(late.promise).mockResolvedValue({ ...ai, findings: [] });
    const { ws } = await setup({ detector: 'd1', client: { detect } });
    await ws.openFile(source('second.png'));
    await settle();
    late.resolve(ai);
    await settle();
    expect(ws.edits.findings).toHaveLength(0);
  });
});

describe('editing', () => {
  it('changes, removes, restores and reverts without touching the AI version', async () => {
    const { ws } = await setup({ detector: 'd1' });
    const before = structuredClone(ai);
    ws.change('D1', { label: 'ILD', box: [0, 0, 50, 50] });
    ws.revert('D1');
    expect(ws.edits.findings[0]).toMatchObject({ label: ai.findings[0]!.label, box: ai.findings[0]!.box_xyxy_px });
    ws.select('D2');
    ws.remove('D2');
    expect(ws.selected).toBeNull();
    ws.restore('F2');
    expect(ws.edits.findings.at(-1)).toMatchObject({ id: 'D4', aiId: 'F2' });
    expect(ws.ai).toEqual(before);
    ws.undo();
    ws.undo();
    expect(ws.edits.findings.map((f) => f.id)).toEqual(['D1', 'D2', 'D3']);
    ws.redo();
    expect(ws.edits.findings.map((f) => f.id)).toEqual(['D1', 'D3']);
  });

  it('arrow keys in a row are one step', async () => {
    const { ws } = await setup();
    draw(ws);
    ws.change('D1', { box: [101, 100, 301, 300] }, 'nudge');
    ws.change('D1', { box: [102, 100, 302, 300] }, 'nudge');
    ws.undo();
    expect(ws.edits.findings[0]!.box).toEqual([100, 100, 300, 300]);
  });

  it('undoing everything means there is nothing to save', async () => {
    const { ws } = await setup();
    draw(ws);
    ws.setNote('x');
    expect(ws.dirty).toBe(true);
    ws.undo();
    ws.undo();
    expect(ws.dirty).toBe(false);
  });
});

describe('saving', () => {
  it('counts revisions, and work done meanwhile stays unsaved', async () => {
    const first = later<Review>();
    const saveReview = vi.fn<ServiceClient['saveReview']>();
    saveReview.mockReturnValueOnce(first.promise).mockImplementation(async (_, input) => stored(input, 2));
    const { ws } = await setup({ client: { saveReview } });
    draw(ws);
    const saving = ws.save('draft');
    draw(ws);
    expect(await ws.save('draft')).toBe(false); // one at a time
    first.resolve(stored(saveReview.mock.calls[0]![1], 1));
    expect(await saving).toBe(true);
    expect(saveReview.mock.calls[0]![1].findings).toHaveLength(1);
    expect(ws.dirty).toBe(true);
    await ws.save('draft');
    expect(saveReview.mock.calls[1]![1]).toMatchObject({ base_revision: 1 });
    expect(ws.dirty).toBe(false);
  });

  it('stores a normal X-ray as a final review without findings', async () => {
    const { ws, client } = await setup();
    ws.reviewer = 'dr. A';
    expect(await ws.save('final')).toBe(true);
    expect(client.saveReview.mock.lastCall?.[1]).toMatchObject({ status: 'final', findings: [], reviewer: 'dr. A' });
    expect(ws.saved).toMatchObject({ status: 'final', revision: 1 });
  });

  it('a box without a name is not lost silently', async () => {
    const { ws, client } = await setup();
    ws.pending = [1, 1, 50, 50];
    expect(ws.dirty).toBe(true);
    expect(await ws.save('draft')).toBe(false);
    expect(ws.saveProblem).not.toBeNull();
    expect(client.saveReview).not.toHaveBeenCalled();
  });

  it('a failed save keeps the work', async () => {
    const saveReview = vi.fn(async () => Promise.reject(new ServiceError('unreachable')));
    const { ws } = await setup({ client: { saveReview } });
    draw(ws);
    expect(await ws.save('draft')).toBe(false);
    expect(ws.saveProblem?.restart).toBe(true);
    expect(ws.dirty).toBe(true);
  });

  it('opening the same file again loads its review, with its AI version', async () => {
    const first = await setup({ detector: 'd1' });
    first.ws.remove('D2');
    first.ws.reviewer = 'dr. A';
    await first.ws.save('final');
    const review = stored(first.client.saveReview.mock.lastCall![1], 1);
    const { ws, client } = await setup({ detector: 'd1', client: { study: async () => ({ ...study, review }) } });
    expect(ws.edits.findings.map((f) => f.id)).toEqual(['D1', 'D3']);
    expect(ws.saved).toMatchObject({ status: 'final', reviewer: 'dr. A' });
    expect(ws.ai).toEqual(ai);
    expect(ws.dirty).toBe(false);
    expect(client.detect).not.toHaveBeenCalled();
    expect(ws.reviewer).toBe(''); // the next save may be by someone else
  });
});

describe('409', () => {
  async function conflicted() {
    const theirs = stored(
      { base_revision: 3, width: ai.width, height: ai.height, midline_px: ai.midline_px, status: 'final', reviewer: 'dr. B', note: 'B', findings: [], ai: null },
      4,
    );
    const saveReview = vi.fn<ServiceClient['saveReview']>();
    saveReview.mockRejectedValueOnce(new ServiceError('conflict', '', undefined, theirs));
    saveReview.mockImplementation(async (_, input) => stored(input, input.base_revision + 1));
    const all = await setup({ client: { saveReview } });
    draw(all.ws);
    expect(await all.ws.save('draft')).toBe(false);
    expect(all.ws.conflict?.current.reviewer).toBe('dr. B');
    expect(all.ws.dirty).toBe(true);
    return { ...all, saveReview };
  }

  it('can save the own version on top', async () => {
    const { ws, saveReview } = await conflicted();
    expect(await ws.resolveConflict('mine')).toBe(true);
    expect(saveReview.mock.lastCall?.[1]).toMatchObject({ base_revision: 4 });
    expect(saveReview.mock.lastCall?.[1].findings).toHaveLength(1);
    expect(ws.saved?.revision).toBe(5);
    expect(ws.conflict).toBeNull();
  });

  it('can load the newer version', async () => {
    const { ws } = await conflicted();
    await ws.resolveConflict('load');
    expect(ws.edits).toEqual({ findings: [], note: 'B' });
    expect(ws.saved).toMatchObject({ revision: 4, reviewer: 'dr. B' });
    expect(ws.dirty).toBe(false);
  });

  it('can be put off without losing anything', async () => {
    const { ws } = await conflicted();
    await ws.resolveConflict('later');
    expect(ws.edits.findings).toHaveLength(1);
    expect(ws.dirty).toBe(true);
  });
});

describe('unsaved work', () => {
  it('nothing is asked when there is nothing to lose', async () => {
    const { ws, desktop } = await setup();
    await ws.closeWindow();
    expect(ws.leaving).toBeNull();
    expect(desktop.closeWindow).toHaveBeenCalled();
  });

  it.each([
    ['stay', false, 0],
    ['discard', true, 0],
    ['save', true, 1],
  ] as const)('%s', async (choice, opens, saves) => {
    const { ws, client } = await setup();
    draw(ws);
    const opening = ws.openFile(source('next.png'));
    await settle();
    expect(ws.current?.name).toBe('x.png');
    expect(await ws.guard()).toBe(false); // the question is not asked twice
    ws.leaving!(choice);
    await opening;
    expect(ws.current?.name).toBe(opens ? 'next.png' : 'x.png');
    expect(client.saveReview).toHaveBeenCalledTimes(saves);
    expect(ws.dirty).toBe(!opens);
  });

  it('stays when saving fails', async () => {
    const saveReview = vi.fn(async () => Promise.reject(new ServiceError('server')));
    const { ws, desktop } = await setup({ client: { saveReview } });
    draw(ws);
    const closing = ws.closeWindow();
    await settle();
    ws.leaving!('save');
    await closing;
    expect(desktop.closeWindow).not.toHaveBeenCalled();
    expect(ws.dirty).toBe(true);
  });

  it('a file that cannot be read leaves the open picture alone', async () => {
    const studyCall = vi.fn<ServiceClient['study']>().mockResolvedValueOnce(study).mockRejectedValue(new ServiceError('not_an_image'));
    const { ws } = await setup({ client: { study: studyCall } });
    await ws.openFile(source('broken.png'));
    expect(ws.problem?.message).toContain('bukan DICOM');
    expect(ws.current?.name).toBe('x.png');
  });
});

describe('a list of pictures', () => {
  const names = ['a.png', 'b.png', 'c.png'];
  const idOf = (blob: Blob) => (blob as File).name.charAt(0).repeat(64);
  const studyOf = (blob: Blob): Study => ({ ...study, study_id: idOf(blob) });
  const sources = () => ({ kept: names.map(source), skipped: 0 });
  const saveReview: ServiceClient['saveReview'] = async (of, input) => ({ ...stored(input, input.base_revision + 1), study_id: of.study_id });

  async function list(client: Partial<ServiceClient> = {}, detector: string | null = 'd1') {
    const all = await setup({ open: false, detector, client: { study: vi.fn(async (blob: Blob) => studyOf(blob)), saveReview, ...client } });
    await all.ws.connect();
    await all.ws.openFiles(sources());
    await settle();
    return all;
  }

  it('several files are a list, one file is not', async () => {
    const { ws } = await list();
    expect(ws.current).toBeNull();
    expect(ws.batch.cases.map((c) => c.state)).toEqual(['done', 'done', 'done']);
    const single = await setup();
    await single.ws.openFiles({ kept: [source()], skipped: 0 });
    expect(single.ws.batch.active).toBe(false);
    expect(single.ws.current?.name).toBe('x.png');
  });

  it('starts when the service does', async () => {
    const { ws } = await setup({ open: false, detector: 'd1', client: { study: async (blob) => studyOf(blob) } });
    await ws.openFiles(sources());
    expect(ws.batch).toMatchObject({ blocked: true, run: 'running' });
    await ws.connect();
    await settle();
    expect(ws.batch.run).toBe('done');
    expect(ws.priorities.state).toBe('ready');
  });

  it('nothing that can be an X-ray is said, not ignored', async () => {
    const { ws } = await setup();
    await ws.openFiles(siftToOpen(['a.txt', 'b.txt'].map((name) => ({ file: file(name), path: name }))));
    expect(ws.problem?.message).toContain('Tidak ada foto');
    expect(ws.current?.name).toBe('x.png');
  });

  it('an opened case uses the result that is already there', async () => {
    const { ws, client } = await list();
    expect(client.detect).toHaveBeenCalledTimes(3);
    await ws.openCase(2);
    await settle();
    expect(ws.batch.open).toBe(2);
    expect(ws.edits.findings).toHaveLength(3);
    expect(ws.dirty).toBe(false);
    expect(client.detect).toHaveBeenCalledTimes(3);
  });

  it('an opened case goes before the rest', async () => {
    const first = later<DetectorOutput>();
    const seen: string[] = [];
    const detect = vi.fn<ServiceClient['detect']>(async (blob) => {
      seen.push((blob as File).name);
      return seen.length === 1 ? first.promise : ai;
    });
    const { ws } = await list({ detect });
    expect(seen).toEqual(['a.png']);
    await ws.openCase(3);
    first.resolve(ai);
    await settle();
    expect(seen).toEqual(['a.png', 'c.png', 'b.png']);
    expect(ws.batch.run).toBe('done');
  });

  it('a case that is being checked is waited for, not checked twice', async () => {
    const first = later<DetectorOutput>();
    const detect = vi.fn<ServiceClient['detect']>().mockReturnValueOnce(first.promise).mockResolvedValue({ ...ai, findings: [] });
    const { ws } = await list({ detect });
    await ws.openCase(1);
    expect(ws.detect).toBe('running');
    first.resolve(ai);
    await settle();
    expect(ws.edits.findings).toHaveLength(3);
    expect(detect).toHaveBeenCalledTimes(3);
  });

  it('a late result never lands on the next picture', async () => {
    const slow = later<DetectorOutput>();
    const detect = vi.fn<ServiceClient['detect']>().mockReturnValueOnce(slow.promise).mockResolvedValue({ ...ai, findings: [] });
    const { ws } = await list({ detect });
    ws.batch.stop();
    await ws.openCase(2);
    await settle();
    await ws.openCase(3);
    await settle();
    slow.resolve(ai);
    await settle();
    expect(ws.batch.open).toBe(3);
    expect(ws.edits.findings).toHaveLength(0);
  });

  it('asks before it leaves unsaved work, also for the next case and for a new list', async () => {
    const { ws } = await list({}, null);
    await ws.openCase(1);
    draw(ws);
    for (const leave of [() => ws.openCase(ws.batch.neighbour(1)), () => ws.openFiles(sources())]) {
      const leaving = leave();
      await settle();
      ws.leaving!('stay');
      await leaving;
      expect(ws.batch.open).toBe(1);
      expect(ws.edits.findings).toHaveLength(1);
    }
  });

  it("a saved review shows in the row, and the case keeps its place", async () => {
    const { ws } = await list();
    await ws.openCase(1);
    await settle();
    const { layout } = ws.batch;
    ws.remove('D1');
    ws.remove('D2');
    ws.reviewer = 'dr. A';
    await ws.save('final');
    expect(ws.batch.find(1)!.review).toEqual({ status: 'final', labels: [ws.edits.findings[0]!.label] });
    expect(ws.batch.layout).toBe(layout);
    expect(ws.batch.stale).toBe(false);
    expect(ws.batch.nextUnreviewed).toBe(2);
  });

  it('a file that cannot be read never leaves the old picture next to the new number', async () => {
    const reading = vi.fn<ServiceClient['study']>(async (blob) =>
      (blob as File).name === 'b.png' ? Promise.reject(new ServiceError('not_an_image')) : studyOf(blob),
    );
    const { ws } = await list({ study: reading });
    await ws.openCase(1);
    await ws.openCase(2);
    expect(ws.current).toBeNull();
    expect(ws.batch.open).toBe(2);
    expect(ws.batch.find(2)).toMatchObject({ state: 'failed', retry: false });
    await ws.openCase(ws.batch.neighbour(1)); // the first order put the broken file on top
    expect(ws.current?.name).toBe('a.png');
  });

  it('a dead service is not the fault of the file', async () => {
    const reading = vi.fn<ServiceClient['study']>(async (blob) => studyOf(blob));
    const health = vi.fn<ServiceClient['health']>(async () => ({ status: 'ok', models: { detector: 'd1', classifier: null, vlm: null } }));
    const { ws } = await list({ study: reading, health });
    await ws.openCase(1);
    reading.mockRejectedValue(new ServiceError('unreachable'));
    health.mockRejectedValue(new ServiceError('unreachable'));
    await ws.openCase(2);
    expect(ws.problem?.restart).toBe(true);
    expect(ws.batch.open).toBe(1);
    expect(ws.batch.find(2)!.state).toBe('done');
  });

  it('a case that is picked while the service starts is opened when it is ready', async () => {
    const { ws } = await setup({ open: false, detector: 'd1', client: { study: async (blob) => studyOf(blob) } });
    await ws.openFiles(sources());
    await ws.openCase(3);
    expect(ws).toMatchObject({ queued: 3, problem: null });
    await ws.connect();
    await settle();
    expect(ws.batch.open).toBe(3);
    expect(ws.queued).toBeNull();
  });

  it('going back to the open case cancels the one that is being opened', async () => {
    const slow = later<Study>();
    const { ws, client } = await list();
    await ws.openCase(1);
    vi.mocked(client.study).mockReturnValueOnce(slow.promise);
    const opening = ws.openCase(2);
    await settle();
    expect(ws.openingCase).toBe(2);
    await ws.openCase(1);
    expect(ws).toMatchObject({ openingCase: null, opening: false });
    slow.resolve(studyOf(file('b.png')));
    await opening;
    expect(ws.batch.open).toBe(1);
    expect(ws.current?.name).toBe('a.png');
  });

  it('a single picture leaves the list alone', async () => {
    const { ws } = await list();
    await ws.openCase(1);
    await ws.openFile(source('x.png'));
    await settle();
    expect(ws.batch.open).toBeNull();
    expect(ws.batch.cases).toHaveLength(3);
  });
});

describe('the home screen', () => {
  const unreadable = (): Source => ({ ...source('hilang.png'), read: () => Promise.reject(new ReadError('Sudah dipindahkan')) });

  it('is where it starts, and gives way to a picture or a list', async () => {
    const { ws } = await setup({ open: false });
    expect(ws).toMatchObject({ home: true, busyWithPictures: false });
    await ws.connect();
    await ws.openFile(source());
    expect(ws).toMatchObject({ home: false, busyWithPictures: true });
    ws.home = true;
    await ws.openFiles({ kept: [source('a.png'), source('b.png')], skipped: 0 });
    expect(ws).toMatchObject({ home: false, current: null, busyWithPictures: true });
  });

  it('keeps every picture that was on screen, but not the demo or one that did not open', async () => {
    const { ws } = await setup();
    await ws.openFile(unreadable());
    expect(ws.problem).toMatchObject({ message: 'Sudah dipindahkan', restart: false });
    expect(ws.current?.name).toBe('x.png');
    await ws.openFiles({ kept: [source('a.png'), source('b.png')], skipped: 0 });
    await ws.openCase(2);
    expect(ws.shelf.recent.map((r) => r.source.name)).toEqual(['b.png', 'x.png']);
  });

  it('stays when the file cannot be opened', async () => {
    const { ws } = await setup();
    ws.home = true;
    await ws.openFile(unreadable());
    expect(ws.home).toBe(true);
  });

  it('a file of the list that is gone is said there, and the rest goes on', async () => {
    const { ws } = await setup({ open: false, detector: 'd1' });
    await ws.connect();
    await ws.openFiles({ kept: [unreadable(), source('b.png')], skipped: 0 });
    await vi.waitFor(() => expect(ws.batch.run).toBe('done'));
    expect(ws.batch.cases.map((c) => [c.state, c.retry])).toEqual([['failed', true], ['done', false]]);
    await ws.openCase(1);
    expect(ws.batch.open).toBe(1);
    expect(ws.batch.find(1)!.problem).toBe('Sudah dipindahkan');
  });
});
