<script lang="ts">
  import type { ClassScore } from '../lib/contracts';
  import { PART_TEXT, worthText } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Icon from './Icon.svelte';
  import ProblemNote from './ProblemNote.svelte';

  /** `possible`: what the AI suspects without a place. It belongs to what the photo looks like. */
  let { ws, possible, onrestart }: { ws: Workspace; possible: ClassScore[]; onrestart: () => void } = $props();

  const writing = $derived(ws.describe === 'waiting' || ws.describe === 'running');
</script>

{#if possible.length || ws.describe !== 'idle'}
  <section aria-label="Deskripsi foto">
    {#if ws.describe !== 'idle'}
      <details bind:open={ws.descriptionOpen}>
        <summary>Deskripsi foto</summary>
        {#if writing}
          <p class="soft" role="status">AI sedang membaca foto dan menulis deskripsinya.</p>
          <progress aria-label="AI sedang menulis deskripsi"></progress>
        {:else if ws.description?.parts.length}
          <dl>
            {#each ws.description.parts as { part, text } (part)}
              <div><dt>{PART_TEXT[part]}:</dt> <dd>{text}</dd></div>
            {/each}
          </dl>
        {:else if ws.describe === 'no_room'}
          <p class="soft">Belum dibuat, karena memori kartu grafis sedang dipakai aplikasi lain.</p>
          <button type="button" onclick={ws.describeNow}>Buat deskripsi</button>
        {:else if ws.describe === 'done'}
          <p class="soft">AI tidak dapat mendeskripsikan foto ini.</p>
        {/if}
      </details>
      {#if ws.describe === 'failed' && ws.describeProblem}
        <ProblemNote problem={{ ...ws.describeProblem, message: `Deskripsi foto gagal dibuat. ${ws.describeProblem.message}` }} onretry={ws.describeNow} {onrestart} />
      {/if}
    {/if}
    {#each possible as hint (hint.label)}
      <div class="possible">
        <Icon name="warn" />
        <div>
          <p><b>Kemungkinan {hint.label}.</b> Gambaran foto dapat sesuai dengan temuan ini, tetapi lokasinya belum dapat ditandai dengan kotak.</p>
          <p class="soft">{worthText(hint)}</p>
        </div>
      </div>
    {/each}
    {#if possible.length || (ws.description?.parts.length && ws.descriptionOpen)}
      <p class="soft confirm">Ditulis AI dan bisa keliru. Mohon dikonfirmasi pada foto.</p>
    {/if}
  </section>
{/if}

<style>
  section {
    padding: 10px 0;
    border-top: 1px solid var(--line);
  }
  summary {
    padding: 0 16px;
    font-weight: 600;
  }
  dl {
    display: grid;
    gap: 6px;
    margin: 6px 16px;
  }
  dt,
  dd {
    display: inline;
    margin: 0;
  }
  dt {
    color: var(--soft);
  }
  .soft {
    color: var(--soft);
    font-size: 13px;
  }
  details > .soft,
  .confirm {
    margin: 6px 16px;
  }
  details > button {
    margin: 2px 16px 6px;
  }
  .possible {
    display: flex;
    gap: 10px;
    padding: 4px 16px;
  }
  .possible > :global(svg) {
    flex: none;
    margin-top: 1px;
    color: var(--warn);
  }
  .possible b {
    font-weight: 600;
  }
</style>
