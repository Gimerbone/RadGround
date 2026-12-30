<script lang="ts">
  import brand from '../assets/radground.webp';
  import type { Recent } from '../lib/disk';
  import { matcher, type Source } from '../lib/files';
  import { dateText } from '../lib/text';
  import type { Workspace } from '../lib/workspace.svelte';
  import Icon from './Icon.svelte';

  interface Props {
    ws: Workspace;
    onfiles: () => void;
    onfolder: () => void;
    onrestart: () => void;
  }
  let { ws, onfiles, onfolder, onrestart }: Props = $props();

  /** So many rows at first, and with each "show more". */
  const PAGE = 300;

  let query = $state('');
  let search: HTMLInputElement;
  let limit = $state(PAGE);

  const shelf = $derived(ws.shelf);
  const fits = $derived(matcher(query));
  const searching = $derived(query.trim() !== '');
  const recent = $derived(shelf.recent.filter((r) => fits(`${r.place} ${r.source.path}`)));
  const listing = $derived(shelf.folder?.listing ?? null);
  const files = $derived(listing?.kept.filter((s) => fits(s.path)) ?? []);
  const shown = $derived(files.slice(0, limit));
  const folderName = $derived(shelf.folder?.name.split(/[\\/]/).findLast(Boolean) ?? '');

  // A new folder or another search starts at the top again.
  $effect(() => {
    void [query, shelf.folder?.name];
    limit = PAGE;
  });

  export function focusSearch() {
    search.focus();
    search.select();
  }

  const open = (source: Source) => void ws.openFile(source);
  const openAll = () => void ws.openFiles({ kept: files, skipped: searching ? 0 : (listing?.skipped ?? 0) });

  /** The end of a path says the most. The whole one is in the title. */
  const shortPlace = (path: string) => {
    const parts = path.split(/[\\/]/).filter(Boolean);
    return parts.length > 3 ? `…\\${parts.slice(-2).join('\\')}` : path;
  };
  const below = (source: Source) => source.path.slice(0, -source.name.length).replace(/[\\/]$/, '');

  function onsearchkey(event: KeyboardEvent) {
    if (event.key === 'Escape' && query) query = '';
    else if (event.key === 'ArrowDown') document.querySelector<HTMLElement>('.home [data-row]')?.focus();
    else return;
    event.preventDefault();
    event.stopPropagation();
  }

  /** One tab stop per list. The arrow keys move inside it, Enter opens. */
  function onlistkey(event: KeyboardEvent & { currentTarget: HTMLElement }) {
    const all = [...event.currentTarget.querySelectorAll<HTMLElement>('[data-row]')];
    const at = all.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[event.key];
    if (to === undefined || at < 0) return;
    event.preventDefault();
    if (to < 0) search.focus();
    else all[Math.min(to, all.length - 1)]!.focus();
  }

  function forget(r: Recent) {
    shelf.forget(r);
    search.focus(); // the button that had the focus is gone
  }

  const sum = new Intl.NumberFormat('id-ID').format;
</script>

