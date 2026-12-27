<script lang="ts">
  import { REVIEWER_LIMIT } from '../lib/contracts';
  import { originOf, removedFrom } from '../lib/review';
  import { whenText } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Dialog from './Dialog.svelte';

  interface Props {
    ws: Workspace;
    finishing: boolean;
  }
  let { ws, finishing = $bindable() }: Props = $props();

  const formId = $props.id();
  const findings = $derived(ws.edits.findings);
  const count = (origin: string) => findings.filter((f) => originOf(f, ws.ai) === origin).length;
  const parts = $derived(
    [
      [count('ai'), 'dari AI tanpa perubahan'],
      [count('ai_edited'), 'dari AI yang diubah'],
      [count('doctor'), 'ditambahkan dokter'],
      [removedFrom(ws.edits, ws.ai).length, 'temuan AI dihapus'],
    ].filter(([n]) => n),
  );

  const newer = $derived(ws.conflict?.current);

  async function finish(event: SubmitEvent) {
    event.preventDefault();
    if (!ws.reviewer.trim()) return;
    await ws.save('final');
    finishing = false; // a problem or a conflict is shown on its own
  }
</script>

{#if finishing}
  <Dialog title={findings.length ? 'Selesai ditinjau?' : 'Simpan sebagai foto normal?'} oncancel={() => (finishing = false)}>
    {#snippet children()}
      {#if findings.length}
        <p>{findings.length} temuan akan disimpan sebagai hasil akhir.</p>
      {:else}
        <p>Tidak ada temuan dalam daftar. Hasil akhirnya: <strong>tidak ada temuan, foto normal</strong>.</p>
      {/if}
      {#if parts.length}
        <ul>
          {#each parts as [n, text] (text)}<li>{n} {text}</li>{/each}
        </ul>
      {/if}
      {#if ws.detect === 'running'}<p>AI masih memeriksa foto ini. Temuannya belum ikut.</p>{/if}
      <form id={formId} onsubmit={finish}>
        <label>
          Nama peninjau
          <input type="text" required maxlength={REVIEWER_LIMIT} autocomplete="off" bind:value={ws.reviewer} {@attach (node) => node.focus()} />
        </label>
      </form>
      {#if ws.saved?.reviewer && ws.saved.reviewer !== ws.reviewer.trim()}
        <p class="soft">Terakhir disimpan oleh {ws.saved.reviewer}.</p>
      {/if}
      <p class="soft">Tinjauan masih bisa diubah nanti. Setiap simpanan menjadi revisi baru.</p>
    {/snippet}
    {#snippet actions()}
      <button type="button" onclick={() => (finishing = false)}>Batal</button>
      <button class="primary" form={formId} disabled={ws.saving || !ws.reviewer.trim()}>
        {findings.length ? 'Selesai ditinjau' : 'Simpan sebagai normal'}
      </button>
    {/snippet}
  </Dialog>
{/if}

{#if newer}
  <Dialog title="Ada tinjauan yang lebih baru" oncancel={() => ws.resolveConflict('later')}>
    {#snippet children()}
      <p>
        Foto ini sudah disimpan sebagai revisi {newer.revision}{newer.reviewer ? ` oleh ${newer.reviewer}` : ''}, {whenText(
          newer.saved_at,
        )}, {newer.findings.length ? `dengan ${newer.findings.length} temuan` : 'tanpa temuan'}. Perubahan Anda dimulai dari versi sebelumnya.
      </p>
      <p>Jika Anda menyimpan versi Anda, versi yang lebih baru itu tetap ada sebagai revisi {newer.revision}. Jika Anda memuatnya, perubahan Anda di layar ini hilang.</p>
    {/snippet}
    {#snippet actions()}
      <button type="button" onclick={() => ws.resolveConflict('later')}>Kembali</button>
      <button type="button" onclick={() => ws.resolveConflict('load')}>Muat versi terbaru</button>
      <button type="button" class="primary" onclick={() => ws.resolveConflict('mine')}>
        Simpan versi saya sebagai revisi {newer.revision + 1}
      </button>
    {/snippet}
  </Dialog>
{/if}

{#if ws.leaving}
  <Dialog title="Simpan perubahan dulu?" oncancel={() => ws.leaving?.('stay')}>
    {#snippet children()}
      <p>Tinjauan foto ini punya perubahan yang belum disimpan.</p>
      {#if ws.pending}<p>Kotak baru belum punya jenis temuan, jadi belum bisa disimpan.</p>{/if}
    {/snippet}
    {#snippet actions()}
      <button type="button" onclick={() => ws.leaving?.('stay')}>Batal</button>
      <button type="button" onclick={() => ws.leaving?.('discard')}>Buang perubahan</button>
      <button type="button" class="primary" disabled={ws.pending !== null} onclick={() => ws.leaving?.('save')}>Simpan draf</button>
    {/snippet}
  </Dialog>
{/if}

<style>
  .soft {
    color: var(--soft);
    font-size: 13px;
  }
  form label {
    display: grid;
    gap: 6px;
  }
  ul {
    padding-left: 18px;
    list-style: disc;
  }
</style>
