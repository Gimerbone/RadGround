/** The home screen: what was opened lately, and what is in the chosen folder. */
import type { Disk, Listing, Recent } from './disk';
import { sift, type Found, type Loose, type Source } from './files';

const MAX_RECENT = 20;

export interface Folder {
  name: string;
  /** null: it is being read, or could not be. */
  listing: Listing | null;
}

/** The same file again. Without a path, name and time have to do. */
const sameFile = (a: Source, b: Source) => (a.disk || b.disk ? a.disk === b.disk : a.path === b.path && a.modified === b.modified);

/** The folder of a file, with either kind of slash. */
const placeOf = (path: string) => path.replace(/[\\/][^\\/]*$/, '');

export class Shelf {
  /** The latest first. */
  recent = $state.raw<readonly Recent[]>([]);
  folder = $state.raw<Folder | null>(null);
  reading = $state(false);
  /** Why the folder is not shown. */
  problem = $state('');

  #disk: Disk | null;
  /** Only the latest look into a folder counts. */
  #turn = 0;

  /** Without a disk (in a browser, or the tests) it lasts until the page closes. */
  constructor(disk: Disk | null) {
    this.#disk = disk;
  }

  /** The window has its own dialogs. Otherwise the page has to use those of the browser. */
  get hasDialogs(): boolean {
    return this.#disk !== null;
  }

  load = async (): Promise<void> => {
    if (!this.#disk) return;
    const { recent, folder } = await this.#disk.load().catch(() => ({ recent: [], folder: null }));
    // Something may have been opened meanwhile.
    this.recent = [...this.recent, ...recent.filter((old) => !this.recent.some((r) => sameFile(r.source, old.source)))].slice(0, MAX_RECENT);
    if (folder && !this.folder) await this.#look(folder);
  };

  chooseFiles = async (): Promise<Found | null> => (await this.#disk?.chooseFiles()) ?? null;

  /** false: nothing was chosen. */
  chooseFolder = async (): Promise<boolean> => {
    const name = (await this.#disk?.chooseFolder()) ?? null;
    if (name) void this.#look(name);
    return name !== null;
  };

  reload = async (): Promise<void> => {
    if (this.folder && this.#disk) await this.#look(this.folder.name);
  };

  async #look(name: string): Promise<void> {
    await this.#fill(name, () => this.#disk!.listFolder());
  }

  /** From the browser's own folder dialog. */
  showFolder = (files: Loose[]): Promise<void> =>
    this.#fill(files[0]?.path.split('/')[0] ?? '', async () => {
      const below = files.map(({ file, path }) => ({ file, path: path.slice(path.indexOf('/') + 1) }));
      return { ...(await sift(below)), unreadable: 0, truncated: false };
    });

  async #fill(name: string, look: () => Promise<Listing>): Promise<void> {
    const turn = ++this.#turn;
    // The old rows stay while the same folder is read again.
    if (this.folder?.name !== name) this.folder = { name, listing: null };
    this.reading = true;
    this.problem = '';
    try {
      const listing = await look();
      if (turn === this.#turn) this.folder = { name, listing };
    } catch {
      if (turn !== this.#turn) return;
      this.folder = { name, listing: null };
      this.problem = 'Folder ini tidak dapat dibaca. Mungkin sudah dipindahkan, atau drive-nya tidak tersambung.';
    } finally {
      if (turn === this.#turn) this.reading = false;
    }
  }

  closeFolder = (): void => {
    this.#turn++;
    this.folder = null;
    this.reading = false;
    this.problem = '';
    void this.#disk?.closeFolder().catch(() => {});
  };

  /** This picture is on screen now. */
  remember(source: Source, opened = Date.now()): void {
    const place = placeOf(source.disk ?? '');
    const others = this.recent.filter((r) => !sameFile(r.source, source));
    this.recent = [{ source, place, opened, missing: false }, ...others].slice(0, MAX_RECENT);
    // Not being able to store it must not get in the doctor's way.
    if (source.disk) void this.#disk?.remember(source.disk).catch(() => {});
  }

  /** Only from this list. The files stay where they are. null: all of them. */
  forget = (gone: Recent | null): void => {
    this.recent = gone ? this.recent.filter((r) => r !== gone) : [];
    if (!gone || gone.source.disk) void this.#disk?.forget(gone && gone.source.disk).catch(() => {});
  };
}
