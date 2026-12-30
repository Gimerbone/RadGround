<script lang="ts">
  import { isTauri } from '@tauri-apps/api/core';
  import { tick } from 'svelte';
  import AskPanel from './components/AskPanel.svelte';
  import DetailsDrawer from './components/DetailsDrawer.svelte';
  import FindingsPanel from './components/FindingsPanel.svelte';
  import Home from './components/Home.svelte';
  import CaseList from './components/CaseList.svelte';
  import Icon from './components/Icon.svelte';
  import PrioritiesDialog from './components/PrioritiesDialog.svelte';
  import ProblemNote from './components/ProblemNote.svelte';
  import ReviewDialogs from './components/ReviewDialogs.svelte';
  import SaveBar from './components/SaveBar.svelte';
  import SettingsDialog from './components/SettingsDialog.svelte';
  import ToolRail from './components/ToolRail.svelte';
  import Viewer, { type Tool } from './components/Viewer.svelte';
  import { DISCLAIMER } from './lib/contracts';
  import { CLOSE_EVENT, desktop } from './lib/desktop';
  import { disk } from './lib/disk';
  import { NEUTRAL, type Display } from './lib/display';
  import { moveBox } from './lib/edit';
  import { fromDrop, fromPicker, siftToOpen, type Found } from './lib/files';
  import { answerBoxes, PENDING_KEY, reviewBoxes } from './lib/film';
  import { KIND_TEXT } from './lib/text';
  import { Workspace } from './lib/workspace.svelte';

  const ws = new Workspace(desktop, undefined, isTauri() ? disk : null);
  void ws.connect();
  void ws.shelf.load();

  let picker: HTMLInputElement;
  let folderPicker: HTMLInputElement;
  let home = $state<ReturnType<typeof Home>>();
  let viewer = $state<ReturnType<typeof Viewer>>();
  let tool = $state<Tool>('select');
  let display = $state.raw<Display>(NEUTRAL);
  let originals = $state(false);
  let zoom = $state(100);
  let tab = $state<'findings' | 'ask'>('findings');
  let details = $state(false);
  let settings = $state(false);
  let priorities = $state(false);
  let listed = $state(true);
  let finishing = $state(false);
  let dropping = $state(false);

  const current = $derived(ws.current);
  /** On the other tab a click on a box points to it for a question. */
  const editing = $derived(tab === 'findings');
  /** An answer about boxes that the doctor pointed to needs no others. */
  const showsAnswer = $derived(!editing && ws.answer !== null && !ws.answer.about.length);
  const boxes = $derived(
    showsAnswer
      ? answerBoxes(ws.answer!.analysis, ws.edits.findings)
      : reviewBoxes(ws.edits.findings, ws.ai, ws.pending, originals && editing, (finding) => ws.boxOf(finding)),
  );
  const pointed = $derived(editing ? [] : ws.pointed.map((f) => (showsAnswer ? (f.aiId ?? f.id) : f.id)));
  const { batch } = ws;
  /** Several pictures were opened. The one on screen may still be another. */
  const showsHome = $derived(ws.home || !ws.busyWithPictures);
  const showsList = $derived(batch.active && listed && !showsHome);
  const openCase = $derived(batch.find(batch.open));
  /** Picked while the service was starting. */
  const queued = $derived(ws.queued !== null && ws.service.kind === 'starting');
  const dialogOpen = $derived(settings || priorities || finishing || ws.conflict !== null || ws.leaving !== null);

  // Every new picture starts fresh: nothing private stays open, no odd contrast is left over.
  $effect(() => {
    void current;
    tool = 'select';
    display = NEUTRAL;
    originals = details = finishing = false;
    tab = 'findings';
  });

  $effect(() => ws.reportUnsaved(ws.dirty));

  const restart = () => void ws.connect(true);

  async function chooseFiles() {
    if (!ws.shelf.hasDialogs) return picker.click();
    const found = await ws.shelf.chooseFiles();
    if (found) openAll(found);
  }

  /** Its files are shown first. The doctor opens one, or all of them. */
  async function chooseFolder() {
    if (!ws.shelf.hasDialogs) return folderPicker.click();
    if (await ws.shelf.chooseFolder()) ws.home = true;
  }

  /** The browser's dialogs, for the page without its window. */
  function onpick(event: Event & { currentTarget: HTMLInputElement }) {
    const { currentTarget: input } = event;
    const files = fromPicker(input.files ?? []);
    input.value = ''; // so the same file can be picked again
    if (!files.length) return;
    if (input === picker) return openAll(siftToOpen(files));
    ws.home = true;
    void ws.shelf.showFolder(files);
  }

  function openAll(found: Found | Promise<Found>) {
    listed = true;
    void ws.openFiles(found);
  }

  async function searchFiles() {
    ws.home = true;
    await tick();
    home?.focusSearch();
  }

  /** From the case that is on its way, so that pressing the key twice goes two further. */
  const neighbour = (by: -1 | 1) => batch.neighbour(by, ws.openingCase ?? batch.open);
  const step = (by: -1 | 1) => void ws.openCase(neighbour(by));

  function startDrawing() {
    tab = 'findings';
    tool = tool === 'draw' ? 'select' : 'draw';
  }

  async function askAbout(finding: { id: string }) {
    if (!ws.about.includes(finding.id)) ws.point(finding.id);
    tab = 'ask';
    await tick();
    document.getElementById('question')?.focus();
  }

  function placePending(box: typeof ws.pending) {
    ws.select(null);
    ws.pending = box;
    tab = 'findings';
    tool = 'select';
  }

  function escape() {
    if (details) details = false;
    else if (ws.pending) ws.pending = null;
    else if (tool !== 'select') tool = 'select';
    else if (!editing) ws.about = [];
    else ws.select(null);
  }

  function arrow(dx: number, dy: number, far: boolean) {
    const finding = editing ? ws.selectedFinding : undefined;
    if (!finding || !viewer || !current) return viewer?.panBy(-dx * 60, -dy * 60);
    const step = viewer.nudgeStep() * (far ? 10 : 1);
    ws.change(finding.id, { box: moveBox(finding.box, dx * step, dy * step, current.study) }, 'nudge');
  }

  const PLAIN_KEYS: Record<string, () => void> = {
    v: () => (tool = 'select'),
    n: startDrawing,
    h: () => (tool = 'pan'),
    w: () => (tool = tool === 'window' ? 'select' : 'window'),
    x: () => (display = { ...display, invert: !display.invert }),
    a: () => ws.ai && editing && (originals = !originals),
    i: () => (details = !details),
    f: () => viewer?.fit(),
    '1': () => viewer?.actualSize(),
    '+': () => viewer?.zoomBy(1.25),
    '=': () => viewer?.zoomBy(1.25),
    '-': () => viewer?.zoomBy(0.8),
    delete: () => ws.selected && editing && ws.remove(ws.selected),
    l: () => batch.active && (listed = !listed),
    escape,
  };
  const ARROWS: Record<string, [number, number]> = { arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1] };

  function onkeydown(event: KeyboardEvent) {
    const key = event.key.toLowerCase();
    if (event.ctrlKey && !event.altKey) {
      if (dialogOpen && !['o', 's', 'f'].includes(key)) return;
      const typing = isTextField(event.target);
      const redo = key === 'y' || (key === 'z' && event.shiftKey);
      if (key === 'o') dialogOpen || void (event.shiftKey ? chooseFolder() : chooseFiles());
      else if (key === 'f') dialogOpen || void searchFiles();
      else if (key === 's') dialogOpen || showsHome || saveDraft();
      else if ((key === 'z' || key === 'y') && !typing && current && editing && !showsHome) redo ? ws.redo() : ws.undo();
      else return;
      event.preventDefault();
      return;
    }
    if (event.altKey || event.metaKey || dialogOpen || !ws.busyWithPictures) return;
    if (showsHome) {
      // Nothing that changes the picture, which is out of sight.
      if (key === 'escape') ws.home = false;
      return;
    }
    if (isTextField(event.target)) {
      if (key === 'escape') (event.target as HTMLElement).blur();
      return;
    }
    const pages = { pageup: -1, pagedown: 1 }[key] as -1 | 1 | undefined;
    if (pages) {
      if (!batch.active || (event.target as Element).closest('.drawer')) return;
      event.preventDefault();
      return step(pages);
    }
    if (!current && key !== 'l') return;
    // Sliders, tabs and lists use the arrow keys themselves.
    const ownsArrows = (event.target as Element).closest('input, [role=tablist], .drawer, .cases');
    const direction = ARROWS[key];
    if (direction ? ownsArrows : !PLAIN_KEYS[key]) return;
    event.preventDefault();
    if (direction) arrow(...direction, event.shiftKey);
    else PLAIN_KEYS[key]!();
  }

  function saveDraft() {
    if (current && !(ws.saved && !ws.dirty)) void ws.save('draft');
  }

  const isTextField = (target: EventTarget | null) =>
    target instanceof HTMLTextAreaElement || (target instanceof HTMLInputElement && !['range', 'checkbox'].includes(target.type));

  function ondragover(event: DragEvent) {
    event.preventDefault();
    dropping = !dialogOpen && (event.dataTransfer?.types.includes('Files') ?? false);
  }

  function ondrop(event: DragEvent) {
    event.preventDefault(); // otherwise the window would navigate to the dropped file
    dropping = false;
    if (event.dataTransfer?.files.length && !dialogOpen) openAll(fromDrop(event.dataTransfer).then(siftToOpen));
  }

  // For a reload. Closing the window is handled with main.rs, see CLOSE_EVENT.
  function onbeforeunload(event: BeforeUnloadEvent) {
    if (ws.dirty) event.preventDefault();
  }

  function listenForClose() {
    const close = () => void ws.closeWindow();
    window.addEventListener(CLOSE_EVENT, close);
    return () => window.removeEventListener(CLOSE_EVENT, close);
  }

  function switchTab(event: KeyboardEvent) {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    tab = tab === 'findings' ? 'ask' : 'findings';
    document.getElementById(`tab-${tab}`)?.focus();
  }
