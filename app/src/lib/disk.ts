/** The commands of src-tauri/src/shelf.rs. The page gets files only through them, never a path of its own choice. */
import { invoke } from '@tauri-apps/api/core';
import * as v from 'valibot';
import { ReadError, sorted, type Found, type Source } from './files';

const time = v.pipe(v.number(), v.integer(), v.minValue(0));
const entry = { path: v.string(), name: v.string(), place: v.string(), modified: v.nullable(time) };
const count = v.pipe(v.number(), v.integer(), v.minValue(0));
const ListingSchema = v.strictObject({ files: v.array(v.strictObject(entry)), skipped: count, unreadable: count, truncated: v.boolean() });
const ContentsSchema = v.strictObject({
  folder: v.nullable(v.string()),
  recent: v.array(v.strictObject({ ...entry, opened: time, missing: v.boolean() })),
});

export interface Recent {
  source: Source;
  /** The folder it is in. '' for a file that came without a path. */
  place: string;
  opened: number;
  /** It is no longer there. */
  missing: boolean;
}

export interface Listing extends Found {
  /** Folders that could not be read. */
  unreadable: number;
  /** The folder holds more than the window goes through. */
  truncated: boolean;
}

export interface Disk {
  load(): Promise<{ folder: string | null; recent: Recent[] }>;
  /** null: nothing was chosen. */
  chooseFiles(): Promise<Listing | null>;
  chooseFolder(): Promise<string | null>;
  /** What is in the chosen folder now. */
  listFolder(): Promise<Listing>;
  closeFolder(): Promise<void>;
  remember(path: string): Promise<void>;
  /** null: all of them. */
  forget(path: string | null): Promise<void>;
}

const PROBLEM: Record<string, string> = {
  not_found: 'Berkas tidak dapat dibaca. Mungkin sudah dipindahkan, diubah namanya, atau dihapus.',
  too_large: 'Berkas lebih besar dari 200 MB. Pilih berkas yang lebih kecil.',
  unknown: 'Berkas ini belum dipilih di aplikasi. Pilih lagi lewat "Pilih berkas".',
};

async function read(path: string, name: string): Promise<Blob> {
  try {
    return new File([await invoke<ArrayBuffer>('read_file', { path })], name);
  } catch (error) {
    throw new ReadError(PROBLEM[String(error)] ?? PROBLEM.not_found, { cause: error });
  }
}

const sourceOf = ({ path, name, place, modified }: v.InferOutput<typeof ListingSchema>['files'][number]): Source => ({
  path: place ? `${place}\\${name}` : name,
  name,
  modified,
  disk: path,
  read: () => read(path, name),
});

function listingOf(answer: unknown): Listing {
  const { files, ...rest } = v.parse(ListingSchema, answer);
  return { kept: sorted(files.map(sourceOf)), ...rest };
}

export const disk: Disk = {
  async load() {
    const { folder, recent } = v.parse(ContentsSchema, await invoke('load_shelf'));
    return {
      folder,
      // The folder is shown next to the name here, so the name stands alone.
      recent: recent.map(({ opened, missing, ...file }) => ({ source: sourceOf({ ...file, place: '' }), place: file.place, opened, missing })),
    };
  },
  async chooseFiles() {
    const answer = await invoke('choose_files');
    return answer === null ? null : listingOf(answer);
  },
  chooseFolder: async () => v.parse(v.nullable(v.string()), await invoke('choose_folder')),
  listFolder: async () => listingOf(await invoke('list_folder')),
  closeFolder: () => invoke('close_folder'),
  remember: (path) => invoke('remember_file', { path }),
  forget: (path) => invoke('forget_files', { path }),
};
