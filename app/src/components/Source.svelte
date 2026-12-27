<script lang="ts">
  import { ServiceError, type CxrClient } from '../lib/client';
  import { parseBaseUrl } from '../lib/http';
  import { SCENARIOS, type ScenarioId } from '../lib/mock';

  export type Mode = 'mock' | 'http';
  interface Props {
    mode: Mode;
    scenario: ScenarioId;
    baseUrl: string;
    client: CxrClient | null;
    /** Anything on screen came from the old source. */
    onchange: () => void;
  }
  let { mode = $bindable(), scenario = $bindable(), baseUrl = $bindable(), client, onchange }: Props = $props();

  let status = $state('');
  const valid = $derived(parseBaseUrl(baseUrl) !== null);

  function changed() {
    status = '';
    onchange();
  }

  async function test() {
    if (!client) return;
    const tested = client;
    status = 'Memeriksa';
    let result: string;
    try {
      const { models } = await tested.health(new AbortController().signal);
      result = `Terhubung. Detektor: ${models.detector}. Model bahasa: ${models.vlm}.`;
    } catch (error) {
      result = error instanceof ServiceError ? error.message : String(error);
    }
    if (tested === client) status = result;
  }
</script>

<div class={['source', { mock: mode === 'mock' }]}>
  <label>
    Sumber jawaban
    <select bind:value={mode} onchange={changed}>
      <option value="mock">Mode contoh</option>
      <option value="http">Layanan lokal</option>
    </select>
  </label>
  {#if mode === 'mock'}
    <strong>Mode contoh: jawaban dan kotak dibuat-buat. Gambar dan pertanyaan tidak dibaca.</strong>
    <label>
      Skenario
      <select bind:value={scenario} onchange={changed}>
        {#each Object.entries(SCENARIOS) as [id, { name }] (id)}
          <option value={id}>{name}</option>
        {/each}
      </select>
    </label>
  {:else}
    <label>
      Alamat
      <input type="text" spellcheck="false" bind:value={baseUrl} oninput={changed} aria-invalid={!valid} />
    </label>
    <button type="button" onclick={test} disabled={!valid}>Periksa koneksi</button>
    <span role="status">
      {valid ? status : 'Hanya http://127.0.0.1 atau http://localhost yang boleh dipakai, agar foto tidak keluar dari komputer ini.'}
    </span>
  {/if}
</div>

<style>
  .source {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 18px;
    align-items: center;
    padding: 8px 20px;
    background: var(--film);
  }
  .source.mock {
    background: var(--mock);
    color: #fff;
  }
  label {
    display: flex;
    gap: 8px;
    align-items: center;
  }
  select {
    max-width: 260px;
  }
  strong {
    font: 600 16px/1.3 var(--display);
  }
</style>
