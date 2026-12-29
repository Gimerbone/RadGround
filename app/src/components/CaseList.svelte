<script lang="ts">
  import { tick } from 'svelte';
  import { needsCheck, type Case, type Filter } from '../lib/cases';
  import { caseText, FILTER_TEXT, isUntrained } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Icon, { type IconName } from './Icon.svelte';
  import TrialNote from './TrialNote.svelte';

  interface Props {
    ws: Workspace;
    onpriorities: () => void;
    onrestart: () => void;
  }
  let { ws, onpriorities, onrestart }: Props = $props();

  const batch = $derived(ws.batch);
  const total = $derived(batch.cases.length);
  const finished = $derived(batch.finished);
  const rows = $derived(batch.visible);
  const checks = $derived(new Set(batch.layout.order.slice(0, batch.layout.checks)));
  const lastCheck = $derived(rows.findLastIndex((c) => checks.has(c.number)));

  /** File names can hold a patient's name. Off for every start of the app. */
  let names = $state(false);
  let list: HTMLElement;

  const orderText = $derived.by(() => {
    if (batch.hasDetector === false) return 'Urutan berkas. Deteksi otomatis belum tersedia, jadi foto belum bisa diurutkan.';
    if (!batch.sorted) return batch.stale ? 'Masih urutan berkas. Hasil AI sudah ada untuk mengurutkannya.' : 'Urutan berkas, sampai ada hasil AI.';
    if (ws.priorities.isSet) return `Urut prioritas dari ${ws.priorities.stored.set_by}, lalu skor AI.`;
    const why = ws.priorities.state === 'failed' ? 'Prioritas tidak dapat dibaca.' : 'Prioritas belum diatur dokter.';
    return `Urut skor AI saja. ${why}`;
  });

  const ICON: Record<Case['state'], IconName> = { waiting: 'waiting', checking: 'ai', done: 'ai', failed: 'warn' };
  const iconOf = (c: Case, by: string | null): IconName =>
    by === 'doctor' ? (c.review!.status === 'final' ? 'check' : 'pencil') : c.state === 'done' && !c.ai ? 'waiting' : ICON[c.state];

  // The open case stays in sight, also when it was opened with the keyboard.
  $effect(() => {
    const number = batch.open;
    if (number !== null) void tick().then(() => rowOf(number)?.scrollIntoView({ block: 'nearest' }));
  });

  const rowOf = (number: number) => list?.querySelector<HTMLElement>(`[data-case="${number}"]`);

  /** One tab stop for the whole list. The arrow keys move inside it, Enter opens. */
  const entry = $derived(rows.some((c) => c.number === batch.open) ? batch.open : rows[0]?.number);
  function onkeydown(event: KeyboardEvent) {
    const all = [...list.querySelectorAll<HTMLElement>('[data-case]')];
    const at = all.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[event.key];
    if (to === undefined || at < 0) return;
    event.preventDefault();
    all[Math.min(Math.max(to, 0), all.length - 1)]!.focus();
  }

  const FILTERS: Filter[] = ['all', 'open', 'final', 'check'];
</script>

