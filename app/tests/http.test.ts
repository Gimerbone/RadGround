import { createServer, type RequestListener, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { afterEach, describe, expect, it } from 'vitest';
import { createHttpClient, parseBaseUrl } from '../src/lib/http';
import { imageKind } from '../src/lib/imageFile';
import python from './fixtures/contracts.json';

describe('base URL', () => {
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
    expect(() => createHttpClient(text)).toThrow();
  });
});

describe('HTTP client', () => {
  let server: Server | undefined;
  afterEach(() => new Promise<void>((done) => (server ? (server.closeAllConnections(), server.close(() => done())) : done())));

  async function serve(listener: RequestListener) {
    server = createServer(listener);
    await new Promise<void>((ready) => server!.listen(0, '127.0.0.1', ready));
    return createHttpClient(`http://127.0.0.1:${(server.address() as AddressInfo).port}`);
  }
  const json = (status: number, body: unknown): RequestListener => (_, res) =>
    res.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(body));
  const request = {
    image: new File(['x'], 'Nama Pasien.png', { type: 'image/png' }),
    question: 'Apakah ada efusi pleura?',
    width: 2336,
    height: 2836,
  };
  const signal = () => new AbortController().signal;

  it('sends the image and question without the file name', async () => {
    let seen = '';
    const client = await serve((req, res) => {
      req.on('data', (part) => (seen += part)).on('end', () => {
        seen = `${req.method} ${req.url}\n${seen}`;
        json(200, python.analyses.agree)(req, res);
      });
    });
    expect(await client.analyze(request, signal())).toEqual(python.analyses.agree);
    expect(seen).toContain('POST /analyze');
    expect(seen).toContain('name="image"');
    expect(seen).toContain('name="question"');
    expect(seen).toContain('Apakah ada efusi pleura?');
    expect(seen).not.toContain('Nama Pasien');
  });

  it.each([
    ['rejected', json(422, { detail: 'x' })],
    ['server', json(500, { detail: 'x' })],
    ['bad_response', json(200, { jawaban: 'x' })],
    ['bad_response', ((_, res) => res.end('<html>')) as RequestListener],
    ['unreachable', ((_, res) => res.writeHead(302, { location: 'http://127.0.0.1:1/' }).end()) as RequestListener],
  ])('reports %s', async (kind, listener) => {
    const client = await serve(listener);
    await expect(client.analyze(request, signal())).rejects.toMatchObject({ kind });
  });

  it('reports a service that is not running', async () => {
    const client = await serve(json(200, {}));
    await new Promise((done) => server!.close(done));
    server = undefined;
    await expect(client.health(signal())).rejects.toMatchObject({ kind: 'unreachable' });
  });

  it('passes a cancel on', async () => {
    const stop = new AbortController();
    const client = await serve(() => stop.abort());
    await expect(client.analyze(request, stop.signal)).rejects.toMatchObject({ name: 'AbortError' });
  });

  it('reads /health and /render', async () => {
    const client = await serve((req, res) =>
      req.url === '/health'
        ? json(200, { status: 'ok', models: { detector: 'd1', vlm: 'm1' } })(req, res)
        : res.writeHead(200, { 'content-type': 'image/png' }).end('png'),
    );
    expect((await client.health(signal())).models.vlm).toBe('m1');
    expect((await client.render(new Blob(), signal())).type).toBe('image/png');
  });
});

describe('file kind', () => {
  const file = (bytes: number[], name = 'x') => new File([new Uint8Array(bytes)], name);
  it('goes by content', async () => {
    expect(await imageKind(file([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10], 'x.jpg'))).toBe('png');
    expect(await imageKind(file([0xff, 0xd8, 0xff, 0xe0]))).toBe('jpeg');
    expect(await imageKind(file([...Array(128).fill(0), 0x44, 0x49, 0x43, 0x4d]))).toBe('dicom');
    expect(await imageKind(file([1, 2], 'a.DICOM'))).toBe('dicom');
    expect(await imageKind(file([1, 2], 'a.png'))).toBeNull();
    expect(await imageKind(file([]))).toBeNull();
  });
});
