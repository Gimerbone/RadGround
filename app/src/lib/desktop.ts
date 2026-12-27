/** The three commands of src-tauri/src/main.rs, and what happens without the desktop window. */
import { invoke, isTauri } from '@tauri-apps/api/core';
import * as v from 'valibot';

const ServiceSchema = v.strictObject({
  port: v.pipe(v.number(), v.integer(), v.minValue(1), v.maxValue(65535)),
  token: v.pipe(v.string(), v.minLength(32)),
});
const FailureSchema = v.object({ code: v.picklist(['no_python', 'exited', 'timeout', 'bad_line']), detail: v.string() });

export type Service = v.InferOutput<typeof ServiceSchema>;

const FAILURE: Record<v.InferOutput<typeof FailureSchema>['code'], string> = {
  no_python: 'Python untuk layanan tidak ditemukan. Periksa folder proyek (variabel CXR_HOME) dan jalankan "uv sync" di sana.',
  exited: 'Layanan berhenti sebelum siap.',
  timeout: 'Layanan belum siap setelah satu menit.',
  bad_line: 'Layanan memberi tanda siap yang tidak dikenal. Versi aplikasi dan layanan mungkin berbeda.',
};

export class StartError extends Error {
  constructor(
    message: string,
    readonly detail = '',
  ) {
    super(message);
  }
}

// main.rs gives up after 60 seconds. This one is for the case that it never answers at all.
const LAST_RESORT_MS = 75_000;

export interface Desktop {
  /** Port and token of the running service. Starts it when needed. */
  connect(restart: boolean): Promise<Service>;
  /** The window asks before it closes while this is true. */
  setUnsaved(unsaved: boolean): Promise<void>;
  closeWindow(): Promise<void>;
}

export const desktop: Desktop = {
  async connect(restart) {
    if (!isTauri()) throw new StartError('Halaman ini dibuka di luar aplikasi, jadi layanan tidak bisa dijalankan dari sini.');
    let timer: ReturnType<typeof setTimeout> | undefined;
    const lastResort = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject({ code: 'timeout', detail: '' }), LAST_RESORT_MS);
    });
    try {
      return v.parse(ServiceSchema, await Promise.race([invoke('connect_service', { restart }), lastResort]));
    } catch (error) {
      const known = v.safeParse(FailureSchema, error);
      if (known.success) throw new StartError(FAILURE[known.output.code], known.output.detail);
      throw new StartError('Layanan tidak dapat dijalankan.', String(error));
    } finally {
      clearTimeout(timer);
    }
  },
  setUnsaved: async (unsaved) => {
    if (isTauri()) await invoke('set_unsaved', { unsaved });
  },
  closeWindow: async () => {
    if (isTauri()) await invoke('close_window');
  },
};

/** Sent by main.rs when the user closes the window with unsaved work. */
export const CLOSE_EVENT = 'cxr:close';
