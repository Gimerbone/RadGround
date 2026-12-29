/** Files from a dialog, a folder or a drop, and which of them can be an X-ray. */

/** One file that can be opened. It is read only when it is needed. */
export interface Source {
  /** The file name, below its folder if it came with one. May hold a patient's name: see README, "Privacy". */
  path: string;
  name: string;
  /** Last changed, in milliseconds since 1970. null: not known. */
  modified: number | null;
  /** The whole path, if the window knows it. Only these can be opened again after the next start. */
  disk: string | null;
  read(): Promise<Blob>;
}

export interface Found {
  kept: Source[];
  /** Other files, which cannot be X-rays. */
  skipped: number;
}

export type Loose = Pick<Source, 'path'> & { file: File };

/** A file that was there a moment ago cannot be read. The message can be shown. */
export class ReadError extends Error {}

const PICTURE_NAME = /\.(dcm|dicom|png|jpe?g)$/i;
// The index of a DICOM CD, and the side files that a Mac writes.
const NOT_A_PICTURE = /^(DICOMDIR|\._.*)$/i;

const SIGNATURES: [number, number[]][] = [
  [128, [0x44, 0x49, 0x43, 0x4d]], // DICM
  [0, [0x89, 0x50, 0x4e, 0x47]],
  [0, [0xff, 0xd8, 0xff]],
];

/**
 * A file that calls itself a picture always counts, so that a broken one is seen. Any other
 * file counts if its content is one: DICOM files often have no extension.
 * `may_be_xray` in src-tauri/src/shelf.rs is the same rule.
 */
export async function mayBeXray(file: File): Promise<boolean> {
  if (NOT_A_PICTURE.test(file.name)) return false;
  if (PICTURE_NAME.test(file.name)) return true;
  try {
    const head = new Uint8Array(await file.slice(0, 132).arrayBuffer());
    return SIGNATURES.some(([at, bytes]) => bytes.every((byte, i) => head[at + i] === byte));
  } catch {
    return true; // cannot be read, so nobody knows. It must not disappear.
  }
}

const inFileOrder = new Intl.Collator('id', { numeric: true }).compare;

export const sorted = (sources: Source[]): Source[] => sources.sort((a, b) => inFileOrder(a.path, b.path));

export const sourceOf = ({ file, path }: Loose): Source => ({ path, name: file.name, modified: file.lastModified, disk: null, read: async () => file });

export async function sift(files: Loose[]): Promise<Found> {
  const wanted = await Promise.all(files.map(({ file }) => mayBeXray(file)));
  const kept = files.filter((_, i) => wanted[i]).map(sourceOf);
  return { kept: sorted(kept), skipped: files.length - kept.length };
}

/** To open right away. A single file is always tried, so that it gets an explanation. */
export const siftToOpen = async (files: Loose[]): Promise<Found> => (files.length === 1 ? { kept: files.map(sourceOf), skipped: 0 } : sift(files));

export const fromPicker = (files: Iterable<File>): Loose[] => [...files].map((file) => ({ file, path: file.webkitRelativePath || file.name }));

/** The search box: every word has to be somewhere in the text. */
export function matcher(query: string): (text: string) => boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return (text) => {
    const lower = text.toLowerCase();
    return words.every((word) => lower.includes(word));
  };
}

/** Call it during the drop event: the browser empties `data` right after. */
export async function fromDrop(data: DataTransfer): Promise<Loose[]> {
  const dropped = [...data.items]
    .filter((item) => item.kind === 'file')
    .map((item) => ({ entry: item.webkitGetAsEntry(), file: item.getAsFile() }));
  const lists = await Promise.all(
    dropped.map(({ entry, file }) => (entry?.isDirectory ? readFolder(entry as FileSystemDirectoryEntry) : file ? [{ file, path: file.name }] : [])),
  );
  return lists.flat();
}

async function readFolder(folder: FileSystemDirectoryEntry): Promise<Loose[]> {
  const reader = folder.createReader();
  const found: Loose[][] = [];
  for (;;) {
    // At most 100 entries per call, and an empty list at the end.
    const entries = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject));
    if (!entries.length) return found.flat();
    for (const entry of entries) {
      if (entry.isDirectory) found.push(await readFolder(entry as FileSystemDirectoryEntry));
      else {
        const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject));
        found.push([{ file, path: entry.fullPath }]);
      }
    }
  }
}
