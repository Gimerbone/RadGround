<script lang="ts">
  import { classRows } from '../lib/classes';
  import { CLASS_MARK, hintRateText, scoreText } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import ProblemNote from './ProblemNote.svelte';

  let { ws, onrestart }: { ws: Workspace; onrestart: () => void } = $props();

  let all = $state(false);
  const rows = $derived(ws.classes ? classRows(ws.classes, ws.ai, !all) : []);
  const more = $derived(ws.classes ? ws.classes.findings.length : 0);
</script>

<!-- Without a classifier there is nothing to say: everything else works as before. -->
{#if ws.classify === 'running' || ws.classify === 'failed' || ws.classes}
  <section aria-label="Klasifikasi seluruh foto">
    <h2>Klasifikasi seluruh foto</h2>
    {#if ws.classes}
      <p class="soft">Pendapat kedua AI, tanpa lokasi. Skor adalah perkiraan peluang temuan itu ada.</p>
      <ul>
        {#each rows as row (row.label)}
          <li class={row.mark}>
            <span class="name">{row.label}</span>
            <span class="bar" aria-hidden="true"><i style:width="{row.score * 100}%"></i><b style:left="{row.limit * 100}%"></b></span>
            <span class="score">{scoreText(row.score)}</span>
            {#if row.mark}<span class="mark">{CLASS_MARK[row.mark]}</span>{/if}
            {#if row.mark === 'possible'}<span class="rate">{hintRateText(row)}</span>{/if}
          </li>
        {/each}
      </ul>
      <p class="soft">Garis tegak: batas "mungkin ada" untuk temuan tanpa kotak.</p>
      <button type="button" class="link" aria-expanded={all} onclick={() => (all = !all)}>
        {all ? 'Tampilkan yang utama saja' : `Tampilkan semua ${more} jenis`}
      </button>
    {:else if ws.classify === 'failed' && ws.classifyProblem}
      <ProblemNote
        problem={{ ...ws.classifyProblem, message: `Klasifikasi gagal dibuat. ${ws.classifyProblem.message}` }}
        onretry={ws.retryClassifier}
        {onrestart}
      />
    {:else}
      <p class="soft" role="status">AI sedang menilai seluruh foto.</p>
      <progress aria-label="AI sedang menilai seluruh foto"></progress>
    {/if}
  </section>
{/if}

<style>
  section {
    display: grid;
    gap: 6px;
    justify-items: start;
    padding: 10px 0 12px;
    border-top: 1px solid var(--line);
  }
  h2,
  section > p,
  section > button {
    margin: 0 16px;
  }
  ul,
  progress,
  section > :global(.problem) {
    width: 100%;
  }
  .soft {
    color: var(--soft);
    font-size: 13px;
  }
  li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 88px 34px;
    align-items: center;
    gap: 0 10px;
    padding: 4px 16px 4px 13px;
    border-left: 3px solid transparent;
  }
  li.possible {
    padding-block: 7px;
    border-left-color: var(--warn);
    background: var(--raised);
  }
  li.possible .name {
    font-weight: 600;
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
  .boxed .bar i {
    background: var(--accent);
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
  .mark,
  .rate {
    grid-column: 1 / -1;
    font-size: 13px;
    color: var(--soft);
  }
  .possible .mark {
    color: var(--warn);
  }
</style>
