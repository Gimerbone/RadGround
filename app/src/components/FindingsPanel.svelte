<script lang="ts">
  import { tick } from 'svelte';
  import { possibleOf } from '../lib/classes';
  import { NOTE_LIMIT } from '../lib/contracts';
  import { placeBox } from '../lib/edit';
  import { patientSide, zone, type Box } from '../lib/geometry';
  import { aiFindingOf, numberOf, originOf, removedFrom, type DoctorFinding, type Origin } from '../lib/review';
  import { isUntrained, ORIGIN_TEXT, placeText, scoreText, worthText } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import ClassPanel from './ClassPanel.svelte';
  import Icon, { type IconName } from './Icon.svelte';
  import LabelPicker from './LabelPicker.svelte';
  import Mark from './Mark.svelte';
  import ProblemNote from './ProblemNote.svelte';
  import TrialNote from './TrialNote.svelte';

  interface Props {
    ws: Workspace;
    drawing: boolean;
    onadd: () => void;
    onaddmiddle: () => void;
    onreveal: (box: Box) => void;
    onask: (finding: DoctorFinding) => void;
    onrestart: () => void;
  }
  let { ws, drawing, onadd, onaddmiddle, onreveal, onask, onrestart }: Props = $props();

  const study = $derived(ws.current!.study);
  const rows = $derived(
    ws.edits.findings.map((finding) => {
      const box = ws.boxOf(finding);
      const place = { side: patientSide(box, study.width, ws.midline), zone: zone(box, study.height) };
      return { finding, box, place, origin: originOf({ ...finding, box }, ws.ai), source: aiFindingOf(finding, ws.ai), open: ws.selected === finding.id };
    }),
  );
  const possible = $derived(possibleOf(ws.classes));
  const removed = $derived(removedFrom(ws.edits, ws.ai));

  const ORIGIN_ICON: Record<Origin, IconName> = { ai: 'ai', ai_edited: 'pencil', doctor: 'doctor' };

  /** The finding whose name is being changed. */
  let naming = $state<string | null>(null);

  function choose(finding: DoctorFinding) {
    naming = null;
    if (ws.selected === finding.id) return ws.select(null);
    ws.select(finding.id);
    onreveal(finding.box);
  }

  // A box that is picked on the film may be far down the list.
  let list: HTMLElement;
  $effect(() => {
    const id = ws.selected;
    if (id) void tick().then(() => list?.querySelector(`[data-id="${id}"]`)?.scrollIntoView({ block: 'nearest' }));
  });

  const FIELDS = ['Kiri', 'Atas', 'Lebar', 'Tinggi'];
  const asFields = ([x0, y0, x1, y1]: Box) => [x0, y0, x1 - x0, y1 - y0].map(Math.round) as Box;

  function setField(finding: DoctorFinding, index: number, input: HTMLInputElement) {
    const fields = asFields(finding.box);
    const value = input.valueAsNumber;
    if (Number.isFinite(value) && value !== fields[index]) {
      fields[index] = value;
      ws.change(finding.id, { box: placeBox(...fields, study) }, `field${index}`);
    }
    // Also when the value was not usable: the field shows what is really stored.
    input.value = String(asFields(ws.edits.findings.find((f) => f.id === finding.id)!.box)[index]);
  }
</script>

