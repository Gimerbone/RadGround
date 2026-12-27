import { describe, expect, it, vi } from 'vitest';
import { ServiceError, type CxrClient } from '../src/lib/client';
import type { DetectorOutput, Review, ReviewInput, Study } from '../src/lib/contracts';
import { StartError, type Desktop } from '../src/lib/desktop';
import type { Box } from '../src/lib/geometry';
import { Workspace } from '../src/lib/workspace.svelte';
import python from './fixtures/contracts.json';

const ai = python.analyses.agree.detector as DetectorOutput;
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

async function setup(options: { detector?: string | null; client?: Partial<CxrClient>; desktop?: Partial<Desktop>; open?: boolean } = {}) {
  let revision = 0;
  const client = {
    health: vi.fn(async () => ({ status: 'ok' as const, models: { detector: options.detector ?? null, vlm: null } })),
    study: vi.fn(async () => study),
    render: vi.fn(async () => new Blob(['png'])),
    detect: vi.fn(async () => ai),
    analyze: vi.fn(async () => Promise.reject(new ServiceError('no_model'))),
    ...options.client,
    saveReview: vi.fn<CxrClient['saveReview']>(options.client?.saveReview ?? (async (_, input) => stored(input, ++revision))),
  } satisfies CxrClient;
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
    await ws.openFile(file());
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
    await ws.openFile(file());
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

  it('opens a file that was dropped too early', async () => {
    const { ws } = await setup({ open: false });
    await ws.openFile(file());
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

  it('of a picture that was closed are dropped', async () => {
    const late = later<DetectorOutput>();
    const detect = vi.fn<CxrClient['detect']>().mockReturnValueOnce(late.promise).mockResolvedValue({ ...ai, findings: [] });
    const { ws } = await setup({ detector: 'd1', client: { detect } });
    await ws.openFile(file('second.png'));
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
    const saveReview = vi.fn<CxrClient['saveReview']>();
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
    const saveReview = vi.fn<CxrClient['saveReview']>();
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
    const opening = ws.openFile(file('next.png'));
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
    const studyCall = vi.fn<CxrClient['study']>().mockResolvedValueOnce(study).mockRejectedValue(new ServiceError('not_an_image'));
    const { ws } = await setup({ client: { study: studyCall } });
    await ws.openFile(file('broken.png'));
    expect(ws.problem?.message).toContain('bukan DICOM');
    expect(ws.current?.name).toBe('x.png');
  });
});
