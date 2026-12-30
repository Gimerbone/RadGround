<script lang="ts">
  import { parseBaseUrl } from '../lib/http';
  import { SHORTCUTS, versionText } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Dialog from './Dialog.svelte';

  interface Props {
    ws: Workspace;
    onclose: () => void;
    onrestart: () => void;
    onpriorities: () => void;
  }
  let { ws, onclose, onrestart, onpriorities }: Props = $props();

  let address = $state('http://127.0.0.1:');
  let token = $state('');
  let result = $state('');

  const SERVICE = { starting: 'Sedang disiapkan', ready: 'Berjalan', failed: 'Tidak berjalan' };

  async function connect(event: SubmitEvent) {
    event.preventDefault();
    try {
      await ws.useService(address, token);
      result = 'Terhubung.';
    } catch (error) {
      result = error instanceof Error ? error.message : String(error);
    }
  }
</script>

<Dialog title="Pengaturan" oncancel={onclose}>
  {#snippet children()}
    <section>
      <h3>Layanan di komputer ini</h3>
      <p>{SERVICE[ws.service.kind]}. Foto dan tinjauan tidak pernah dikirim keluar.</p>
      <dl>
        <dt>Temuan otomatis</dt>
        <dd>{ws.models.detector ? 'Tersedia' : 'Belum tersedia'}</dd>
        <dt>Tanya jawab</dt>
        <dd>{ws.models.vlm ? 'Tersedia' : 'Belum tersedia'}</dd>
      </dl>
      <button type="button" disabled={ws.service.kind === 'starting'} onclick={onrestart}>Jalankan ulang layanan</button>
    </section>

    <section>
      <h3>Urutan daftar foto</h3>
      <p>Foto diurutkan menurut prioritas temuan yang diatur dokter, lalu skor AI.</p>
      <button type="button" disabled={ws.service.kind !== 'ready'} onclick={onpriorities}>Atur prioritas</button>
    </section>

    <section>
      <h3>Mode demo</h3>
      <p>Mencoba aplikasi dengan gambar dan temuan buatan. Foto Anda sendiri tidak dipakai, dan tidak ada yang disimpan ke komputer.</p>
      <button
        type="button"
        onclick={() => {
          onclose();
          void ws.openDemo();
        }}>Buka demo</button
      >
    </section>

    <details>
      <summary>Pintasan keyboard</summary>
      <dl>
        {#each SHORTCUTS as [name, keys] (name)}
          <dt>{name}</dt>
          <dd>{keys}</dd>
        {/each}
      </dl>
    </details>

    <details>
      <summary>Untuk pengembang</summary>
      <dl class="versions">
        <dt>Penanda</dt>
        <dd>{versionText(ws.models.detector)}</dd>
        <dt>Klasifikasi</dt>
        <dd>{versionText(ws.models.classifier)}</dd>
        <dt>Bahasa</dt>
        <dd>{versionText(ws.models.vlm)}</dd>
      </dl>
      <form onsubmit={connect}>
        <p>Sambungkan ke layanan yang dijalankan sendiri. Hanya alamat di komputer ini.</p>
        <label>Alamat <input type="text" spellcheck="false" autocomplete="off" bind:value={address} /></label>
        <label>Token (CXR_TOKEN) <input type="password" autocomplete="off" bind:value={token} /></label>
        <button disabled={!parseBaseUrl(address) || !token}>Sambungkan</button>
        <p role="status">{result}</p>
      </form>
    </details>
  {/snippet}
  {#snippet actions()}
    <button type="button" class="primary" onclick={onclose}>Tutup</button>
  {/snippet}
</Dialog>

<style>
  section,
  form {
    display: grid;
    gap: 8px;
    justify-items: start;
  }
  section {
    padding-bottom: 14px;
    border-bottom: 1px solid var(--line);
  }
  h3 {
    margin: 0;
    font-size: 15px;
    font-weight: 600;
  }
  p {
    color: var(--soft);
  }
  dl {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 2px 20px;
  }
  dt {
    color: var(--soft);
  }
  details > :not(summary) {
    margin-top: 10px;
  }
  label {
    width: 100%;
  }
</style>
