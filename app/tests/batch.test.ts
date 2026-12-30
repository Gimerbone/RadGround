import { describe, expect, it, vi } from 'vitest';
import { Batch } from '../src/lib/batch.svelte';
import { ServiceError, type ServiceClient } from '../src/lib/client';
import type { Classification, DetectorOutput, Priorities, PrioritiesInput, Review, Study } from '../src/lib/contracts';
import { sourceOf } from '../src/lib/files';
import { PriorityBook } from '../src/lib/priorities.svelte';
import python from './fixtures/contracts.json';

const base = python.analyses.found.detector as DetectorOutput;
const idOf = (name: string) => name.padEnd(64, '0').replace(/[^0-9a-f]/g, 'a');
const studyOf = (name: string, more: Partial<Study> = {}): Study => ({
  study_id: idOf(name),
  kind: 'png',
  width: base.width,
  height: base.height,
  midline_px: base.midline_px,
  warnings: [],
  tag_groups: [],
  all_tags: [],
  review: null,
  ...more,
});
const nameOf = (blob: Blob) => (blob as File).name;
const settle = () => new Promise((done) => setTimeout(done, 5));
const NONE: Priorities = { revision: 0, saved_at: null, set_by: '', levels: {} };

function gate<T>() {
  let open!: (value: T) => void;
  let fail!: (error: unknown) => void;
  const promise = new Promise<T>((a, b) => ([open, fail] = [a, b]));
  return { promise, open, fail };
}

function setup(count = 4, detector: string | null = 'd1', classifier: string | null = null) {
  const makeClient = () => ({
    health: vi.fn(async () => ({ status: 'ok' as const, models: { detector, classifier, vlm: null } })),
    prepare: vi.fn(),
    study: vi.fn(async (blob: Blob) => studyOf(nameOf(blob))),
    detect: vi.fn(async (_: Blob, study: Study) => ({ ...base, image_id: study.study_id })),
    priorities: vi.fn(async () => NONE),
    savePriorities: vi.fn(async ({ base_revision, ...rest }: PrioritiesInput): Promise<Priorities> => ({
      ...rest,
      revision: base_revision + 1,
      saved_at: '2026-12-29T08:00:00Z',
    })),
    classify: vi.fn(async () => python.classification as Classification),
    render: vi.fn(),
    analyze: vi.fn(),
    saveReview: vi.fn(),
  });
  const service = { current: makeClient() as ReturnType<typeof makeClient> | null };
  const client = () => service.current as ServiceClient | null;
  const restart = vi.fn(async () => {
    service.current = makeClient();
  });
  const priorities = new PriorityBook(client);
  const batch = new Batch({ client, restart, priorities });
  const names = Array.from({ length: count }, (_, i) => `${i + 1}.png`);
  const start = () => batch.start(names.map((name) => sourceOf({ file: new File(['x'], name), path: name })), 0);
  const states = () => batch.cases.map((c) => c.state);
  return { batch, service, restart, priorities, start, states, first: service.current!, makeClient };
}
const calls = (fn: { mock: { calls: unknown[][] } }) => fn.mock.calls.map(([blob]) => nameOf(blob as Blob));
const dead = () => Promise.reject(new ServiceError('unreachable'));

