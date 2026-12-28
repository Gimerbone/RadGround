<script lang="ts">
  import { whenText } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Icon from './Icon.svelte';
  import ProblemNote from './ProblemNote.svelte';

  interface Props {
    ws: Workspace;
    onfinish: () => void;
    onrestart: () => void;
  }
  let { ws, onfinish, onrestart }: Props = $props();

  const saved = $derived(ws.saved);
  /** After a finished review, the next step is the next picture. */
  const next = $derived(ws.batch.open === null ? null : ws.batch.nextUnreviewed);
  const done = $derived(saved?.status === 'final' && !ws.dirty);
</script>

{#if ws.saveProblem}
  <ProblemNote problem={ws.saveProblem} {onrestart} onclose={() => (ws.saveProblem = null)} />
{/if}
<div class="bar">
  <p role="status">
    {#if ws.saving}
      Menyimpan
    {:else if ws.dirty}
      <span class="dot"></span> Perubahan belum disimpan
    {:else if saved}
      <Icon name="check" size={15} />
      {saved.status === 'final' ? 'Selesai ditinjau' : 'Draf tersimpan'}{saved.reviewer ? `, ${saved.reviewer}` : ''}, {whenText(saved.at)}
      <span class="revision">(revisi {saved.revision})</span>
    {:else}
      Belum ada tinjauan tersimpan
    {/if}
  </p>
  {#if done && ws.batch.open !== null && next === null}<p>Semua foto dalam daftar sudah ditinjau.</p>{/if}
  <div class="buttons">
    <button
      type="button"
      disabled={ws.saving || (saved !== null && !ws.dirty)}
      onclick={() => ws.save('draft')}
      data-tip="Simpan draf"
      data-key="Ctrl S"
      data-side="above">Simpan draf</button
    >
    {#if done && next !== null}
      <button type="button" class="primary" onclick={() => ws.openCase(next)}>Lanjut ke foto {next}</button>
    {:else}
      <button type="button" class="primary" disabled={ws.saving || done} onclick={onfinish}>Selesai ditinjau</button>
    {/if}
  </div>
</div>

<style>
  .bar {
    padding: 10px 16px 12px;
    border-top: 1px solid var(--line);
  }
  p {
    display: flex;
    align-items: center;
    gap: 6px;
    min-height: 20px;
    margin-bottom: 8px;
    font-size: 13px;
  }
  .revision {
    color: var(--soft);
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--warn);
  }
  .buttons {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
  }
  button {
    padding: 0 6px;
  }
</style>
