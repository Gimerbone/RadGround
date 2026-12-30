<script lang="ts">
  import { untrack } from 'svelte';
  import { QUESTION_LIMIT } from '../lib/contracts';
  import { DEMO_QUESTIONS } from '../lib/demo';
  import { decidedText, EXAMPLE_QUESTIONS, flagOf, headingOf, hintRateText, hitRateText, isUntrained, placeText, ROLE_TEXT, roleOf, scoreText, WAIT_TEXT } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Icon from './Icon.svelte';
  import ProblemNote from './ProblemNote.svelte';
  import TrialNote from './TrialNote.svelte';

  interface Props {
    ws: Workspace;
    onrestart: () => void;
  }
  let { ws, onrestart }: Props = $props();

  // Kept when the tab is opened again.
  let question = $state(untrack(() => ws.answer?.question ?? ''));
  const checked = $derived(ws.answer?.analysis.checked);
  const flag = $derived(checked && flagOf(checked));
  const ORDER = { cited: 0, disputed: 1, other: 2 };
  const rows = $derived(
    checked
      ? ws.answer!.analysis.detector.findings
          .map((finding) => ({ finding, role: roleOf(finding.id, checked) }))
          .sort((a, b) => ORDER[a.role] - ORDER[b.role])
      : [],
  );

  function submit(event: SubmitEvent) {
    event.preventDefault();
    void ws.ask(question.trim());
  }
</script>

{#if ws.canAsk && isUntrained(ws.models.vlm)}<TrialNote about="ask" />{/if}
{#if !ws.canAsk}
  <div class="unavailable">
    <h2>Tanya jawab belum tersedia</h2>
    <p>Model bahasa belum terpasang di komputer ini. Penandaan temuan tetap bisa dipakai.</p>
  </div>
{/if}

<form onsubmit={submit}>
  <label for="question">Pertanyaan tentang foto ini</label>
  <textarea
    id="question"
    rows="2"
    maxlength={QUESTION_LIMIT}
    readonly={ws.demo}
    disabled={!ws.canAsk}
    placeholder={ws.demo ? 'Pilih pertanyaan demo di bawah' : 'Tanya apa saja tentang foto ini'}
    bind:value={question}
    onkeydown={(event) => {
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        event.currentTarget.form?.requestSubmit();
      }
    }}
  ></textarea>
  {#if ws.canAsk && (!ws.answer || ws.demo)}
    <ul class="examples">
      {#each ws.demo ? DEMO_QUESTIONS : EXAMPLE_QUESTIONS as example (example)}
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
  <!-- The flag and the answer must be in sight without scrolling. -->
  <section aria-live="polite" {@attach (node) => node.scrollIntoView({ block: 'nearest' })}>
    {#if flag}
      <div class="flag" role="alert">
        <Icon name="warn" size={22} />
        <div><strong>{flag.title}</strong><p>{flag.explanation}</p></div>
      </div>
    {/if}
    <div class="answer">
      <p class="soft">{ws.answer.question}</p>
      <p class="status">{headingOf(checked)}</p>
      {#if checked.free}
        <p class="soft">{decidedText(checked)}</p>
        <p>{checked.free}</p>
      {:else if checked.answer}
        <p class="soft">{decidedText(checked)}</p>
        <p>{checked.answer.jawaban}</p>
        {#each checked.hints as hint (hint.label)}<p class="soft">{hintRateText(hint)}</p>{/each}
        {#each checked.hit_rates as rate (rate.label)}<p class="soft">{hitRateText(rate)}</p>{/each}
        {#if checked.answer.alasan.trim()}<p class="reason"><b>Penjelasan MedGemma:</b> {checked.answer.alasan}</p>{/if}
        {#if checked.dropped_ids.length}<p class="soft">Rujukan yang tidak dipakai: {checked.dropped_ids.join(', ')}</p>{/if}
      {:else}
        <p>Model tidak memberi jawaban yang sah. Coba tanyakan lagi, atau ubah pertanyaannya.</p>
      {/if}
    </div>
    {#if rows.length}
      <h2>Temuan AI pada foto</h2>
      <ul>
        {#each rows as { finding, role } (finding.id)}
          <li
            class={[role, { hovered: ws.hovered === finding.id }]}
            onpointerenter={() => (ws.hovered = finding.id)}
            onpointerleave={() => (ws.hovered = null)}
          >
            <span class="id">{finding.id}</span>
            <span><b>{finding.label}</b><br />{placeText(finding)}{#if !checked.free}<br />{ROLE_TEXT[role]}{/if}</span>
            <span class="score">Skor AI {scoreText(finding.score)}</span>
          </li>
        {/each}
      </ul>
    {/if}
    <p class="soft basis">{checked.free ? 'MedGemma melihat foto dan temuan AI' : 'Jawaban disusun dari temuan AI'}, bukan perubahan Anda di tab Temuan.</p>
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
  .examples button {
    text-align: left;
    justify-content: start;
  }
  section {
    border-top: 1px solid var(--line);
  }
  .flag {
    display: flex;
    gap: 10px;
    padding: 12px 16px;
    background: var(--warn);
    color: #000;
  }
  .flag strong {
    font-size: 17px;
    line-height: 1.3;
  }
  .answer {
    display: grid;
    gap: 4px;
    padding: 12px 16px 16px;
  }
  .status {
    font-size: 20px;
    font-weight: 600;
    line-height: 1.3;
  }
  .status + .soft {
    margin-bottom: 6px;
  }
  .reason {
    margin-top: 6px;
  }
  .reason b {
    font-weight: 600;
  }
  .soft {
    color: var(--soft);
    font-size: 13px;
  }
  section h2 {
    padding: 0 16px 6px;
  }
  li[class] {
    display: grid;
    grid-template-columns: 28px minmax(0, 1fr) auto;
    gap: 8px;
    padding: 7px 16px 7px 13px;
    border-left: 3px solid transparent;
    font-size: 13px;
  }
  li b {
    font-size: 14px;
    font-weight: 600;
  }
  li.cited {
    border-left-color: var(--accent);
  }
  li.disputed {
    border-left-color: var(--warn);
  }
  li.hovered {
    background: var(--raised);
  }
  .id {
    font: 600 14px/1.5 var(--mark);
  }
  .score {
    font-variant-numeric: tabular-nums;
  }
  .basis {
    padding: 10px 16px 16px;
  }
</style>