describe('screening', () => {
  it('goes through the files one at a time, in order', async () => {
    const { batch, start, first } = setup();
    let running = 0;
    first.detect.mockImplementation(async () => {
      expect(++running).toBe(1);
      await settle();
      running--;
      return base;
    });
    start();
    await vi.waitFor(() => expect(batch.run).toBe('done'));
    expect(calls(first.study)).toEqual(['1.png', '2.png', '3.png', '4.png']);
    expect(batch.finished).toBe(4);
  });

  it('keeps no tags and no pixels', async () => {
    const { batch, start, first } = setup(1);
    const secret = [{ tag: '(0010,0010)', name: 'Nama', value: 'RAHASIA' }];
    first.study.mockResolvedValue(studyOf('1.png', { all_tags: secret, tag_groups: [{ title: 'Pasien', tags: secret }] }));
    start();
    await settle();
    expect(JSON.stringify(batch.cases)).not.toContain('RAHASIA');
  });

  it('pause finishes the file at hand, and go on continues after it', async () => {
    const { batch, start, first, states } = setup();
    const slow = gate<DetectorOutput>();
    first.detect.mockReturnValueOnce(slow.promise);
    start();
    await settle();
    batch.pause();
    slow.open(base);
    await settle();
    expect(states()).toEqual(['done', 'waiting', 'waiting', 'waiting']);
    expect(batch.run).toBe('paused');
    batch.resume();
    await settle();
    expect(batch.run).toBe('done');
    expect(first.detect).toHaveBeenCalledTimes(4);
  });

  it('pause and go on at once does not start a second worker', async () => {
    const { batch, start, first } = setup();
    const slow = gate<DetectorOutput>();
    first.detect.mockReturnValueOnce(slow.promise);
    start();
    await settle();
    batch.pause();
    batch.resume();
    await settle();
    expect(first.study).toHaveBeenCalledTimes(1);
    slow.open(base);
    await settle();
    expect(calls(first.study)).toEqual(['1.png', '2.png', '3.png', '4.png']);
  });

  it('stop drops the file at hand, and its late answer changes nothing', async () => {
    const { batch, start, first, states } = setup();
    const slow = gate<DetectorOutput>();
    first.detect.mockReturnValueOnce(slow.promise);
    start();
    await settle();
    batch.stop();
    expect(states()).toEqual(['waiting', 'waiting', 'waiting', 'waiting']);
    slow.open(base);
    await settle();
    expect(batch.cases.every((c) => c.ai === null)).toBe(true);
    batch.resume();
    await settle();
    expect(batch.finished).toBe(4);
  });

  it('a new list ends the old one', async () => {
    const { batch, start, first } = setup();
    const slow = gate<DetectorOutput>();
    first.detect.mockReturnValueOnce(slow.promise);
    start();
    await settle();
    batch.start([sourceOf({ file: new File(['x'], 'neu.png'), path: 'neu.png' })], 2);
    slow.open({ ...base, findings: [] });
    await settle();
    expect(batch.cases).toHaveLength(1);
    expect(batch.cases[0]!.ai!.findings).toHaveLength(3);
    expect(batch.skipped).toBe(2);
  });

  it('waits while the doctor works on a picture', async () => {
    const { batch, start, first } = setup();
    const reading = gate<Study>();
    first.study.mockReturnValueOnce(reading.promise);
    const doctor = gate<void>();
    start();
    await settle();
    const urgent = batch.urgent(() => doctor.promise);
    reading.open(studyOf('1.png'));
    await settle();
    expect(first.detect).not.toHaveBeenCalled(); // also between the two steps of one file
    doctor.open();
    await urgent;
    await settle();
    expect(batch.run).toBe('done');
  });

  it('a review brings the AI result it was based on', async () => {
    const { batch, start, first } = setup(1);
    const review = { status: 'final', findings: [], ai: base } as unknown as Review;
    first.study.mockResolvedValue(studyOf('1.png', { review }));
    start();
    await settle();
    expect(first.detect).not.toHaveBeenCalled();
    expect(batch.cases[0]).toMatchObject({ state: 'done', ai: base, review: { status: 'final', labels: [] } });
  });
});