</script>

<svelte:window
  {onkeydown}
  {ondrop}
  {ondragover}
  ondragleave={(event) => event.relatedTarget === null && (dropping = false)}
  {onbeforeunload}
/>
<svelte:document
  oncontextmenu={(event) => {
    // The browser menu offers "reload", which would drop the open picture.
    if (!isTextField(event.target) && !window.getSelection()?.toString()) event.preventDefault();
  }}
/>

<div class="app" {@attach listenForClose}>
  <input class="sr" type="file" accept=".dcm,.dicom,.png,.jpg,.jpeg,application/dicom" bind:this={picker} multiple onchange={onpick} tabindex="-1" aria-hidden="true" />
  <input class="sr folder" type="file" webkitdirectory bind:this={folderPicker} onchange={onpick} tabindex="-1" aria-hidden="true" />

  <header>
    <button
      type="button"
      class="icon plain"
      aria-label="Beranda"
      aria-pressed={showsHome}
      disabled={!ws.busyWithPictures}
      onclick={() => (ws.home = !ws.home)}
      data-tip="Beranda"
      data-key=""
      data-side="below-start"
    >
      <Icon name="home" />
    </button>
    {#if !showsHome}
      <button type="button" class="plain" onclick={chooseFiles} data-tip="Buka berkas" data-key="Ctrl O" data-side="below-start">
        <Icon name="open" /> Buka
      </button>
      <button
        type="button"
        class="icon plain"
        aria-label="Buka folder"
        onclick={chooseFolder}
        data-tip="Buka folder"
        data-key="Ctrl Shift O"
        data-side="below-start"
      >
        <Icon name="folder" />
      </button>
    {/if}
    {#if showsHome && ws.busyWithPictures}
      <button type="button" onclick={() => (ws.home = false)} data-tip="Kembali" data-key="Esc" data-side="below-start">
        <Icon name="previous" /> {current ? 'Kembali ke foto' : 'Kembali ke daftar'}
      </button>
    {/if}
    {#if batch.active && !showsHome}
      <button
        type="button"
        class="plain"
        aria-pressed={listed}
        onclick={() => (listed = !listed)}
        data-tip="Daftar foto"
        data-key="L"
        data-side="below-start"
      >
        <Icon name="list" /> Daftar
      </button>
      <button
        type="button"
        class="icon plain"
        aria-label="Foto sebelumnya"
        disabled={batch.open === null || neighbour(-1) === null}
        onclick={() => step(-1)}
        data-tip="Foto sebelumnya"
        data-key="Page Up"
        data-side="below-start"
      >
        <Icon name="previous" />
      </button>
      <button
        type="button"
        class="icon plain"
        aria-label="Foto berikutnya"
        disabled={neighbour(1) === null}
        onclick={() => step(1)}
        data-tip="Foto berikutnya"
        data-key="Page Down"
        data-side="below-start"
      >
        <Icon name="next" />
      </button>
    {/if}
    {#if current && !showsHome}
      <!-- Not the file name: it often holds the patient's name. It is in the details. -->
      <p>
        {#if ws.demo}<strong class="demo">Demo: gambar dan temuan buatan</strong>{:else}
          {#if batch.open !== null}<strong>Foto {batch.open} dari {batch.cases.length},</strong>{:else}Foto{/if} {KIND_TEXT[current.study.kind]}, {current.study.width} x {current.study.height}
        {/if}
      </p>
    {/if}
    <span class="space"></span>
    {#if current && ws.service.kind === 'starting'}
      <span role="status" class="soft">Menyiapkan layanan</span>
    {:else if current && ws.service.kind === 'failed'}
      <span role="alert" class="stopped" title={ws.service.message}><Icon name="warn" size={16} /> Layanan tidak berjalan</span>
      <button type="button" onclick={restart}>Coba lagi</button>
    {/if}
    {#if current && !showsHome}
      <button
        type="button"
        class="plain"
        aria-pressed={details}
        onclick={() => (details = !details)}
        data-tip="Rincian berkas"
        data-key="I"
        data-side="below"
      >
        <Icon name="info" /> Rincian
      </button>
    {/if}
    <button type="button" class="icon plain" aria-label="Pengaturan" onclick={() => (settings = true)} data-tip="Pengaturan" data-key="" data-side="below">
      <Icon name="settings" />
    </button>
  </header>

  {#snippet notes()}
    {#if ws.problem}
      <div class="over"><ProblemNote problem={ws.problem} onrestart={restart} onclose={() => (ws.problem = null)} /></div>
    {/if}
    {#if dropping}<div class="drop">Lepaskan untuk membuka</div>{/if}
  {/snippet}

  <main>
    {#if showsHome}
      <div class="start">
        <Home bind:this={home} {ws} onfiles={chooseFiles} onfolder={chooseFolder} onrestart={restart} />
        {@render notes()}
      </div>
    {:else}
      {#if showsList}<CaseList {ws} onpriorities={() => (priorities = true)} onrestart={restart} />{/if}
      {#if current}
        <ToolRail
          {tool}
          disabled={false}
          editable={editing}
          canUndo={ws.history.past.length > 0 && editing}
          canRedo={ws.history.future.length > 0 && editing}
          invert={display.invert}
          originals={originals && editing}
          hasAi={ws.ai !== null && editing}
          ontool={(next) => (next === 'draw' ? startDrawing() : (tool = next))}
          onundo={ws.undo}
          onredo={ws.redo}
          onzoom={(factor) => viewer?.zoomBy(factor)}
          onfit={() => viewer?.fit()}
          onactual={() => viewer?.actualSize()}
          oninvert={() => (display = { ...display, invert: !display.invert })}
          onoriginals={() => (originals = !originals)}
        />
      {/if}

      <div class="film">
        {#if current}
          {#key current.url}
            <Viewer
              bind:this={viewer}
              image={{ url: current.url, width: current.study.width, height: current.study.height }}
              midline={ws.midline}
              {boxes}
              editable={editing}
              selected={!editing ? null : ws.pending ? PENDING_KEY : ws.selected}
              {pointed}
              bind:hovered={ws.hovered}
              {tool}
              bind:display
              bind:zoom
              onselect={(key) => key !== PENDING_KEY && ws.select(key)}
              onpoint={ws.point}
              onpreview={(preview) => (ws.preview = preview?.id === PENDING_KEY ? null : preview)}
              onchange={(key, box) => (key === PENDING_KEY ? (ws.pending = box) : ws.change(key, { box }))}
              ondraw={placePending}
            />
          {/key}
        {:else}
          <div class="empty">
            {#if ws.opening || queued}
              <h1>Membuka foto</h1>
              <p>{queued ? 'Menunggu layanan siap.' : 'Membaca berkas.'}</p>
              <progress aria-label="Membuka foto"></progress>
            {:else if ws.service.kind === 'starting'}
              <h1>Menyiapkan layanan</h1>
              <p>Biasanya beberapa detik. Layanan ini berjalan di komputer Anda saja.</p>
              <progress aria-label="Menyiapkan layanan"></progress>
            {:else if ws.service.kind === 'failed'}
              <h1>Layanan tidak berjalan</h1>
              <p role="alert">{ws.service.message}</p>
              <button type="button" class="primary" onclick={restart}>Coba lagi</button>
              {#if ws.service.detail}<details><summary>Rincian teknis</summary><pre>{ws.service.detail}</pre></details>{/if}
            {:else if openCase}
              <h1>Foto {openCase.number} perlu dicek manual</h1>
              <p role="alert">{openCase.problem}</p>
              <button type="button" onclick={() => ws.openCase(openCase.number)}>Coba buka lagi</button>
            {:else}
              <h1>{batch.cases.length} foto siap ditinjau</h1>
              <p>
                Pilih foto dari daftar.
                {#if batch.hasDetector && batch.run === 'done'}AI sudah memeriksa semuanya.
                {:else if batch.hasDetector}AI memeriksa satu per satu di latar belakang, dan foto yang Anda buka selalu didahulukan.{/if}
              </p>
              <button type="button" class="primary" onclick={() => step(1)}>Buka foto teratas</button>
            {/if}
          </div>
        {/if}
        {#if current && (ws.opening || queued)}<p class="busy" role="status">Membuka foto</p>{/if}
        {@render notes()}
      </div>

      {#if current}
        <div class="panel">
          <div class="tabs" role="tablist" tabindex="-1" onkeydown={switchTab}>
            {#each [['findings', 'Temuan'], ['ask', 'Tanya jawab']] as const as [id, name] (id)}
              <button
                type="button"
                role="tab"
                id="tab-{id}"
                aria-selected={tab === id}
                aria-controls="panel"
                tabindex={tab === id ? 0 : -1}
                onclick={() => (tab = id)}>{name}</button
              >
            {/each}
          </div>
          <div class="content" id="panel" role="tabpanel" aria-labelledby="tab-{tab}">
            {#if tab === 'findings'}
              <FindingsPanel
                {ws}
                drawing={tool === 'draw'}
                onadd={startDrawing}
                onaddmiddle={() => viewer && placePending(viewer.middleBox())}
                onreveal={(box) => viewer?.reveal(box)}
                onask={(finding) => void askAbout(finding)}
                onrestart={restart}
              />
            {:else}
              <AskPanel {ws} onrestart={restart} />
            {/if}
          </div>
          <SaveBar {ws} onfinish={() => (finishing = true)} onrestart={restart} />
        </div>
      {/if}

      {#if details && current}
        <DetailsDrawer {current} onclose={() => (details = false)} />
      {/if}
    {/if}
  </main>

  <footer>
    <span>{DISCLAIMER}</span>
    {#if current && !showsHome}
      {#if showsAnswer && ws.changedAi}<span>Kotak pada foto: temuan asli AI, tanpa perubahan Anda</span>{/if}
      <span class="zoom">Zum {zoom}%</span>
    {/if}
  </footer>
</div>

{#if settings}
  <SettingsDialog
    {ws}
    onclose={() => (settings = false)}
    onrestart={restart}
    onpriorities={() => {
      settings = false;
      priorities = true;
    }}
  />
{/if}
{#if priorities}
  <PrioritiesDialog
    book={ws.priorities}
    onclose={() => (priorities = false)}
    onsaved={() => {
      priorities = false;
      batch.updateOrder(); // this is what the doctor just asked for
    }}
  />
{/if}
<ReviewDialogs {ws} bind:finishing />

<style>
  .app {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr) auto;
    height: 100%;
  }
  header {
    display: flex;
    align-items: center;
    gap: 8px;
    height: 44px;
    padding: 0 8px;
    border-bottom: 1px solid var(--line);
  }
  header p {
    padding-left: 10px;
    border-left: 1px solid var(--line);
    color: var(--soft);
    white-space: nowrap;
  }
  .space {
    flex: 1;
  }
  .soft {
    color: var(--soft);
  }
  header [aria-pressed='true'],
  header [aria-pressed='true']:hover:not(:disabled) {
    background: var(--accent);
    color: var(--on-accent);
  }
  .stopped {
    display: flex;
    align-items: center;
    gap: 6px;
    color: var(--warn);
  }
  .demo {
    padding: 3px 10px;
    border: 2px dashed var(--warn);
    color: var(--warn);
    font-weight: 600;
  }
  main {
    position: relative;
    display: grid;
    grid-template-columns: [cases] auto [tools] auto [film] minmax(0, 1fr) [panel] auto;
    min-height: 0;
  }
  main > :global(.rail) {
    grid-column: tools;
  }
  .start {
    grid-column: 1 / -1;
    position: relative;
    min-height: 0;
  }
  .film {
    grid-column: film;
    position: relative;
    min-width: 0;
    background: var(--film);
  }
  .panel {
    grid-column: panel;
    display: flex;
    flex-direction: column;
    width: var(--panel);
    min-height: 0;
    border-left: 1px solid var(--line);
  }
  .tabs {
    display: grid;
    grid-template-columns: 1fr 1fr;
    border-bottom: 1px solid var(--line);
  }
  .tabs button {
    height: 38px;
    border: 0;
    border-bottom: 3px solid transparent;
    border-radius: 0;
    color: var(--soft);
  }
  .tabs button:focus-visible {
    outline-offset: -3px;
  }
  .tabs [aria-selected='true'] {
    border-bottom-color: var(--accent);
    color: var(--text);
    font-weight: 600;
  }
  .content {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
  }
  .empty {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    justify-content: center;
    max-width: 620px;
    margin: 0 auto;
    padding: 24px;
  }
  h1 {
    font: 600 34px/1.2 var(--mark);
  }
  .empty p {
    max-width: 52ch;
    margin: 10px 0 20px;
    color: var(--soft);
    font-size: 16px;
  }
  .empty progress {
    max-width: 320px;
  }
  .empty details {
    width: 100%;
    margin-top: 18px;
  }
  pre {
    max-height: 200px;
    overflow: auto;
    font: 12px/1.4 Consolas, monospace;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    user-select: text;
  }
  .busy {
    position: absolute;
    top: 12px;
    left: 50%;
    transform: translateX(-50%);
    padding: 4px 12px;
    background: var(--chrome);
  }
  .over {
    position: absolute;
    z-index: 5;
    left: 50%;
    bottom: 16px;
    width: min(460px, calc(100% - 32px));
    transform: translateX(-50%);
  }
  .drop {
    position: absolute;
    z-index: 10;
    inset: 0;
    display: grid;
    place-items: center;
    border: 3px dashed var(--accent);
    background: rgb(0 0 0 / 0.75);
    font: 600 26px var(--mark);
    pointer-events: none;
  }
  footer {
    display: flex;
    gap: 24px;
    justify-content: space-between;
    padding: 3px 12px 4px;
    border-top: 1px solid var(--line);
    color: var(--soft);
    font-size: 12.5px;
  }
  .zoom {
    font-variant-numeric: tabular-nums;
  }
</style>
