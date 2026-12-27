/** The levels a doctor gave to findings. Nothing is filled in by the app. */
import { ServiceError, type ServiceClient } from './client';
import type { Levels, Priorities } from './contracts';

const NONE: Priorities = { revision: 0, saved_at: null, set_by: '', levels: {} };

export class PriorityBook {
  stored = $state.raw<Priorities>(NONE);
  state = $state<'unknown' | 'ready' | 'failed'>('unknown');
  /** Why loading or saving did not work. */
  problem = $state('');
  saving = $state(false);
  /** Someone saved a newer version in the meantime. */
  conflict = $state.raw<Priorities | null>(null);
  #client: () => ServiceClient | null;

  constructor(client: () => ServiceClient | null) {
    this.#client = client;
  }

  get levels(): Levels {
    return this.stored.levels;
  }

  get isSet(): boolean {
    return Object.keys(this.levels).length > 0;
  }

  load = async (): Promise<void> => {
    try {
      const client = this.#client();
      if (!client) throw new ServiceError('unreachable');
      this.stored = await client.priorities();
      this.state = 'ready';
      this.problem = '';
    } catch (error) {
      this.state = 'failed';
      this.problem = messageOf(error);
    }
  };

  /** Returns true when stored. `base` is given when the doctor decided about a conflict. */
  async save(levels: Levels, setBy: string, base = this.stored.revision): Promise<boolean> {
    const client = this.#client();
    if (this.saving) return false;
    this.saving = true;
    this.problem = '';
    this.conflict = null;
    try {
      if (!client) throw new ServiceError('unreachable');
      this.stored = await client.savePriorities({ base_revision: base, set_by: setBy.trim(), levels });
      this.state = 'ready';
      return true;
    } catch (error) {
      if (error instanceof ServiceError && error.current && 'levels' in error.current) this.conflict = error.current;
      else this.problem = messageOf(error);
      return false;
    } finally {
      this.saving = false;
    }
  }

  /** The doctor prefers the newer version. */
  accept(newer: Priorities): void {
    this.stored = newer;
    this.conflict = null;
  }
}

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