describe('failures', () => {
  it('a bad file does not end the list, and is not tried in vain', async () => {
    const { batch, start, first, states } = setup();
    first.study.mockRejectedValueOnce(new ServiceError('not_an_image', '', 'Berkas rusak.'));
    start();
    await settle();
    expect(states()).toEqual(['failed', 'done', 'done', 'done']);
    expect(batch.cases[0]).toMatchObject({ problem: 'Berkas rusak.', retry: false });
    expect(batch.retryable).toBe(0);
    batch.updateOrder();
    expect(batch.layout).toMatchObject({ checks: 1 });
    expect(batch.layout.order[0]).toBe(1);
  });

  it('what may work later can be tried again', async () => {
    const { batch, start, first, states } = setup();
    first.detect.mockRejectedValueOnce(new ServiceError('server'));
    start();
    await settle();
    expect(states()).toEqual(['failed', 'done', 'done', 'done']);
    batch.retryFailed();
    await settle();
    expect(states()).toEqual(['done', 'done', 'done', 'done']);
    expect(batch.run).toBe('done');
  });

  it('a file that was moved is not taken for a dead service', async () => {
    const { batch, start, first, restart } = setup();
    first.study.mockImplementationOnce(dead);
    start();
    await settle();
    expect(restart).not.toHaveBeenCalled();
    expect(batch.cases[0]).toMatchObject({ state: 'failed', retry: true });
    expect(batch.cases[0]!.problem).toContain('dipindahkan');
    expect(batch.run).toBe('done');
  });

  it('a service that stops is started again, and nothing is lost', async () => {
    const { batch, start, first, restart, states } = setup();
    first.detect.mockImplementationOnce(async () => base).mockImplementationOnce(() => (first.health.mockImplementation(dead), dead()));
    const again = restart.getMockImplementation()!;
    let waiting = false;
    restart.mockImplementation(async () => ((waiting = batch.blocked), again()));
    start();
    await settle();
    expect(waiting).toBe(true); // and the list says so
    expect(batch.blocked).toBe(false);
    expect(restart).toHaveBeenCalledTimes(1);
    expect(states()).toEqual(['done', 'done', 'done', 'done']);
  });

  it('waits when the service does not come back, and goes on by itself when it does', async () => {
    const { batch, service, start, first, restart, states, makeClient } = setup();
    first.health.mockImplementationOnce(first.health.getMockImplementation()!).mockImplementation(dead);
    first.study.mockImplementation(dead);
    restart.mockImplementation(async () => void (service.current = null));
    start();
    await settle();
    expect(batch).toMatchObject({ run: 'running', blocked: true });
    expect(states()).toEqual(['waiting', 'waiting', 'waiting', 'waiting']);
    service.current = makeClient();
    batch.serviceReady();
    await settle();
    expect(batch).toMatchObject({ run: 'done', blocked: false });
  });

  it('a file that brings the service down twice is left out', async () => {
    const { batch, service, start, restart, states, makeClient } = setup();
    const fragile = () => {
      const client = makeClient();
      client.detect.mockImplementation(async (blob) => (nameOf(blob) === '2.png' ? (client.health.mockImplementation(dead), dead()) : base));
      return client;
    };
    service.current = fragile();
    restart.mockImplementation(async () => void (service.current = fragile()));
    start();
    await vi.waitFor(() => expect(batch.run).toBe('done'));
    expect(states()).toEqual(['done', 'failed', 'done', 'done']);
    expect(restart).toHaveBeenCalledTimes(2);
  });

  it('a service that always stops is not started forever', async () => {
    const { batch, service, start, restart, makeClient } = setup(20);
    const broken = () => {
      const client = makeClient();
      client.study.mockImplementation(() => (client.health.mockImplementation(dead), dead()));
      return client;
    };
    service.current = broken();
    restart.mockImplementation(async () => void (service.current = broken()));
    start();
    await vi.waitFor(() => expect(batch.run).toBe('paused'));
    expect(restart.mock.calls.length).toBeLessThan(4);
    expect(batch.trouble).not.toBe('');
  });
});

describe('without a detector', () => {
  it('reads the files and keeps their order', async () => {
    const { batch, start, first } = setup(3, null);
    start();
    await settle();
    expect(first.detect).not.toHaveBeenCalled();
    expect(batch).toMatchObject({ run: 'done', hasDetector: false, stale: false, finished: 3 });
  });

  it('checks the files when a detector appears', async () => {
    const { batch, service, start, makeClient } = setup(2, null);
    start();
    await settle();
    const better = makeClient();
    better.health.mockResolvedValue({ status: 'ok', models: { detector: 'neu', classifier: null, vlm: null as never } });
    service.current = better;
    batch.serviceReady();
    await settle();
    expect(better.detect).toHaveBeenCalledTimes(2);
    expect(batch.cases.every((c) => c.ai)).toBe(true);
  });

  it('503 no_model is not a failure of the file', async () => {
    const { batch, start, first, states } = setup(2);
    first.detect.mockRejectedValue(new ServiceError('no_model'));
    start();
    await settle();
    expect(states()).toEqual(['done', 'done']);
    expect(batch.hasDetector).toBe(false);
    expect(first.detect).toHaveBeenCalledTimes(1);
  });
});

describe('the list under the doctor', () => {
  async function scored(scores: number[], open: number | null = null) {
    const all = setup(scores.length);
    all.first.detect.mockImplementation(async (blob) => {
      const score = scores[Number.parseInt(nameOf(blob)) - 1]!;
      return { ...base, findings: score ? [{ ...base.findings[0]!, score }] : [] };
    });
    all.start();
    all.batch.open = open;
    await settle();
    return all;
  }

  it('gets its first order by itself when nothing is open, and only that one', async () => {
    const { batch } = await scored([0.1, 0.5, 0, 0.9]);
    expect(batch.layout.order).toEqual([4, 2, 1, 3]);
    expect(batch).toMatchObject({ stale: false, sorted: true });
    batch.recordAi(3, { ...base, findings: [{ ...base.findings[0]!, score: 1 }] });
    batch.resume();
    await settle();
    expect(batch.layout.order).toEqual([4, 2, 1, 3]);
    expect(batch.stale).toBe(true);
  });

  it('moves only when the doctor asks', async () => {
    const { batch } = await scored([0.1, 0.5, 0, 0.9], 1);
    expect(batch.layout.order).toEqual([1, 2, 3, 4]);
    expect(batch).toMatchObject({ stale: true, sorted: false });
    batch.updateOrder();
    expect(batch.layout.order).toEqual([1, 4, 2, 3]);
    expect(batch).toMatchObject({ stale: false, sorted: true });
  });

  it('goes to the neighbours on screen, and to the next one without a finished review', async () => {
    const { batch } = await scored([0.1, 0.5, 0.2, 0.9]); // 4 2 3 1
    expect(batch.neighbour(1)).toBe(4);
    batch.open = 4;
    expect(batch.neighbour(-1)).toBeNull();
    expect(batch.neighbour(1)).toBe(2);
    expect(batch.neighbour(1, 2)).toBe(3); // 2 is still being opened
    const finish = (n: number) => batch.recordReview({ study_id: idOf(`${n}.png`), status: 'final', findings: [] } as unknown as Review);
    finish(2);
    expect(batch.nextUnreviewed).toBe(3);
    finish(4);
    batch.filter = 'open';
    expect(batch.visible.map((c) => c.number)).toEqual([4, 3, 1]); // the open one stays
    expect(batch.neighbour(1)).toBe(3);
    batch.open = 1;
    finish(1);
    expect(batch.nextUnreviewed).toBe(3); // round to the top
    finish(3);
    expect(batch.nextUnreviewed).toBeNull();
  });
});

