<script lang="ts">
  import { untrack } from 'svelte';
  import Result from './components/Result.svelte';
  import Source, { type Mode } from './components/Source.svelte';
  import Viewer from './components/Viewer.svelte';
  import { ServiceError, type CxrClient } from './lib/client';
  import { DISCLAIMER, type Analysis } from './lib/contracts';
  import type { Box } from './lib/geometry';
  import { createHttpClient, DEFAULT_BASE_URL, parseBaseUrl } from './lib/http';
  import { imageKind } from './lib/imageFile';
  import { createMockClient, type ScenarioId } from './lib/mock';
  import { EXAMPLE_QUESTIONS } from './lib/text';

  interface OpenImage {
    file: Blob;
    name: string;
    url: string;
    width: number;
    height: number;
  }
  interface Problem {
    message: string;
    detail?: string;
  }

  let mode = $state<Mode>('mock');
  let scenario = $state<ScenarioId>('agree');
  let baseUrl = $state(DEFAULT_BASE_URL);
  const client = $derived<CxrClient | null>(
    mode === 'mock' ? createMockClient(() => scenario) : parseBaseUrl(baseUrl) ? createHttpClient(baseUrl) : null,
  );

  let image = $state.raw<OpenImage | null>(null);
  let question = $state('');
  let result = $state.raw<{ analysis: Analysis; question: string } | null>(null);
  let problem = $state.raw<Problem | null>(null);
  let busy = $state<'opening' | 'analyzing' | null>(null);
  let active = $state<string | null>(null);
  let showOthers = $state(true);
  let dropping = $state(false);
  let picker: HTMLInputElement;
  let viewer = $state<ReturnType<typeof Viewer>>();

  // One job at a time. Starting another, or cancelling, makes the old one unable to write.
  let job: AbortController | null = null;

  function stop() {
    job?.abort();
    job = null;
    busy = null;
  }

  function clearResult() {
    stop();
    result = null;
    problem = null;
    active = null;
  }

  async function run(kind: 'opening' | 'analyzing', work: (signal: AbortSignal) => Promise<() => void>) {
    clearResult();
    const own = new AbortController();
    job = own;
    busy = kind;
    try {
      const commit = await work(own.signal);
      if (job === own) commit();
    } catch (error) {
      if (job === own) {
        problem =
          error instanceof ServiceError
            ? { message: error.message, detail: error.detail }
            : { message: 'Terjadi kesalahan yang tidak dikenal.', detail: String(error) };
      }
    } finally {
      if (job === own) stop();
    }
  }

  function openFile(file: File) {
    return run('opening', async (signal) => {
      const kind = await imageKind(file);
      if (!kind) return () => (problem = { message: 'Berkas ini bukan PNG, JPEG, atau DICOM. Pilih berkas lain.' });
      if (kind === 'dicom' && !client) return () => (problem = { message: 'Isi alamat layanan lokal yang benar untuk membuka DICOM.' });
      const url = URL.createObjectURL(kind === 'dicom' ? await client!.render(file, signal) : file);
      const loaded = new Image();
      loaded.src = url;
      try {
        await loaded.decode();
      } catch {
        URL.revokeObjectURL(url);
        return () => (problem = { message: 'Gambar tidak dapat dibaca. Berkas mungkin rusak.' });
      }
      if (signal.aborted) URL.revokeObjectURL(url);
      return () => {
        if (image) URL.revokeObjectURL(image.url);
        image = { file, name: file.name, url, width: loaded.naturalWidth, height: loaded.naturalHeight };
      };
    });
  }

  function ask(event: SubmitEvent) {
    event.preventDefault();
    const asked = question.trim();
    if (!image || !client || !asked) return;
    const { file, width, height } = image;
    const service = client;
    void run('analyzing', async (signal) => {
      const analysis = await service.analyze({ image: file, question: asked, width, height }, signal);
      return () => (result = { analysis, question: asked });
    });
  }

  function onpick() {
    const file = picker.files?.[0];
    picker.value = ''; // so the same file can be picked again
    if (file) void openFile(file);
  }

  function ondrop(event: DragEvent) {
    event.preventDefault(); // otherwise the window would navigate to the dropped file
    dropping = false;
    const file = event.dataTransfer?.files[0];
    if (file) void openFile(file);
  }

  function ondragover(event: DragEvent) {
    event.preventDefault();
    dropping = event.dataTransfer?.types.includes('Files') ?? false;
  }

  $effect(() => () => untrack(() => image && URL.revokeObjectURL(image.url)));
</script>

<svelte:window {ondrop} {ondragover} ondragleave={(e) => e.relatedTarget === null && (dropping = false)} />

<input class="hidden" type="file" accept=".png,.jpg,.jpeg,.dcm,.dicom" bind:this={picker} onchange={onpick} tabindex="-1" aria-hidden="true" />

