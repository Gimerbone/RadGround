import { createServer, type IncomingMessage, type RequestListener, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { afterEach, describe, expect, it } from 'vitest';
import type { ReviewInput, Study } from '../src/lib/contracts';
import { createHttpClient, parseBaseUrl } from '../src/lib/http';
import python from './fixtures/contracts.json';

describe('address', () => {
  it.each([
    ['http://127.0.0.1:8000', 'http://127.0.0.1:8000'],
    [' http://localhost:9000/ ', 'http://localhost:9000'],
  ])('allows %s', (text, origin) => expect(parseBaseUrl(text)).toBe(origin));

  it.each([
    'http://example.com',
    'http://192.168.1.5:8000',
    'http://0.0.0.0:8000',
    'http://localhost.example.com',
    'http://127.0.0.1@example.com',
    'http://user:x@127.0.0.1:8000',
    'http://127.0.0.1:8000/other',
    'https://127.0.0.1:8000',
    'file:///C:/x',
    '127.0.0.1:8000',
    '',
  ])('refuses %j', (text) => {
    expect(parseBaseUrl(text)).toBeNull();
    expect(() => createHttpClient(text, 't')).toThrow();
  });
});

describe('client', () => {
  let server: Server | undefined;
  afterEach(() => new Promise<void>((done) => (server ? (server.closeAllConnections(), server.close(() => done())) : done())));

  async function serve(listener: RequestListener) {
    server = createServer(listener);
    await new Promise<void>((ready) => server!.listen(0, '127.0.0.1', ready));
    return createHttpClient(`http://127.0.0.1:${(server.address() as AddressInfo).port}`, 'secret');
  }
  const json = (status: number, body: unknown): RequestListener => (_, res) =>
    res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(body));
  const bodyOf = async (req: IncomingMessage) => {
    let text = '';
    for await (const part of req) text += part;
    return text;
  };

  const { detector } = python.analyses.found;
  const study: Study = {
    study_id: 'a'.repeat(64),
    kind: 'png',
    width: detector.width,
    height: detector.height,
    midline_px: detector.midline_px,
    warnings: [],
    tag_groups: [],
    all_tags: [],
    review: null,
  };
  const input: ReviewInput = {
    base_revision: 1,
    width: study.width,
    height: study.height,
    midline_px: study.midline_px,
    status: 'draft',
    reviewer: '',
    note: '',
    findings: [],
    ai: null,
  };
  const { base_revision: _, ...rest } = input;
  const review = { ...rest, study_id: study.study_id, revision: 2, saved_at: '2026-12-27T08:00:00Z' };
  const file = new File(['x'], 'Nama Pasien.dcm');

  it('sends token, image and question, but never the file name', async () => {
    const seen: { method?: string; url?: string; token: unknown; body: string }[] = [];
    const client = await serve(async (req, res) => {
      seen.push({ method: req.method, url: req.url, token: req.headers['x-cxr-token'], body: await bodyOf(req) });
      const bodies: Record<string, unknown> = { '/study': study, '/detect': detector, '/analyze': python.analyses.found };
      if (req.url === '/render') res.writeHead(200, { 'content-type': 'image/png' }).end('png');
      else json(200, bodies[req.url!] ?? review)(req, res);
    });
    await client.study(file);
    await client.render(file);
    await client.detect(file, study);
    await client.analyze(file, 'Apakah ada efusi?', [], study);
    const box = { number: 2, label: 'ILD' as const, box_xyxy_px: [1, 2, 30, 40] as [number, number, number, number] };
    await client.analyze(file, 'Apa ini?', [box], study);
    expect(await client.saveReview(study, input)).toEqual(review);
    expect(seen.map((r) => `${r.method} ${r.url}`)).toEqual([
      'POST /study',
      'POST /render',
      'POST /detect',
      'POST /analyze',
      'POST /analyze',
      `PUT /reviews/${study.study_id}`,
    ]);
    expect(seen.every((r) => r.token === 'secret')).toBe(true);
    expect(seen.slice(0, 5).every((r) => r.body.includes('name="image"; filename="image"'))).toBe(true);
    expect(seen.some((r) => r.body.includes('Nama Pasien'))).toBe(false);
    expect(seen[3]!.body).toContain('Apakah ada efusi?');
    expect(seen[3]!.body).not.toContain('name="about"');
    expect(seen[4]!.body).toContain(JSON.stringify([box]));
    expect(JSON.parse(seen[5]!.body)).toEqual(input);
  });

  it.each([
    [401, 'forbidden'],
    [413, 'too_large'],
    [415, 'not_an_image'],
    [422, 'unsupported_image'],
    [422, 'invalid'],
    [503, 'no_model'],
    [503, 'no_room'],
    [503, 'interrupted'],
  ])('%i %s shows the message of the service', async (status, code) => {
    const client = await serve(json(status, { code, message: 'Pesan layanan.' }));
    await expect(client.study(file)).rejects.toMatchObject({ kind: code, message: 'Pesan layanan.' });
  });

  describe('priorities', () => {
    const none = { revision: 0, saved_at: null, set_by: '', levels: {} };
    const stored = { revision: 3, saved_at: '2026-12-29T08:00:00Z', set_by: 'dr. A', levels: { Pneumothorax: 'high' } };

    it.each([none, stored])('reads %j', async (value) => {
      const client = await serve(json(200, value));
      await expect(client.priorities()).resolves.toEqual(value);
    });

    it.each([
      { ...stored, levels: { Pneumothorax: 'urgent' } },
      { ...stored, levels: { Pneumonia: 'high' } },
      { ...stored, set_by: '' },
      { ...stored, saved_at: null },
    ])('refuses %j', async (value) => {
      const client = await serve(json(200, value));
      await expect(client.priorities()).rejects.toMatchObject({ kind: 'bad_response' });
    });

    it('sends what the doctor chose, with the token', async () => {
      let seen: unknown;
      const client = await serve(async (req, res) => {
        seen = [req.method, req.url, req.headers['x-cxr-token'] ?? req.headers.authorization, JSON.parse(await bodyOf(req))];
        json(200, stored)(req, res);
      });
      const input = { base_revision: 2, set_by: 'dr. A', levels: { Pneumothorax: 'high' } } as const;
      await expect(client.savePriorities(input)).resolves.toEqual(stored);
      expect(seen).toEqual(['PUT', '/priorities', expect.stringContaining('secret'), input]);
    });

    it('409 brings the stored ones, checked', async () => {
      const input = { base_revision: 1, set_by: 'dr. B', levels: {} };
      const conflict = { code: 'conflict', message: 'Ada versi yang lebih baru.', current: stored };
      let client = await serve(json(409, conflict));
      await expect(client.savePriorities(input)).rejects.toMatchObject({ kind: 'conflict', current: stored });
      server!.close();
      client = await serve(json(409, { ...conflict, current: { revision: 3 } }));
      await expect(client.savePriorities(input)).rejects.toMatchObject({ kind: 'bad_response' });
    });
  });

  it('409 brings the stored review, checked', async () => {
    const conflict = { code: 'conflict', message: 'Ada revisi baru.', current: { ...review, revision: 5 } };
    let client = await serve(json(409, conflict));
    await expect(client.saveReview(study, input)).rejects.toMatchObject({ kind: 'conflict', current: { revision: 5 } });
    server!.close();
    client = await serve(json(409, { ...conflict, current: { revision: 5 } }));
    await expect(client.saveReview(study, input)).rejects.toMatchObject({ kind: 'bad_response' });
  });

  it.each([
    ['server', json(500, { detail: 'x' })],
    ['invalid', json(404, 'x')],
    ['bad_response', json(200, { study_id: 'x' })],
    ['bad_response', ((_, res) => res.end('<html>')) as RequestListener],
    ['unreachable', ((_, res) => res.writeHead(302, { location: 'http://127.0.0.1:1/' }).end()) as RequestListener],
    ['unreachable', ((req) => req.socket.destroy()) as RequestListener],
  ])('reports %s', async (kind, listener) => {
    const client = await serve(listener);
    await expect(client.study(file)).rejects.toMatchObject({ kind });
  });

  it('refuses a picture that is not PNG, and a review that is not newer', async () => {
    const client = await serve((req, res) =>
      req.url === '/render' ? res.writeHead(200, { 'content-type': 'text/html' }).end('x') : json(200, { ...review, revision: 1 })(req, res),
    );
    await expect(client.render(file)).rejects.toMatchObject({ kind: 'bad_response' });
    await expect(client.saveReview(study, input)).rejects.toMatchObject({ kind: 'bad_response' });
  });

  it('does not send a file over 200 MB', async () => {
    const client = await serve(json(200, study));
    const huge = { size: 201 * 1024 * 1024 } as Blob;
    await expect(client.study(huge)).rejects.toMatchObject({ kind: 'too_large' });
  });

  it('passes a cancel on', async () => {
    const stop = new AbortController();
    const client = await serve(() => stop.abort());
    await expect(client.study(file, stop.signal)).rejects.toMatchObject({ name: 'AbortError' });
  });
});