<aside class="cases" aria-label="Daftar foto">
  <header>
    <h2>{total} foto</h2>
    {#if batch.skipped}<p title="Bukan foto DICOM, PNG, atau JPEG">{batch.skipped} berkas lain dilewati</p>{/if}
    <button
      type="button"
      class="icon plain"
      aria-label="Tampilkan nama berkas"
      aria-pressed={names}
      data-tip={names ? 'Sembunyikan nama berkas' : 'Tampilkan nama berkas'}
      data-key=""
      data-side="below"
      onclick={() => (names = !names)}
    >
      <Icon name="names" />
    </button>
  </header>

  {#if isUntrained(ws.models.detector)}<TrialNote about="list" />{/if}

  <!-- Empty, and then without height, when all is done. -->
  <div class="screening">
    {#if batch.run !== 'done'}
      <div class="line">
        <p role="status">
          {#if batch.run === 'paused'}
            Dijeda, {finished} dari {total} diperiksa
          {:else if batch.run === 'stopped'}
            Dihentikan, {finished} dari {total} diperiksa
          {:else if batch.blocked}
            Menunggu layanan, {finished} dari {total}
          {:else}
            {batch.hasDetector === false ? 'Dibaca' : 'Diperiksa AI'}, {finished} dari {total}
          {/if}
        </p>
        {#if batch.run === 'running'}
          <button type="button" class="icon plain" aria-label="Jeda pemeriksaan" data-tip="Jeda" data-key="" data-side="below" onclick={batch.pause}>
            <Icon name="pause" />
          </button>
        {:else}
          <button
            type="button"
            class="icon plain"
            aria-label="Lanjutkan pemeriksaan"
            data-tip="Lanjutkan"
            data-key=""
            data-side="below"
            onclick={batch.resume}
          >
            <Icon name="play" />
          </button>
        {/if}
        {#if batch.run !== 'stopped'}
          <button type="button" class="icon plain" aria-label="Hentikan pemeriksaan" data-tip="Hentikan" data-key="" data-side="below" onclick={batch.stop}>
            <Icon name="stop" />
          </button>
        {/if}
      </div>
      <progress max={total} value={finished} aria-label="Kemajuan pemeriksaan"></progress>
    {/if}
    {#if batch.trouble}<p class="trouble" role="alert"><Icon name="warn" size={15} /> {batch.trouble}</p>{/if}
    {#if batch.blocked && ws.service.kind === 'failed'}<button type="button" onclick={onrestart}>Jalankan layanan lagi</button>{/if}
    {#if batch.retryable && batch.run !== 'running'}
      <button type="button" onclick={batch.retryFailed}>Coba lagi {batch.retryable} yang gagal</button>
    {/if}
  </div>

  <div class="filters" role="group" aria-label="Tampilkan">
    {#each FILTERS as filter (filter)}
      {const count = $derived(batch.count(filter))}
      <button type="button" aria-pressed={batch.filter === filter} class={{ check: filter === 'check' && count > 0 }} onclick={() => (batch.filter = filter)}>
        <span>{FILTER_TEXT[filter]}</span> <span class="count">{count}</span>
      </button>
    {/each}
  </div>

  <div class="order">
    <p>{orderText} <span class="soft">Ini alat bantu urutan baca, bukan ukuran berat penyakit.</span></p>
    <div class="line">
      {#if batch.hasDetector !== false}<button type="button" class="link" onclick={onpriorities}>Atur prioritas</button>{/if}
      <!-- Always there, so that nothing moves when it becomes useful. -->
      <button type="button" class={['update', { ready: batch.stale }]} disabled={!batch.stale} onclick={batch.updateOrder}>Perbarui urutan</button>
    </div>
  </div>

  <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
  <ul bind:this={list} {onkeydown}>
    {#each rows as c, i (c.number)}
      {const { summary, by, state, place, check } = $derived(caseText(c, ws.priorities.levels))}
      <li>
        {#if i === 0 && lastCheck >= 0}<h3 class="check"><Icon name="warn" size={14} /> Perlu dicek manual</h3>{/if}
        {#if i === lastCheck + 1 && lastCheck >= 0}<h3>Foto lain</h3>{/if}
        <button
          type="button"
          class={{ opening: ws.openingCase === c.number }}
          data-case={c.number}
          tabindex={c.number === entry ? 0 : -1}
          aria-current={c.number === batch.open}
          onclick={() => ws.openCase(c.number)}
        >
          <span class="number"><span class="sr">Foto </span>{c.number}</span>
          <!-- The title holds what may be cut off. -->
          <span class={['summary', { soft: !by }]} title={summary || check}>{summary || check || (c.state === 'done' ? 'Tanpa hasil AI' : 'Belum diperiksa')}</span>
          <span class={['state', { failed: c.state === 'failed' }]}>
            <Icon name={ws.openingCase === c.number ? 'waiting' : iconOf(c, by)} size={14} />
            {ws.openingCase === c.number ? 'Membuka' : state}
            <span class="place">{place}</span>
          </span>
          {#if needsCheck(c) && summary}<span class="why" title={check}><Icon name="warn" size={14} /> <span>{check}</span></span>{/if}
          {#if names}<span class="path">{c.source.path}</span>{/if}
        </button>
      </li>
    {:else}
      <li class="none">Tidak ada foto dalam pilihan ini.</li>
    {/each}
  </ul>
</aside>

<style>
  .cases {
    grid-column: cases;
    display: flex;
    flex-direction: column;
    width: var(--cases);
    min-height: 0;
    border-right: 1px solid var(--line);
  }
  header,
  .line {
    display: flex;
    align-items: center;
    gap: 2px;
  }
  header {
    gap: 8px;
    height: 38px;
    padding: 0 6px 0 12px;
  }
  header p {
    overflow: hidden;
    color: var(--soft);
    font-size: 12.5px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  header button {
    margin-left: auto;
  }
  header [aria-pressed='true'],
  header [aria-pressed='true']:hover:not(:disabled) {
    background: var(--accent);
    color: var(--on-accent);
  }
  .screening {
    display: grid;
    gap: 6px;
    padding: 0 12px;
    font-size: 13px;
  }
  .screening:has(> *) {
    padding-bottom: 8px;
  }
  .screening .line {
    margin-right: -6px;
  }
  .screening .line p {
    flex: 1;
    font-variant-numeric: tabular-nums;
  }
  .soft {
    color: var(--soft);
  }
  .trouble {
    display: flex;
    gap: 6px;
    color: var(--warn);
  }
  .filters {
    display: grid;
    grid-template-columns: 4fr 5fr;
    border-top: 1px solid var(--line);
    border-bottom: 1px solid var(--line);
  }
  .filters button {
    justify-content: space-between;
    min-height: 28px;
    padding: 0 12px;
    white-space: nowrap;
    border: 0;
    border-radius: 0;
    color: var(--soft);
    font-size: 13px;
  }
  .filters button:nth-child(odd) {
    border-right: 1px solid var(--line);
  }
  .filters button:nth-child(-n + 2) {
    border-bottom: 1px solid var(--line);
  }
  .filters button.check {
    color: var(--warn);
  }
  .filters [aria-pressed='true'] {
    background: var(--raised);
    color: var(--text);
    font-weight: 600;
    box-shadow: inset 0 -2px 0 var(--accent);
  }
  .filters button:focus-visible {
    outline-offset: -2px;
  }
  .count {
    font-variant-numeric: tabular-nums;
  }
  .order {
    display: grid;
    gap: 4px;
    padding: 8px 12px;
    border-bottom: 1px solid var(--line);
    font-size: 12.5px;
  }
  .order .line {
    justify-content: space-between;
  }
  .order button {
    font-size: 13px;
  }
  .update.ready {
    border-color: var(--accent);
    color: var(--accent);
    font-weight: 600;
  }
  .update {
    min-height: 26px;
    margin-left: auto;
    padding: 0 9px;
  }

  ul {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
  }
  /* Rows far away are not laid out: 500 of them stay smooth. */
  li {
    content-visibility: auto;
    contain-intrinsic-size: auto 52px;
  }
  h3 {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 8px 12px 4px;
    color: var(--soft);
    font-size: 12.5px;
    font-weight: 600;
  }
  h3.check,
  .why {
    color: var(--warn);
  }
  li button {
    display: grid;
    grid-template-columns: 26px minmax(0, 1fr);
    justify-items: start;
    align-items: baseline;
    gap: 0 6px;
    width: 100%;
    padding: 6px 12px 7px 9px;
    border: 0;
    border-left: 3px solid transparent;
    border-radius: 0;
    text-align: left;
  }
  li button:focus-visible {
    outline-offset: -2px;
  }
  [aria-current='true'] {
    border-left-color: var(--accent);
    background: var(--raised);
  }
  .number {
    font: 600 14px/1.5 var(--mark);
    color: var(--accent);
  }
  .summary {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  [aria-current='true'] .summary {
    font-weight: 600;
  }
  .state,
  .why,
  .path {
    grid-column: 2;
    font-size: 12.5px;
  }
  .state {
    display: flex;
    align-items: center;
    gap: 5px;
    width: 100%;
    color: var(--soft);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .state.failed {
    color: var(--warn);
  }
  .place {
    margin-left: auto;
    color: var(--text);
  }
  .why {
    display: flex;
    align-items: center;
    gap: 5px;
    max-width: 100%;
  }
  .why span,
  .path {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .path {
    color: var(--soft);
  }
  .none {
    padding: 14px 12px;
    color: var(--soft);
  }
</style>