<Source bind:mode bind:scenario bind:baseUrl {client} onchange={clearResult} />

<main>
  <div class="film">
    {#if image}
      {#key image.url}
        <Viewer bind:this={viewer} {image} analysis={result?.analysis ?? null} {showOthers} bind:active mock={mode === 'mock'} />
      {/key}
    {:else}
      <div class="empty">
        <h1>Buka foto rontgen dada</h1>
        <p>Foto harus tampak depan (PA atau AP). Letakkan berkas PNG atau JPEG di sini, atau pilih dari komputer.</p>
        <button type="button" class="primary" onclick={() => picker.click()}>Pilih gambar</button>
      </div>
    {/if}
    {#if dropping}<div class="drop">Lepaskan untuk membuka</div>{/if}
  </div>

  <aside>
    {#if image}
      <div class="file">
        <span title={image.name}>{image.name}</span>
        <button type="button" onclick={() => picker.click()}>Ganti gambar</button>
      </div>
    {/if}

    <form onsubmit={ask}>
      <label for="question">Pertanyaan</label>
      <textarea
        id="question"
        rows="2"
        maxlength="500"
        placeholder="Tulis pertanyaan tentang foto ini"
        bind:value={question}
        onkeydown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
            e.preventDefault();
            e.currentTarget.form?.requestSubmit();
          }
        }}
      ></textarea>
      <div class="examples">
        {#each EXAMPLE_QUESTIONS as example (example)}
          <button type="button" onclick={() => (question = example)}>{example}</button>
        {/each}
      </div>
      <button class="primary" disabled={!image || !client || !question.trim() || busy !== null}>Tanyakan</button>
      {#if !image}<span class="hint">Buka gambar dulu.</span>{/if}
    </form>

    {#if busy}
      <div class="busy" role="status">
        <span>{busy === 'opening' ? 'Membuka gambar' : 'Memeriksa foto dan menyusun jawaban'}</span>
        <progress></progress>
        <button type="button" onclick={stop}>Batalkan</button>
      </div>
    {/if}

    {#if problem}
      <div class="problem" role="alert">
        <p>{problem.message}</p>
        {#if problem.detail}<details><summary>Rincian teknis</summary>{problem.detail}</details>{/if}
      </div>
    {/if}

    {#if result}
      <!-- The flag and the answer must be in sight without scrolling. -->
      <div {@attach (node) => node.scrollIntoView()}>
        <Result
          analysis={result.analysis}
          question={result.question}
          mock={mode === 'mock'}
          bind:active
          bind:showOthers
          onfocus={(finding) => viewer?.focus(finding.box_xyxy_px as Box)}
        />
      </div>
    {/if}
  </aside>
</main>

<footer>{DISCLAIMER}</footer>

<style>
  main {
    display: grid;
    grid-template-columns: minmax(0, 1fr) clamp(320px, 32vw, 440px);
    min-height: 0;
  }
  .film {
    position: relative;
    background: #000;
    color: #fff;
    min-height: 0;
  }
  .empty {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: flex-start;
    padding: 0 max(24px, 12%);
  }
  .empty h1 {
    margin: 0;
    font: 600 clamp(30px, 4vw, 48px)/1.1 var(--display);
  }
  .empty p {
    max-width: 46ch;
    margin: 14px 0 22px;
    font-size: 17px;
  }
  .drop {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    background: rgb(0 0 0 / 0.75);
    border: 4px solid var(--cited);
    font: 600 30px var(--display);
    pointer-events: none;
  }
  aside {
    overflow-y: auto;
    min-height: 0;
  }
  .file {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding: 12px 20px 0;
  }
  .file span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .file button {
    flex: none;
  }
  form {
    padding: 16px 20px 18px;
  }
  form label {
    font: 600 18px var(--display);
  }
  textarea {
    display: block;
    width: 100%;
    margin: 6px 0 8px;
    resize: vertical;
  }
  .examples {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-bottom: 14px;
  }
  .examples button {
    font-size: 14px;
    padding: 3px 8px;
  }
  .hint {
    margin-left: 10px;
    color: var(--ink-soft);
  }
  .busy,
  .problem {
    padding: 14px 20px;
    border-top: 1px solid var(--edge);
  }
  .busy progress {
    display: block;
    width: 100%;
    margin: 8px 0 10px;
    accent-color: var(--ink);
  }
  .problem {
    background: #fff;
    border-left: 8px solid var(--error);
  }
  .problem p {
    margin: 0;
  }
  .problem details {
    margin-top: 8px;
    font-size: 14px;
    overflow-wrap: anywhere;
  }
  footer {
    padding: 8px 20px;
    background: var(--ink);
    color: #fff;
    font: 600 16px/1.3 var(--display);
  }
  .hidden {
    display: none;
  }
  @media (max-width: 760px) {
    main {
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: 48vh minmax(0, 1fr);
    }
  }
</style>
