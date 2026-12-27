<script lang="ts">
  import type { Problem } from '../lib/workspace.svelte';
  import Icon from './Icon.svelte';

  interface Props {
    problem: Problem;
    onrestart: () => void;
    onretry?: () => void;
    onclose?: () => void;
  }
  let { problem, onrestart, onretry, onclose }: Props = $props();
</script>

<div class="problem" role="alert">
  <Icon name="warn" />
  <div>
    <p>{problem.message}</p>
    {#if problem.detail}<details><summary>Rincian teknis</summary><pre>{problem.detail}</pre></details>{/if}
    <div class="actions">
      {#if onretry}<button type="button" onclick={onretry}>Coba lagi</button>{/if}
      {#if problem.restart}<button type="button" onclick={onrestart}>Jalankan ulang layanan</button>{/if}
    </div>
  </div>
  {#if onclose}
    <button type="button" class="icon plain" aria-label="Tutup pesan" onclick={onclose}><Icon name="close" size={14} /></button>
  {/if}
</div>

<style>
  .problem {
    display: flex;
    gap: 10px;
    padding: 12px 16px;
    border-left: 3px solid var(--danger);
    background: var(--raised);
  }
  .problem > button {
    align-self: flex-start;
    margin: -6px -8px 0 auto;
  }
  .problem > :global(svg) {
    margin-top: 1px;
    color: var(--danger);
  }
  .problem > div {
    flex: 1;
    min-width: 0;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .actions:not(:empty) {
    margin-top: 8px;
  }
  pre {
    max-height: 140px;
    margin: 6px 0 0;
    overflow: auto;
    font: 12px/1.4 Consolas, monospace;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
</style>
