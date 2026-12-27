<script lang="ts">
  import type { Analysis, Finding } from '../lib/contracts';
  import { flagOf, ROLE_TEXT, roleOf, scoreText, sideText, STATUS_TEXT } from '../lib/text';

  interface Props {
    analysis: Analysis;
    /** The question this answer belongs to. The box above may hold a newer one. */
    question: string;
    mock: boolean;
    active?: string | null;
    showOthers?: boolean;
    onfocus?: (finding: Finding) => void;
  }
  let {
    analysis,
    question,
    mock,
    active = $bindable(null),
    showOthers = $bindable(true),
    onfocus = () => {},
  }: Props = $props();

  const checked = $derived(analysis.checked);
  const flag = $derived(flagOf(checked));
  const ORDER = { cited: 0, disputed: 1, other: 2 };
  const rows = $derived(
    analysis.detector.findings
      .map((finding) => ({ finding, role: roleOf(finding.id, checked) }))
      .sort((a, b) => ORDER[a.role] - ORDER[b.role]),
  );
</script>

<section class="answer" aria-live="polite">
  {#if flag}
    <div class="flag" role="alert">
      <strong>{flag.title}</strong>
      <p>{flag.explanation}</p>
    </div>
  {/if}

  <h2>{mock ? 'Jawaban contoh, bukan hasil nyata' : 'Jawaban'}</h2>
  <p class="question">{question}</p>
  {#if checked.answer}
    <p class="status">{STATUS_TEXT[checked.answer.status]}</p>
    <p class="text">{checked.answer.jawaban}</p>
    {#if checked.answer.alasan.trim()}
      <h3>Alasan</h3>
      <p>{checked.answer.alasan}</p>
    {/if}
    {#if checked.dropped_ids.length}
      <p class="note">Rujukan yang tidak dipakai: {checked.dropped_ids.join(', ')}</p>
    {/if}
  {:else}
    <div class="flag" role="alert">
      <strong>Model tidak memberi jawaban yang sah</strong>
      <p>Tidak ada jawaban yang ditampilkan. Coba tanyakan lagi, atau ubah pertanyaannya.</p>
    </div>
  {/if}
</section>

<section class="findings">
  <h2>Temuan detektor</h2>
  {#if rows.length === 0}
    <p>Detektor tidak menemukan apa pun di atas ambang. Ini tidak berarti foto normal.</p>
  {:else}
    <ul>
      {#each rows as { finding, role } (finding.id)}
        <li>
          <button
            type="button"
            class={['row', role, { active: active === finding.id }]}
            title="Perbesar kotak ini"
            onpointerenter={() => (active = finding.id)}
            onpointerleave={() => (active = null)}
            onfocus={() => (active = finding.id)}
            onblur={() => (active = null)}
            onclick={() => onfocus(finding)}
          >
            <span class="id">{finding.id}</span>
            <span class="label">{finding.label}</span>
            <span class="score">Skor {scoreText(finding.score)}</span>
            <span class="where">Sisi: {sideText(finding.side)}. Zona: {finding.zone}.</span>
            <span class="role">{ROLE_TEXT[role]}</span>
          </button>
        </li>
      {/each}
    </ul>
    <label class="toggle"><input type="checkbox" bind:checked={showOthers} /> Gambar juga kotak yang tidak dirujuk</label>
    <p class="note">Zona adalah perkiraan dari sepertiga tinggi gambar, bukan zona paru.</p>
  {/if}
</section>

<style>
  section {
    padding: 18px 20px;
    border-top: 1px solid var(--edge);
  }
  h3 {
    margin: 14px 0 2px;
    font: 600 15px var(--display);
  }
  p {
    margin: 0;
  }
  .flag {
    margin: 0 -20px 16px;
    padding: 12px 20px;
    background: var(--disputed);
    color: #000;
  }
  .flag strong {
    font: 700 21px/1.2 var(--display);
  }
  section > .flag:first-child {
    margin-top: -18px;
  }
  .question + .flag {
    margin-top: 10px;
  }
  .question,
  .note {
    color: var(--ink-soft);
  }
  .note {
    margin-top: 10px;
    font-size: 14px;
  }
  .status {
    margin-top: 10px;
    font: 700 28px/1.2 var(--display);
  }
  .text {
    font-size: 17px;
  }
  ul {
    list-style: none;
    margin: 0 -20px;
    padding: 0;
  }
  .row {
    display: grid;
    grid-template-columns: 2.6em 1fr auto;
    gap: 0 10px;
    width: 100%;
    padding: 9px 20px;
    border: 0;
    border-left: 8px solid transparent;
    background: none;
    text-align: left;
  }
  .row.cited {
    border-left-color: var(--cited);
  }
  .row.disputed {
    border-left-color: var(--disputed);
  }
  .cited,
  .disputed {
    background: #fff;
  }
  .row.active {
    background: var(--ink);
    color: #fff;
  }
  .id,
  .label {
    font: 600 16px/1.5 var(--display);
  }
  .score {
    font-variant-numeric: tabular-nums;
  }
  .where {
    grid-column: 2 / -1;
  }
  .role {
    grid-column: 2 / -1;
    font-size: 14px;
  }
  .cited .role,
  .disputed .role {
    font-weight: 600;
  }
  .toggle {
    display: flex;
    gap: 8px;
    align-items: center;
    margin-top: 12px;
  }
</style>