{#each study.warnings as warning (warning)}
  <p class="note warning"><Icon name="warn" /><span>{warning}</span></p>
{/each}

<!-- One line about the AI. Quiet, because everything below works without it. -->
{#if isUntrained(ws.ai?.detector)}<TrialNote about="findings" />{/if}
{#if ws.detect === 'running'}
  <div class="note" role="status"><Icon name="ai" /><span>AI sedang memeriksa foto. Anda bisa mulai menandai.</span></div>
  <progress aria-label="AI sedang memeriksa foto"></progress>
{:else if ws.detect === 'no_model'}
  <p class="note"><Icon name="ai" /><span>Temuan otomatis belum tersedia. Tandai temuan sendiri.</span></p>
{:else if ws.detect === 'failed' && ws.detectProblem}
  <ProblemNote problem={{ ...ws.detectProblem, message: `Temuan otomatis gagal dibuat. ${ws.detectProblem.message}` }} onretry={ws.retryDetector} {onrestart} />
{:else if ws.detect === 'offered' && ws.offer}
  <div class="note">
    <Icon name="ai" />
    {#if ws.offer.findings.length}
      <div>
        <p>AI menemukan {ws.offer.findings.length} temuan setelah tinjauan ini disimpan.</p>
        <button type="button" onclick={ws.acceptOffer}>Tambahkan ke daftar</button>
      </div>
    {:else}
      <span>AI tidak menemukan kelainan pada foto ini.</span>
    {/if}
  </div>
{:else if ws.classify === 'running'}
  <!-- Until then "nothing found" would be too early. -->
  <div class="note" role="status"><Icon name="ai" /><span>AI masih memeriksa kemungkinan temuan lain.</span></div>
  <progress aria-label="AI masih memeriksa foto"></progress>
{:else if ws.detect === 'done' && ws.ai?.findings.length === 0 && !possible.length}
  <p class="note"><Icon name="ai" /><span>AI tidak menemukan kelainan. Ini tidak berarti foto normal.</span></p>
{/if}

{#each possible as hint (hint.label)}
  <p class="note possible">
    <Icon name="warn" />
    <span><b>Mungkin ada {hint.label}</b>, tetapi AI tidak bisa menunjukkan lokasinya. {worthText(hint)} Periksa sendiri fotonya.</span>
  </p>
{/each}

<section aria-label="Daftar temuan">
  <div class="title">
    <h2>{rows.length ? `${rows.length} temuan` : 'Belum ada temuan'}</h2>
    <button type="button" onclick={onadd} aria-pressed={drawing} data-tip="Tambah temuan" data-key="N" data-side="below">
      <Icon name="draw" size={16} /> Tambah
    </button>
  </div>

  {#if drawing && !ws.pending}
    <div class="hint">
      <p>Seret pada foto untuk menggambar kotak.</p>
      <button type="button" class="link" onclick={onaddmiddle}>Letakkan kotak di tengah foto</button>
    </div>
  {/if}

  {#if ws.pending}
    <div class="editor new">
      <h3>Temuan baru: pilih jenisnya</h3>
      <LabelPicker onpick={(label) => ws.addPending(label)} oncancel={() => (ws.pending = null)} />
      <button type="button" class="link" onclick={() => (ws.pending = null)}>Batalkan kotak ini</button>
    </div>
  {/if}

  {#if !rows.length && !ws.pending && !drawing}
    <p class="empty">Tambahkan temuan, atau simpan sebagai foto normal lewat "Selesai ditinjau".</p>
  {/if}

  <ul bind:this={list}>
    {#each rows as { finding, box, place, origin, source, open } (finding.id)}
      <li class={{ open, hovered: ws.hovered === finding.id }} data-id={finding.id}>
        <button
          type="button"
          class="row"
          aria-expanded={open}
          onpointerenter={() => (ws.hovered = finding.id)}
          onpointerleave={() => (ws.hovered = null)}
          onfocus={() => (ws.hovered = finding.id)}
          onblur={() => (ws.hovered = null)}
          onclick={() => choose(finding)}
        >
          <Mark label={finding.label} number={numberOf(finding.id)} />
          <span class="name">{finding.label}</span>
          {#if origin === 'ai' && source}<span class="score">Skor AI {scoreText(source.score)}</span>{/if}
          <span class="place">{placeText(place)}</span>
          <span class="origin"><Icon name={ORIGIN_ICON[origin]} size={14} /> {ORIGIN_TEXT[origin]}</span>
          {#if finding.note && !open}<span class="excerpt">{finding.note}</span>{/if}
        </button>

        {#if open}
          <div class="editor">
            {#if naming === finding.id}
              <LabelPicker
                value={finding.label}
                onpick={(label) => {
                  naming = null;
                  if (label !== finding.label) ws.change(finding.id, { label });
                }}
                oncancel={() => (naming = null)}
              />
            {:else}
              <button type="button" class="wide" onclick={() => (naming = finding.id)}>Ganti jenis temuan</button>
            {/if}

            <label>
              Catatan temuan
              <textarea
                rows="2"
                maxlength={NOTE_LIMIT}
                value={finding.note}
                oninput={(event) => ws.change(finding.id, { note: event.currentTarget.value }, 'note')}
              ></textarea>
            </label>

            <fieldset>
              <legend>Posisi dan ukuran, dalam piksel foto</legend>
              {#each asFields(box) as value, i (i)}
                <label>
                  {FIELDS[i]}
                  <input type="number" step="1" min="0" {value} onchange={(event) => setField(finding, i, event.currentTarget)} />
                </label>
              {/each}
            </fieldset>

            {#if origin === 'ai_edited' && source}
              <p class="soft">
                Versi asli AI: {source.label}, {placeText(source)}, skor {scoreText(source.score)}. Skor itu tidak berlaku untuk versi Anda.
              </p>
            {/if}
            <div class="actions">
              {#if ws.canAsk}
                <button type="button" onclick={() => onask(finding)}><Icon name="ask" size={16} /> Tanyakan</button>
              {/if}
              {#if origin === 'ai_edited'}
                <button type="button" onclick={() => ws.revert(finding.id)}>Kembalikan ke versi AI</button>
              {/if}
              <button type="button" onclick={() => ws.remove(finding.id)} data-tip="Hapus temuan" data-key="Delete" data-side="above">
                <Icon name="remove" size={16} /> Hapus
              </button>
            </div>
          </div>
        {/if}
      </li>
    {/each}
  </ul>
</section>

<ClassPanel {ws} {onrestart} />

{#if removed.length}
  <section aria-label="Temuan AI yang dihapus">
    <h2 class="title">Temuan AI yang Anda hapus</h2>
    <ul>
      {#each removed as source (source.id)}
        <li class="removed">
          <span><s>{source.label}</s><br /><span class="soft">{placeText(source)}, skor AI {scoreText(source.score)}</span></span>
          <button type="button" aria-label="Pulihkan {source.label}" onclick={() => ws.restore(source.id)}>Pulihkan</button>
        </li>
      {/each}
    </ul>
  </section>
{/if}

<section>
  <label class="general">
    Catatan umum
    <textarea rows="2" maxlength={NOTE_LIMIT} value={ws.edits.note} oninput={(event) => ws.setNote(event.currentTarget.value)}></textarea>
  </label>
  {#if rows.length}<p class="soft">Zona adalah sepertiga tinggi foto, bukan zona paru.</p>{/if}
</section>

<style>
  section {
    border-top: 1px solid var(--line);
    padding: 10px 0;
  }
  section:first-child {
    border-top: 0;
  }
  .title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 16px 8px;
  }
  .note {
    display: flex;
    gap: 10px;
    padding: 10px 16px;
    color: var(--soft);
  }
  .note > :global(svg) {
    margin-top: 1px;
  }
  .note button {
    margin-top: 6px;
    color: var(--text);
  }
  .warning {
    color: var(--warn);
  }
  .possible b {
    font-weight: 600;
    color: var(--text);
  }
  .possible > :global(svg) {
    color: var(--warn);
  }
  progress {
    margin-bottom: 2px;
  }
  .hint,
  .empty {
    padding: 2px 16px 10px;
    color: var(--soft);
  }
  .soft {
    color: var(--soft);
    font-size: 13px;
  }

  li {
    border-left: 3px solid transparent;
  }
  li.hovered {
    background: var(--raised);
  }
  li.open {
    border-left-color: var(--accent);
    background: var(--raised);
  }
  .row {
    display: grid;
    grid-template-columns: 24px minmax(0, 1fr) auto;
    justify-items: start;
    gap: 0 8px;
    width: 100%;
    padding: 8px 16px 8px 11px;
    border: 0;
    border-radius: 0;
    text-align: left;
  }
  .row:focus-visible {
    outline-offset: -2px;
  }
  .name {
    font-weight: 600;
  }
  .score {
    font-variant-numeric: tabular-nums;
  }
  .place,
  .origin,
  .excerpt {
    grid-column: 2 / -1;
    font-size: 13px;
  }
  .origin {
    display: flex;
    align-items: center;
    gap: 5px;
    color: var(--soft);
  }
  .excerpt {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--soft);
    font-style: italic;
  }
  .editor {
    display: grid;
    gap: 10px;
    padding: 4px 16px 14px 43px;
  }
  .editor.new {
    padding: 8px 16px 14px;
    justify-items: start;
    background: var(--raised);
  }
  .editor.new > :global(.picker) {
    width: 100%;
  }
  h3 {
    font-size: 14px;
    font-weight: 600;
  }
  label {
    font-size: 13px;
  }
  label textarea,
  label input {
    margin-top: 2px;
    font-size: 14px;
  }
  fieldset {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 6px;
    margin: 0;
    padding: 0;
    border: 0;
  }
  legend {
    padding: 0 0 2px;
    font-size: 13px;
    color: var(--soft);
  }
  fieldset input {
    padding: 4px 6px;
    font-variant-numeric: tabular-nums;
    appearance: textfield;
  }
  /* The arrows would hide the fourth digit. The arrow keys still work. */
  fieldset input::-webkit-inner-spin-button {
    display: none;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .removed {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 5px 16px 5px 13px;
  }
  .general {
    display: block;
    padding: 0 16px;
  }
  .general + .soft {
    padding: 8px 16px 0;
  }
</style>
