<script lang="ts">
  import { otherChances } from '../lib/classes';
  import { scoreText } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Mark from './Mark.svelte';
  import ProblemNote from './ProblemNote.svelte';

  let { ws, onrestart }: { ws: Workspace; onrestart: () => void } = $props();

  const rows = $derived(ws.classes ? otherChances(ws.classes, ws.ai) : []);
</script>

<!-- For who wants to know more. What matters of it is already said above the list of findings. -->
{#if rows.length}
  <details>
    <summary>Peluang jenis temuan lain</summary>
    <p class="soft">Perkiraan AI untuk jenis yang tidak ditandainya pada foto ini. Garis tegak: batas untuk "mungkin ada".</p>
    <ul>
      {#each rows as row (row.label)}
        <li class={{ possible: row.possible }}>
          <Mark label={row.label} />
          <span class="name">{row.label}</span>
          <span class="bar" aria-hidden="true"><i style:width="{row.score * 100}%"></i><b style:left="{row.limit * 100}%"></b></span>
          <span class="score">{scoreText(row.score)}</span>
          {#if row.possible}<span class="maybe">Mungkin ada</span>{/if}
        </li>
      {/each}
    </ul>
  </details>
{:else if ws.classify === 'failed' && ws.classifyProblem}
  <ProblemNote
    problem={{ ...ws.classifyProblem, message: `AI gagal memeriksa kemungkinan temuan lain. ${ws.classifyProblem.message}` }}
    onretry={ws.retryClassifier}
    {onrestart}
  />
{/if}

<style>
  details {
    padding: 10px 0;
    border-top: 1px solid var(--line);
  }
  summary {
    padding: 0 16px;
  }
  .soft {
    margin: 6px 16px;
    color: var(--soft);
    font-size: 13px;
  }
  li {
    display: grid;
    grid-template-columns: 10px minmax(0, 1fr) 88px 34px;
    align-items: center;
    gap: 0 10px;
    padding: 4px 16px;
  }
  li.possible {
    background: var(--raised);
  }
  .bar {
    position: relative;
    height: 6px;
    border-radius: 3px;
    background: var(--field);
    box-shadow: 0 0 0 1px var(--line);
  }
  .bar i {
    display: block;
    height: 100%;
    border-radius: 3px;
    background: var(--soft);
  }
  .possible .bar i {
    background: var(--warn);
  }
  .bar b {
    position: absolute;
    top: -3px;
    width: 2px;
    height: 12px;
    margin-left: -1px;
    background: var(--text);
  }
  .score {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .maybe {
    grid-column: 2 / -1;
    font-size: 13px;
    color: var(--warn);
  }
</style>
