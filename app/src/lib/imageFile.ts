export type ImageKind = 'png' | 'jpeg' | 'dicom';

/** Decided by content. The name only helps for DICOM files without the usual preamble. */
export async function imageKind(file: Blob & { name?: string }): Promise<ImageKind | null> {
  const head = new Uint8Array(await file.slice(0, 132).arrayBuffer());
  const starts = (bytes: number[], at = 0) => bytes.every((byte, i) => head[at + i] === byte);
  if (starts([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) return 'png';
  if (starts([0xff, 0xd8, 0xff])) return 'jpeg';
  if (starts([0x44, 0x49, 0x43, 0x4d], 128)) return 'dicom';
  return /\.(dcm|dicom)$/i.test(file.name ?? '') ? 'dicom' : null;
}
