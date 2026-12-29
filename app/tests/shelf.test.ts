import { beforeEach, describe, expect, it, vi } from 'vitest';
import { disk, type Disk, type Listing, type Recent } from '../src/lib/disk';
import { matcher, ReadError, sourceOf, type Source } from '../src/lib/files';
import { Shelf } from '../src/lib/shelf.svelte';
import { dateText } from '../src/lib/text';

const tauri = vi.hoisted(() => ({ invoke: vi.fn(), isTauri: vi.fn(() => true) }));
vi.mock('@tauri-apps/api/core', () => tauri);
beforeEach(() => tauri.invoke.mockReset());

const onDisk = (path: string): Source => ({ path, name: path.split('\\').at(-1)!, modified: 1, disk: `D:\\foto\\${path}`, read: async () => new Blob() });
const recent = (path: string, opened = 1): Recent => ({ source: onDisk(path), place: 'D:\\foto', opened, missing: false });
const listing = (...paths: string[]): Listing => ({ kept: paths.map(onDisk), skipped: 0, unreadable: 0, truncated: false });
const loose = (path: string) => ({ file: new File(['x'], path.split('/').at(-1)!, { lastModified: 5 }), path });

function fake(more: Partial<Disk> = {}) {
  return {
    load: vi.fn(async () => ({ folder: null as string | null, recent: [] as Recent[] })),
    chooseFiles: vi.fn(async () => null),
    chooseFolder: vi.fn(async (): Promise<string | null> => 'D:\\foto'),
    listFolder: vi.fn(async () => listing('a.png')),
    closeFolder: vi.fn(async () => {}),
    remember: vi.fn(async () => {}),
    forget: vi.fn(async () => {}),
    ...more,
  } satisfies Disk;
}
const names = (shelf: Shelf) => shelf.recent.map((r) => r.source.name);

describe('files opened lately', () => {
  it('come back at the next start, behind what was opened meanwhile', async () => {
    const shelf = new Shelf(fake({ load: async () => ({ folder: null, recent: [recent('a.png'), recent('b.png')] }) }));
    shelf.remember(onDisk('b.png'), 9);
    await shelf.load();
    expect(names(shelf)).toEqual(['b.png', 'a.png']);
    expect(shelf.recent[0]!.opened).toBe(9);
  });

  it('the latest is first, each once, and not more than 20', () => {
    const window = fake();
    const shelf = new Shelf(window);
    for (let i = 0; i < 25; i++) shelf.remember(onDisk(`${i}.png`));
    shelf.remember(onDisk('10.png'));
    expect(shelf.recent).toHaveLength(20);
    expect(names(shelf).slice(0, 3)).toEqual(['10.png', '24.png', '23.png']);
    expect(shelf.recent[0]!.place).toBe('D:\\foto');
    expect(window.remember).toHaveBeenLastCalledWith('D:\\foto\\10.png');
  });

  it('a dropped file has no path: it is listed, but never stored', () => {
    const window = fake();
    const shelf = new Shelf(window);
    shelf.remember(sourceOf(loose('jatuh.png')));
    shelf.remember(sourceOf(loose('jatuh.png')));
    expect(names(shelf)).toEqual(['jatuh.png']);
    expect(shelf.recent[0]!.place).toBe('');
    shelf.forget(shelf.recent[0]!);
    expect(shelf.recent).toEqual([]);
    expect(window.remember).not.toHaveBeenCalled();
    expect(window.forget).not.toHaveBeenCalled();
  });

  it('can be removed one by one, or all', () => {
    const window = fake();
    const shelf = new Shelf(window);
    for (const name of ['a.png', 'b.png', 'c.png']) shelf.remember(onDisk(name));
    shelf.forget(shelf.recent[1]!);
    expect(names(shelf)).toEqual(['c.png', 'a.png']);
    expect(window.forget).toHaveBeenLastCalledWith('D:\\foto\\b.png');
    shelf.forget(null);
    expect(shelf.recent).toEqual([]);
    expect(window.forget).toHaveBeenLastCalledWith(null);
  });

  it('a list that cannot be read or stored stops nothing', async () => {
    const fails = async () => Promise.reject(new Error('disk full'));
    const shelf = new Shelf(fake({ load: fails, remember: fails, forget: fails }));
    await shelf.load();
    shelf.remember(onDisk('a.png'));
    expect(names(shelf)).toEqual(['a.png']);
  });
});

