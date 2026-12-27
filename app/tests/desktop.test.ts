import { afterEach, describe, expect, it, vi } from 'vitest';
import { desktop, StartError } from '../src/lib/desktop';

const tauri = vi.hoisted(() => ({ invoke: vi.fn(), isTauri: vi.fn(() => true) }));
vi.mock('@tauri-apps/api/core', () => tauri);
afterEach(() => vi.useRealTimers());

const token = 'f'.repeat(64);

describe('the handshake with the window', () => {
  it('passes port and token on', async () => {
    tauri.invoke.mockResolvedValueOnce({ port: 51234, token });
    expect(await desktop.connect(true)).toEqual({ port: 51234, token });
    expect(tauri.invoke).toHaveBeenLastCalledWith('connect_service', { restart: true });
  });

  it.each([
    [{ code: 'no_python', detail: 'C:/x' }, 'Python'],
    [{ code: 'exited', detail: 'log' }, 'berhenti'],
    [{ code: 'timeout', detail: '' }, 'satu menit'],
    [{ code: 'bad_line', detail: 'hello' }, 'tidak dikenal'],
    ['anything else', 'tidak dapat dijalankan'],
  ])('explains %j', async (failure, text) => {
    tauri.invoke.mockRejectedValueOnce(failure);
    const error = await desktop.connect(false).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(StartError);
    expect((error as StartError).message).toContain(text);
  });

  it.each([{ port: 0, token }, { port: 5000 }, null])('refuses %j', async (answer) => {
    tauri.invoke.mockResolvedValueOnce(answer);
    await expect(desktop.connect(false)).rejects.toThrow(StartError);
  });

  it('never waits forever', async () => {
    vi.useFakeTimers();
    tauri.invoke.mockReturnValueOnce(new Promise(() => {}));
    const failed = expect(desktop.connect(false)).rejects.toThrow(StartError);
    await vi.advanceTimersByTimeAsync(80_000);
    await failed;
  });

  it('says so when there is no window', async () => {
    tauri.isTauri.mockReturnValueOnce(false);
    await expect(desktop.connect(false)).rejects.toThrow('di luar aplikasi');
  });
});