<div class="home">
  <div class="top">
    <div class="title">
      <h1>Buka foto rontgen dada</h1>
      <img src={brand} alt="RadGround" width="215" height="36" />
    </div>
    <div class="bar">
      <div class="search">
        <Icon name="search" />
        <input
          type="search"
          aria-label="Cari berkas"
          placeholder="Cari nama berkas atau folder"
          autocomplete="off"
          spellcheck="false"
          bind:value={query}
          bind:this={search}
          onkeydown={onsearchkey}
        />
        <span class="key" aria-hidden="true">Ctrl F</span>
      </div>
      <button type="button" class="primary" onclick={onfiles}><Icon name="open" /> Pilih berkas</button>
      <button type="button" onclick={onfolder}><Icon name="folder" /> Pilih folder</button>
    </div>

    <!-- Always one line high, so that the lists below never move away from under the pointer. -->
    <div class="status" role="status">
      {#if ws.gathering}
        <p>Membaca daftar berkas</p>
        <progress aria-label="Membaca daftar berkas"></progress>
      {:else if ws.service.kind === 'starting'}
        <p>{ws.queued !== null ? 'Foto dibuka begitu layanan siap.' : 'Menyiapkan layanan di komputer ini. Biasanya beberapa detik.'}</p>
        <progress aria-label="Menyiapkan layanan"></progress>
      {:else if ws.opening}
        <p>Membuka foto</p>
        <progress aria-label="Membuka foto"></progress>
      {:else}
        <p>Atau letakkan berkas DICOM, PNG, atau JPEG di jendela ini. Foto harus tampak depan (PA atau AP).</p>
      {/if}
    </div>
    {#if ws.service.kind === 'failed'}
      <div class="failed" role="alert">
        <h2><Icon name="warn" /> Layanan tidak berjalan</h2>
        <p>{ws.service.message}</p>
        <button type="button" onclick={onrestart}>Coba lagi</button>
        {#if ws.service.detail}<details><summary>Rincian teknis</summary><pre>{ws.service.detail}</pre></details>{/if}
      </div>
    {/if}
  </div>

  <div class="lists">
    <section aria-labelledby="recent-title">
      <header>
        <h2 id="recent-title">Terakhir dibuka</h2>
        {#if shelf.recent.length}
          <button type="button" class="link" onclick={() => shelf.forget(null)} title="Hanya daftar ini yang dikosongkan. Berkas tidak dihapus.">Kosongkan daftar</button>
        {/if}
      </header>
      <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
      <ul onkeydown={onlistkey}>
        {#each recent as r, i (r)}
          <li class="recent">
            <button type="button" data-row tabindex={i ? -1 : 0} disabled={r.missing} onclick={() => open(r.source)}>
              <span class="name" title={r.source.name}>{r.source.name}</span>
              <span class="when">{dateText(r.opened)}</span>
              <span class="place" title={r.place}>{r.missing ? 'Sudah tidak ada di tempatnya' : shortPlace(r.place) || 'Ada di daftar sampai aplikasi ditutup'}</span>
            </button>
            <button type="button" class="icon plain" tabindex={i ? -1 : 0} aria-label="Hapus {r.source.name} dari daftar" onclick={() => forget(r)}>
              <Icon name="close" size={14} />
            </button>
          </li>
        {:else}
          <li class="none">{shelf.recent.length ? 'Tidak ada yang cocok dengan pencarian.' : 'Belum ada. Foto yang Anda buka akan muncul di sini.'}</li>
        {/each}
      </ul>
    </section>

    <section aria-labelledby="folder-title">
      <header>
        <h2 id="folder-title" title={shelf.folder?.name}>{shelf.folder ? folderName : 'Isi folder'}</h2>
        {#if listing}
          <p class="count">{searching ? `${sum(files.length)} dari ${sum(listing.kept.length)} foto` : `${sum(listing.kept.length)} foto`}</p>
        {/if}
        {#if shelf.folder}
          {#if shelf.hasDialogs}
            <button type="button" class="icon plain" aria-label="Baca ulang folder" disabled={shelf.reading} onclick={shelf.reload} data-tip="Baca ulang" data-key="" data-side="below">
              <Icon name="reset" />
            </button>
          {/if}
          <button type="button" class="icon plain" aria-label="Tutup folder" onclick={shelf.closeFolder} data-tip="Tutup folder" data-key="" data-side="below">
            <Icon name="close" />
          </button>
          <button type="button" class="all" disabled={!files.length} onclick={openAll}>{files.length ? `Tinjau ${sum(files.length)} foto` : 'Tinjau'}</button>
        {/if}
      </header>
      {#if shelf.reading}<progress aria-label="Membaca folder"></progress>{/if}
      <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
      <ul onkeydown={onlistkey}>
        {#each shown as source, i (source)}
          <li>
            <button type="button" data-row tabindex={i ? -1 : 0} onclick={() => open(source)}>
              <span class="name" title={source.path}>{source.name}</span>
              <span class="when">{source.modified === null ? '' : dateText(source.modified)}</span>
              {#if below(source)}<span class="place" title={source.path}>{below(source)}</span>{/if}
            </button>
          </li>
        {:else}
          <li class="none">
            {#if shelf.problem}
              <span role="alert">{shelf.problem}</span>
            {:else if !shelf.folder}
              Pilih folder untuk melihat foto di dalamnya, lalu buka satu atau tinjau semuanya.
            {:else if !listing}
              Membaca folder
            {:else if listing.kept.length}
              Tidak ada yang cocok dengan pencarian.
            {:else}
              Tidak ada foto DICOM, PNG, atau JPEG di folder ini.
            {/if}
          </li>
        {/each}
        {#if files.length > shown.length}
          <li class="more">
            {sum(shown.length)} dari {sum(files.length)} ditampilkan. <button type="button" class="link" onclick={() => (limit += PAGE)}>Tampilkan lagi</button>
          </li>
        {/if}
      </ul>
      {#if listing && (listing.skipped || listing.unreadable || listing.truncated)}
        <p class="note">
          {#if listing.skipped}{sum(listing.skipped)} berkas lain tidak ditampilkan karena bukan foto.{/if}
          {#if listing.unreadable}{sum(listing.unreadable)} subfolder tidak dapat dibaca.{/if}
          {#if listing.truncated}Folder ini terlalu besar, jadi hanya sebagian yang ditampilkan. Pilih subfolder.{/if}
        </p>
      {/if}
    </section>
  </div>
</div>

<style>
  .home {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    width: min(1240px, 100%);
    height: 100%;
    margin: 0 auto;
    padding: 28px 28px 0;
  }
  .title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }
  h1 {
    font: 600 26px/1.2 var(--mark);
  }
  .title img {
    flex: none;
  }
  .bar {
    display: flex;
    gap: 8px;
    margin-top: 16px;
  }
  .bar button {
    min-height: 40px;
    padding: 0 16px;
  }
  .search {
    position: relative;
    flex: 1;
    min-width: 0;
    color: var(--soft);
  }
  .search :global(svg) {
    position: absolute;
    top: 11px;
    left: 12px;
    pointer-events: none;
  }
  .search input {
    min-height: 40px;
    padding: 0 70px 0 40px;
    color: var(--text);
    font-size: 15px;
  }
  .search input::-webkit-search-cancel-button {
    display: none; /* Esc clears it, and the shortcut stands in its place */
  }
  .key {
    position: absolute;
    top: 9px;
    right: 10px;
    padding: 0 6px;
    border: 1px solid var(--line);
    border-radius: 3px;
    font-size: 12.5px;
    line-height: 20px;
    pointer-events: none;
  }
  .status {
    height: 40px;
    padding-top: 10px;
    color: var(--soft);
  }
  .status p {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .status progress {
    margin-top: 5px;
  }
  .failed {
    display: grid;
    justify-items: start;
    gap: 8px;
    margin-top: 14px;
    padding: 12px 14px;
    border: 1px solid var(--warn);
    border-radius: 4px;
  }
  .failed h2 {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--warn);
  }
  pre {
    max-height: 140px;
    overflow: auto;
    font: 12px/1.4 Consolas, monospace;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    user-select: text;
  }

  .lists {
    display: grid;
    grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
    gap: 28px;
    min-height: 0;
    margin-top: 14px;
  }
  section {
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  section header {
    display: flex;
    align-items: center;
    gap: 6px;
    min-height: 40px;
    border-bottom: 1px solid var(--line);
  }
  section h2 {
    overflow: hidden;
    font-size: 15px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .count {
    flex: none;
    margin: 0 auto 0 4px;
    color: var(--soft);
    font-variant-numeric: tabular-nums;
  }
  header .link {
    flex: none;
    margin-left: auto;
    font-size: 13px;
  }
  .all {
    flex: none;
    margin-left: 4px;
  }
  .all:not(:disabled) {
    border-color: var(--accent);
    color: var(--accent);
    font-weight: 600;
  }
  ul {
    flex: 1;
    min-height: 0;
    padding-bottom: 12px;
    overflow-y: auto;
  }
  li {
    border-bottom: 1px solid var(--line);
    content-visibility: auto;
    contain-intrinsic-size: auto 46px;
  }
  [data-row] {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    justify-items: start;
    gap: 0 12px;
    width: 100%;
    min-height: 40px;
    padding: 5px 10px;
    border: 0;
    border-radius: 0;
    text-align: left;
  }
  [data-row]:focus-visible,
  .recent .icon:focus-visible {
    outline-offset: -2px;
  }
  [data-row]:disabled .name {
    text-decoration: line-through;
  }
  .recent {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 32px;
    align-items: center;
  }
  .recent .icon {
    color: var(--soft);
  }
  .name,
  .place {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .when,
  .place {
    color: var(--soft);
    font-size: 12.5px;
  }
  .when {
    font-variant-numeric: tabular-nums;
  }
  .place {
    grid-column: 1 / -1;
  }
  .none,
  .more {
    padding: 14px 10px;
    border: 0;
    color: var(--soft);
  }
  .note {
    padding: 8px 10px 10px;
    border-top: 1px solid var(--line);
    color: var(--soft);
    font-size: 12.5px;
  }
</style>
