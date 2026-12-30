<script lang="ts">
  import { untrack } from 'svelte';
  import { QUESTION_LIMIT } from '../lib/contracts';
  import { DEMO_POINTED, DEMO_QUESTIONS } from '../lib/demo';
  import { numberOf } from '../lib/review';
  import { EXAMPLE_QUESTIONS, headingOf, NO_ANSWER_TEXT, POINTED_QUESTIONS, WAIT_TEXT } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Icon from './Icon.svelte';
  import Mark from './Mark.svelte';
  import ProblemNote from './ProblemNote.svelte';

  interface Props {
    ws: Workspace;
    onrestart: () => void;
  }
  let { ws, onrestart }: Props = $props();

  // Kept when the tab is opened again.
  let question = $state(untrack(() => ws.answer?.question ?? ''));
  const checked = $derived(ws.answer?.analysis.checked);
  const examples = $derived(
    ws.pointed.length ? (ws.demo ? DEMO_POINTED : POINTED_QUESTIONS) : ws.demo ? DEMO_QUESTIONS : EXAMPLE_QUESTIONS,
  );
  /** Until the first answer, and again for the first question about a box. */
  const showsExamples = $derived(ws.demo || !ws.answer || (ws.pointed.length > 0 && !ws.answer.about.length));

  function submit(event: SubmitEvent) {
    event.preventDefault();
    void ws.ask(question.trim());
  }
</script>

{#if !ws.canAsk}
  <div class="unavailable">
    <h2>Tanya jawab belum tersedia</h2>
    <p>Fitur ini belum terpasang di komputer ini. Temuan otomatis tetap bisa dipakai.</p>
  </div>
{/if}

<form onsubmit={submit}>
  <label for="question">Pertanyaan tentang foto ini</label>
  {#if ws.canAsk && ws.edits.findings.length}
    <fieldset class="boxes">
      <legend class="soft">Bertanya tentang kotak tertentu? Klik kotaknya, di sini atau pada foto.</legend>
      {#each ws.edits.findings as finding (finding.id)}
        {const chosen = $derived(ws.about.includes(finding.id))}
        <button
          type="button"
          class={{ chosen, hovered: ws.hovered === finding.id }}
          aria-pressed={chosen}
          aria-label="Kotak {numberOf(finding.id)}, {finding.label}"
          title={finding.label}
          onpointerenter={() => (ws.hovered = finding.id)}
          onpointerleave={() => (ws.hovered = null)}
          onfocus={() => (ws.hovered = finding.id)}
          onblur={() => (ws.hovered = null)}
          onclick={() => ws.point(finding.id)}
        >
          <Mark label={finding.label} number={numberOf(finding.id)} />
          {#if chosen}<span>{finding.label}</span><Icon name="close" size={12} />{/if}
        </button>
      {/each}
    </fieldset>
  {/if}
  <textarea
    id="question"
    rows="2"
    maxlength={QUESTION_LIMIT}
    readonly={ws.demo}
    disabled={!ws.canAsk}
    placeholder={ws.demo ? 'Pilih pertanyaan demo di bawah' : ws.pointed.length ? 'Tanya tentang kotak yang dipilih' : 'Tanya apa saja tentang foto ini'}
    bind:value={question}
    onkeydown={(event) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        event.currentTarget.form?.requestSubmit();
      }
    }}
  ></textarea>
  {#if ws.canAsk && showsExamples}
    <ul class="examples">
      {#each examples as example (example)}
        <li><button type="button" class="link" onclick={() => (question = example)}>{example}</button></li>
      {/each}
    </ul>
  {/if}
  {#if ws.asking}
    <progress aria-label="Menyusun jawaban"></progress>
    <p class="soft">{WAIT_TEXT[ws.demo ? 'ready' : ws.warm]}</p>
    <button type="button" onclick={ws.stopAsking}>Batalkan</button>
  {:else}
    <button class="primary" disabled={!ws.canAsk || !question.trim()}>Tanyakan</button>
  {/if}
</form>

{#if ws.askProblem}<ProblemNote problem={ws.askProblem} {onrestart} />{/if}

{#if ws.answer && checked}
  <!-- The verdict must be in sight without scrolling. -->
  <section class="answer" aria-live="polite" {@attach (node) => node.scrollIntoView({ block: 'nearest' })}>
    <p class="soft">{ws.answer.question}</p>
    <p class={['status', { warn: checked.warn }]} role={checked.warn ? 'alert' : undefined}>
      {#if checked.warn}<Icon name="warn" size={20} />{/if}
      {headingOf(checked, ws.answer.about)}
    </p>
    <p>{checked.text || NO_ANSWER_TEXT}{#if checked.note}{' '}<span class="note">{checked.note}</span>{/if}</p>
    {#if ws.changedAi && !ws.answer.about.length}
      <p class="soft">Jawaban ini memakai temuan asli AI, belum perubahan Anda di tab Temuan.</p>
    {/if}
  </section>
{/if}

<style>
  .unavailable {
    padding: 14px 16px 0;
  }
  .unavailable p {
    margin-top: 4px;
    color: var(--soft);
  }
  form {
    display: grid;
    gap: 8px;
    padding: 14px 16px;
    justify-items: start;
  }
  form label {
    font-weight: 600;
  }
  .boxes {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    width: 100%;
    margin: 0;
    padding: 0;
    border: 0;
  }
  .boxes legend {
    padding: 0 0 6px;
  }
  .boxes button {
    display: flex;
    align-items: center;
    gap: 6px;
    min-height: 28px;
    padding: 3px;
    border-color: transparent;
  }
  .boxes button.hovered {
    background: var(--raised);
  }
  .boxes button.chosen {
    padding-right: 8px;
    border-color: var(--edge);
    background: var(--raised);
  }
  .examples button {
    text-align: left;
    justify-content: start;
  }
  section {
    display: grid;
    gap: 6px;
    padding: 12px 16px 16px;
    border-top: 1px solid var(--line);
  }
  .status {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 20px;
    font-weight: 600;
    line-height: 1.3;
  }
  .status.warn {
    color: var(--warn);
  }
  .soft {
    color: var(--soft);
    font-size: 13px;
  }
  .note {
    color: var(--soft);
  }
</style>
