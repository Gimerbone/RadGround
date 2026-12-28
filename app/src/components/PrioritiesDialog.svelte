<script lang="ts">
  import { untrack } from 'svelte';
  import { FINDINGS, LEVELS, REVIEWER_LIMIT, type Label, type Level, type Levels, type Priorities } from '../lib/contracts';
  import { LEVEL_TEXT, whenText } from '../lib/text';
  import type { PriorityBook } from '../lib/priorities.svelte';
  import Dialog from './Dialog.svelte';

  interface Props {
    book: PriorityBook;
    onclose: () => void;
    onsaved: () => void;
  }
  let { book, onclose, onsaved }: Props = $props();

  const formId = $props.id();
  let levels = $state<Levels>({});
  let name = $state('');
  let loading = $state(true);

  // Read again each time: another window may have changed them.
  $effect(() => {
    void untrack(book.load).then(() => {
      levels = { ...book.levels };
      loading = false;
    });
  });

  function set(label: Label, level: Level | undefined) {
    if (level) levels[label] = level;
    else delete levels[label];
  }

  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (name.trim() && (await book.save({ ...levels }, name))) onsaved();
  }

  async function keepMine({ revision }: Priorities) {
    if (await book.save({ ...levels }, name, revision)) onsaved();
  }

  function takeNewer(newer: Priorities) {
    book.accept(newer);
    levels = { ...newer.levels };
  }
</script>

<Dialog title="Prioritas untuk urutan daftar" oncancel={onclose}>
  {#snippet children()}
    <p>
      Tentukan temuan mana yang ingin Anda baca lebih dulu. Aplikasi tidak mengisi apa pun sendiri. Temuan yang belum diatur ditempatkan di antara
      Sedang dan Rendah.
    </p>
    {#if loading}
      <progress aria-label="Membaca prioritas"></progress>
    {:else if book.state === 'failed'}
      <p class="problem" role="alert">Prioritas tidak dapat dibaca. {book.problem}</p>
    {:else}
      {#if book.stored.saved_at}
        <p class="soft">Terakhir diatur oleh {book.stored.set_by}, {whenText(book.stored.saved_at)}.</p>
      {/if}
      <form id={formId} onsubmit={save}>
        <div class="table">
          {#each FINDINGS as label (label)}
            <fieldset>
              <legend>{label}</legend>
              {#each [...LEVELS, undefined] as level (level)}
                <label class={{ on: levels[label] === level }}>
                  <input type="radio" class="sr" name="{formId}-{label}" checked={levels[label] === level} onchange={() => set(label, level)} />
                  {level ? LEVEL_TEXT[level] : 'Belum diatur'}
                </label>
              {/each}
            </fieldset>
          {/each}
        </div>
        <label class="name">
          Nama dokter yang menentukan
          <input type="text" required maxlength={REVIEWER_LIMIT} autocomplete="off" bind:value={name} />
        </label>
      </form>
      {#if book.conflict}
        {const newer = $derived(book.conflict)}
        <div class="problem" role="alert" {@attach (node) => node.scrollIntoView({ block: 'nearest' })}>
          <p>
            {newer.set_by || 'Dokter lain'} baru saja menyimpan prioritas lain{newer.saved_at ? `, ${whenText(newer.saved_at)}` : ''}. Pilih yang dipakai.
          </p>
          <button type="button" onclick={() => takeNewer(newer)}>Muat yang terbaru</button>
          <button type="button" onclick={() => keepMine(newer)}>Pakai pilihan saya</button>
        </div>
      {:else if book.problem}
        <p class="problem" role="alert" {@attach (node) => node.scrollIntoView({ block: 'nearest' })}>{book.problem}</p>
      {/if}
    {/if}
  {/snippet}
  {#snippet actions()}
    <button type="button" onclick={onclose}>Batal</button>
    <button class="primary" form={formId} disabled={loading || book.state !== 'ready' || book.saving || book.conflict !== null || !name.trim()}>Simpan prioritas</button>
  {/snippet}
</Dialog>

<style>
  .soft {
    color: var(--soft);
    font-size: 13px;
  }
  form {
    display: grid;
    gap: 14px;
  }
  .table {
    border-top: 1px solid var(--line);
  }
  fieldset {
    display: flex;
    align-items: center;
    margin: 0;
    padding: 1px 0;
    border: 0;
    border-bottom: 1px solid var(--line);
  }
  /* A legend does not take part in the row unless it floats. */
  legend {
    float: left;
    flex: 1;
    padding: 0;
  }
  fieldset label {
    position: relative;
    width: 62px;
    padding: 2px 0;
    border-radius: 4px;
    text-align: center;
    color: var(--soft);
    font-size: 13px;
    cursor: pointer;
  }
  fieldset label:hover {
    background: var(--raised);
  }
  fieldset label.on {
    background: var(--accent);
    color: var(--on-accent);
    font-weight: 600;
  }
  /* "Not set" is the absence of a choice, so it does not look like one. */
  fieldset label.on:last-child {
    background: var(--raised);
    color: var(--text);
    font-weight: 400;
  }
  fieldset label:last-child {
    width: 94px;
  }
  fieldset label:has(:focus-visible) {
    outline: 2px solid var(--text);
    outline-offset: 1px;
  }
  .name {
    display: grid;
    gap: 6px;
  }
  .problem {
    padding: 10px 12px;
    border-left: 3px solid var(--warn);
    background: var(--raised);
  }
  .problem button {
    margin-top: 8px;
  }
</style>