describe('priorities', () => {
  it('nothing is preset, and a name is stored with them', async () => {
    const { priorities, first } = setup();
    await priorities.load();
    expect(priorities).toMatchObject({ isSet: false, state: 'ready' });
    expect(await priorities.save({ Pneumothorax: 'high' }, ' dr. A ')).toBe(true);
    expect(first.savePriorities).toHaveBeenCalledWith({ base_revision: 0, set_by: 'dr. A', levels: { Pneumothorax: 'high' } });
    expect(priorities.levels).toEqual({ Pneumothorax: 'high' });
  });

  it('409 lets the doctor choose', async () => {
    const newer: Priorities = { revision: 4, saved_at: '2026-12-29T08:00:00Z', set_by: 'dr. B', levels: { ILD: 'low' } };
    const { priorities, first } = setup();
    await priorities.load();
    first.savePriorities.mockRejectedValueOnce(new ServiceError('conflict', '', undefined, newer));
    expect(await priorities.save({ ILD: 'high' }, 'dr. A')).toBe(false);
    expect(priorities.conflict).toBe(newer);
    expect(priorities.levels).toEqual({});
    expect(await priorities.save({ ILD: 'high' }, 'dr. A', newer.revision)).toBe(true);
    expect(priorities.stored).toMatchObject({ revision: 5, set_by: 'dr. A' });
    priorities.accept(newer);
    expect(priorities.levels).toEqual({ ILD: 'low' });
  });

  it('a failure is not taken for "not set"', async () => {
    const { priorities, first } = setup();
    first.priorities.mockImplementation(dead);
    await priorities.load();
    expect(priorities.state).toBe('failed');
    expect(priorities.problem).not.toBe('');
  });
});

describe('the second opinion', () => {
  it('is asked for every picture without a review, after its boxes', async () => {
    const { batch, start, first } = setup(3, 'd1', 'k1');
    const review = { status: 'final', findings: [], ai: base } as unknown as Review;
    first.study.mockImplementation(async (blob) => studyOf(nameOf(blob), nameOf(blob) === '2.png' ? { review } : {}));
    start();
    await vi.waitFor(() => expect(batch.run).toBe('done'));
    expect(first.classify).toHaveBeenCalledTimes(2);
    expect(first.detect.mock.invocationCallOrder[0]).toBeLessThan(first.classify.mock.invocationCallOrder[0]!);
    expect(batch.cases.map((c) => c.hints)).toEqual([['Atelectasis'], null, ['Atelectasis']]);
  });

  it('is not asked for while it or the detector is missing', async () => {
    for (const [detector, classifier] of [['d1', null], [null, 'k1']] as const) {
      const { batch, start, first } = setup(2, detector, classifier);
      start();
      await vi.waitFor(() => expect(batch.run).toBe('done'));
      expect(first.classify).not.toHaveBeenCalled();
      expect(batch.cases[0]).toMatchObject({ state: 'done', hints: null });
    }
  });

  it('that fails can be tried again, and the boxes stay', async () => {
    const { batch, start, first } = setup(1, 'd1', 'k1');
    first.classify.mockRejectedValueOnce(new ServiceError('server'));
    start();
    await vi.waitFor(() => expect(batch.cases[0]).toMatchObject({ state: 'failed', retry: true }));
    expect(batch.cases[0]!.ai).not.toBeNull();
    batch.retryFailed();
    await vi.waitFor(() => expect(batch.cases[0]).toMatchObject({ state: 'done', hints: ['Atelectasis'] }));
    expect(first.detect).toHaveBeenCalledTimes(1);
  });
});
