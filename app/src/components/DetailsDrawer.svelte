<script lang="ts">
  import { KIND_TEXT } from '../lib/text';
  import type { OpenStudy } from '../lib/workspace.svelte';
  import Icon from './Icon.svelte';

  let { current, onclose }: { current: OpenStudy; onclose: () => void } = $props();

  const study = $derived(current.study);
  let all = $state(false);
  let query = $state('');
  const found = $derived.by(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return study.all_tags.filter((t) => {
      const text = `${t.tag} ${t.name} ${t.value}`.toLowerCase();
      return words.every((word) => text.includes(word));
    });
  });
</script>

<aside class="drawer" aria-label="Rincian berkas" tabindex="-1" {@attach (node) => node.focus()}>
  <header>
    <h2>{all ? 'Semua tag DICOM' : 'Rincian berkas'}</h2>
    <button type="button" class="icon plain" aria-label="Tutup rincian" onclick={onclose}><Icon name="close" size={16} /></button>
  </header>

  {#if all}
    <div class="search">
      <button type="button" class="link" onclick={() => (all = false)}>Kembali ke ringkasan</button>
      <input
        type="text"
        aria-label="Cari tag"
        placeholder="Cari nama, nomor, atau isi tag"
        autocomplete="off"
        spellcheck="false"
        bind:value={query}
        {@attach (node) => node.focus()}
      />
      <p class="soft" role="status">{found.length} dari {study.all_tags.length} tag</p>
    </div>
    <dl class="scroll all">
      {#each found as { tag, name, value }, i (i)}
        <div>
          <dt>{name} <span>{tag}</span></dt>
          <dd>{value || '(kosong)'}</dd>
        </div>
      {/each}
    </dl>
  {:else}
    <div class="scroll">
      <section>
        <h3>Berkas</h3>
        <dl>
          <div><dt>Nama</dt><dd>{current.name}</dd></div>
          <div><dt>Jenis</dt><dd>{KIND_TEXT[study.kind]}</dd></div>
          <div><dt>Ukuran foto</dt><dd>{study.width} x {study.height} piksel</dd></div>
        </dl>
      </section>
      {#each study.tag_groups as { title, tags } (title)}
        <section>
          <h3>{title}</h3>
          <dl>
            {#each tags as { tag, name, value } (tag)}
              <div><dt>{name}</dt><dd>{value}</dd></div>
            {/each}
          </dl>
        </section>
      {/each}
      {#if study.kind === 'dicom'}
        <p class="soft">Bagian ini dapat berisi data pasien. Isinya tidak ikut disimpan bersama tinjauan.</p>
        {#if study.all_tags.length}
          <button type="button" onclick={() => (all = true)}>Lihat semua tag</button>
        {/if}
      {:else}
        <p class="soft">Berkas {KIND_TEXT[study.kind]} tidak membawa data pemeriksaan.</p>
      {/if}
    </div>
  {/if}
</aside>

<style>
  .drawer {
    position: absolute;
    z-index: 20;
    inset: 0 0 0 auto;
    display: flex;
    flex-direction: column;
    /* Covers the panel, never the film: the side labels must stay in sight. */
    width: var(--panel);
    border-left: 1px solid var(--edge);
    background: var(--chrome);
  }
  .drawer:focus {
    outline: none;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 8px 10px 8px 18px;
    border-bottom: 1px solid var(--line);
  }
  h2 {
    font-size: 16px;
  }
  h3 {
    margin-bottom: 4px;
    font-size: 14px;
    font-weight: 600;
  }
  section {
    margin-bottom: 18px;
  }
  .scroll {
    flex: 1;
    min-height: 0;
    padding: 14px 18px 18px;
    overflow-y: auto;
    user-select: text;
  }
  .search {
    display: grid;
    gap: 8px;
    justify-items: start;
    padding: 12px 18px;
    border-bottom: 1px solid var(--line);
  }
  dl > div {
    display: grid;
    grid-template-columns: 120px minmax(0, 1fr);
    gap: 10px;
    padding: 3px 0;
  }
  dt,
  .soft {
    color: var(--soft);
  }
  dd {
    overflow-wrap: anywhere;
  }
  .soft {
    font-size: 13px;
  }
  .scroll > button {
    margin-top: 12px;
  }
  .all > div {
    grid-template-columns: minmax(0, 1fr);
    gap: 0;
    padding: 6px 0;
  }
  .all span {
    font-size: 12.5px;
  }
</style>
