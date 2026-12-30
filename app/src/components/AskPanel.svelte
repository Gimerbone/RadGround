<script lang="ts">
  import { untrack } from 'svelte';
  import { QUESTION_LIMIT } from '../lib/contracts';
  import { DEMO_POINTED, DEMO_QUESTIONS } from '../lib/demo';
  import { numberOf } from '../lib/review';
  import { possibleOf } from '../lib/classes';
  import { COLORS } from '../lib/colors';
  import { patientSide } from '../lib/geometry';
  import { suggest, suggestAbout, type Suggestion } from '../lib/suggest';
  import { headingOf, NO_ANSWER_TEXT, WAIT_TEXT } from '../lib/text';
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
  /** After the first answer only a few, so that the answer stays in sight. */
  const suggestions = $derived.by((): Suggestion[] => {
    // The demo knows only these.
    if (ws.demo) return (ws.pointed.length ? DEMO_POINTED : DEMO_QUESTIONS).map((text) => ({ text, label: null }));
    if (ws.pointed.length) return suggestAbout(ws.pointed.map((f) => numberOf(f.id)), ws.asked);
    const width = ws.current?.study.width ?? 1;
    const found = ws.edits.findings.map((f) => ({ label: f.label, side: patientSide(f.box, width, ws.midline) }));
    return suggest({ found, possible: possibleOf(ws.classes).map((f) => f.label), asked: ws.asked }, ws.asked.length ? 3 : 5);
  });

  let field: HTMLTextAreaElement;

  function ask(text: string) {
    question = text;
    void ws.ask(text);
  }

  /** The label disappears once it is answered, so the keyboard goes on in the field. */
  function take(text: string) {
    field.focus();
    ask(text);
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    ask(question.trim());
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
    bind:this={field}
    bind:value={question}
    onkeydown={(event) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        event.currentTarget.form?.requestSubmit();
      }
    }}
  ></textarea>
  {#if ws.asking}
    <progress aria-label="Menyusun jawaban"></progress>
    <p class="soft">{WAIT_TEXT[ws.demo ? 'ready' : ws.warm]}</p>
    <button type="button" onclick={ws.stopAsking}>Batalkan</button>
  {:else}
    <button class="primary" disabled={!ws.canAsk || !question.trim()}>Tanyakan</button>
  {/if}
  {#if ws.canAsk && suggestions.length}
    <ul class="suggestions" aria-label="Saran pertanyaan">
      {#each suggestions as { text, label } (text)}
        <li>
          <button type="button" onclick={() => take(text)}>
            {#if label}<i style:background={COLORS[label]}></i>{/if}{text}
          </button>
        </li>
      {/each}
    </ul>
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
  .suggestions {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .suggestions button {
    min-height: 28px;
    padding: 4px 11px;
    border-color: var(--line);
    border-radius: 14px;
    background: var(--raised);
    font-size: 13px;
    line-height: 1.35;
    text-align: left;
  }
  .suggestions button:hover {
    border-color: var(--accent);
  }
  .suggestions i {
    flex: none;
    width: 8px;
    height: 8px;
    border-radius: 50%;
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