describe('the chosen folder', () => {
  it('is read again at the next start', async () => {
    const shelf = new Shelf(fake({ load: async () => ({ folder: 'D:\\foto', recent: [] }) }));
    await shelf.load();
    expect(shelf.folder?.listing?.kept.map((s) => s.name)).toEqual(['a.png']);
    expect(shelf.reading).toBe(false);
  });

  it('says why nothing is shown, and works when tried again', async () => {
    const listFolder = vi.fn<Disk['listFolder']>().mockRejectedValueOnce('not_found').mockResolvedValue(listing('a.png'));
    const shelf = new Shelf(fake({ load: async () => ({ folder: 'E:\\usb', recent: [] }), listFolder }));
    await shelf.load();
    expect(shelf).toMatchObject({ folder: { name: 'E:\\usb', listing: null }, reading: false });
    expect(shelf.problem).toContain('tidak dapat dibaca');
    await shelf.reload();
    expect(shelf.problem).toBe('');
    expect(shelf.folder?.listing?.kept).toHaveLength(1);
  });

  it('only the latest choice counts, however long the first one takes', async () => {
    let slow!: (found: Listing) => void;
    const listFolder = vi.fn<Disk['listFolder']>().mockReturnValueOnce(new Promise((resolve) => (slow = resolve))).mockResolvedValue(listing('baru.png'));
    const chooseFolder = vi.fn<Disk['chooseFolder']>().mockResolvedValueOnce('D:\\lama').mockResolvedValueOnce('D:\\baru').mockResolvedValue(null);
    const shelf = new Shelf(fake({ listFolder, chooseFolder }));
    expect(await shelf.chooseFolder()).toBe(true);
    expect(await shelf.chooseFolder()).toBe(true);
    await vi.waitFor(() => expect(shelf.reading).toBe(false));
    slow(listing('lama.png'));
    await new Promise((done) => setTimeout(done));
    expect(shelf.folder).toMatchObject({ name: 'D:\\baru', listing: { kept: [{ name: 'baru.png' }] } });
    expect(await shelf.chooseFolder()).toBe(false); // cancelled
    expect(shelf.folder?.name).toBe('D:\\baru');
    shelf.closeFolder();
    expect(shelf.folder).toBeNull();
  });

  it("works with the browser's own dialog", async () => {
    const shelf = new Shelf(null);
    expect(shelf.hasDialogs).toBe(false);
    await shelf.showFolder(['pasien/b.png', 'pasien/sub/a.png', 'pasien/catatan.txt'].map(loose));
    expect(shelf.folder).toMatchObject({ name: 'pasien', listing: { skipped: 1 } });
    expect(shelf.folder!.listing!.kept.map((s) => s.path)).toEqual(['b.png', 'sub/a.png']);
  });
});

describe('the window', () => {
  const file = { path: 'D:\\foto\\sub\\b.dcm', name: 'b.dcm', place: 'sub', modified: 1_700_000_000_000 };

  it('lists a folder in reading order, with paths below it', async () => {
    const files = [file, { ...file, path: 'D:\\foto\\10.png', name: '10.png', place: '' }, { ...file, path: 'D:\\foto\\9.png', name: '9.png', place: '', modified: null }];
    tauri.invoke.mockResolvedValueOnce({ files, skipped: 2, unreadable: 0, truncated: false });
    const { kept, skipped } = await disk.listFolder();
    expect(kept.map((s) => s.path)).toEqual(['9.png', '10.png', 'sub\\b.dcm']);
    expect(skipped).toBe(2);
    expect(kept[2]).toMatchObject({ name: 'b.dcm', disk: file.path });
  });

  it('reads a file only when it is needed', async () => {
    tauri.invoke.mockResolvedValueOnce({ files: [file], skipped: 0, unreadable: 0, truncated: false });
    const [source] = (await disk.listFolder()).kept;
    expect(tauri.invoke).toHaveBeenCalledTimes(1);
    tauri.invoke.mockResolvedValueOnce(new Uint8Array([1, 2, 3]).buffer);
    expect((await source!.read()).size).toBe(3);
    expect(tauri.invoke).toHaveBeenLastCalledWith('read_file', { path: file.path });
  });

  it.each([
    ['not_found', 'dipindahkan'],
    ['too_large', '200 MB'],
    ['unknown', 'belum dipilih'],
    ['something new', 'tidak dapat dibaca'],
  ])('explains %s', async (code, text) => {
    tauri.invoke.mockResolvedValueOnce({ files: [file], skipped: 0, unreadable: 0, truncated: false });
    const [source] = (await disk.listFolder()).kept;
    tauri.invoke.mockRejectedValueOnce(code);
    const error = await source!.read().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ReadError);
    expect((error as Error).message).toContain(text);
  });

  it('knows the difference between nothing chosen and nothing found', async () => {
    tauri.invoke.mockResolvedValueOnce(null);
    expect(await disk.chooseFiles()).toBeNull();
    tauri.invoke.mockResolvedValueOnce({ files: [], skipped: 1, unreadable: 0, truncated: false });
    expect(await disk.chooseFiles()).toMatchObject({ kept: [], skipped: 1 });
  });

  it('tells which recent files are gone', async () => {
    tauri.invoke.mockResolvedValueOnce({ folder: 'D:\\foto', recent: [{ ...file, place: 'D:\\foto\\sub', opened: 7, missing: true }] });
    expect(await disk.load()).toMatchObject({ folder: 'D:\\foto', recent: [{ place: 'D:\\foto\\sub', opened: 7, missing: true, source: { path: 'b.dcm' } }] });
  });
});

describe('search and dates', () => {
  it.each([
    ['', 'apa saja', true],
    ['  sub 34 ', 'sub\\rahasia_34.png', true],
    ['RAHASIA', 'rahasia_01.png', true],
    ['34 lain', 'sub\\rahasia_34.png', false],
  ])('"%s" in %s', (query, text, wanted) => expect(matcher(query)(text)).toBe(wanted));

  it('an old file shows its year', () => {
    const now = new Date(2026, 11, 29, 12, 0);
    expect(dateText(new Date(2026, 11, 29, 9, 5).getTime(), now)).toBe('Hari ini 09.05');
    expect(dateText(new Date(2026, 2, 3, 9, 5).getTime(), now)).toMatch(/^3 Mar.* 09\.05$/);
    expect(dateText(new Date(2019, 2, 3).getTime(), now)).toBe('3 Mar 2019');
  });
});
