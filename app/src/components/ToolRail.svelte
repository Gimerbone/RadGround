<script lang="ts">
  import Icon, { type IconName } from './Icon.svelte';
  import type { Tool } from './Viewer.svelte';

  interface Action {
    icon: IconName;
    name: string;
    key: string;
    run: () => void;
    disabled?: boolean;
    /** Set for tools and switches. */
    pressed?: boolean;
  }
  interface Props {
    tool: Tool;
    disabled: boolean;
    editable: boolean;
    canUndo: boolean;
    canRedo: boolean;
    invert: boolean;
    originals: boolean;
    hasAi: boolean;
    ontool: (tool: Tool) => void;
    onundo: () => void;
    onredo: () => void;
    onzoom: (factor: number) => void;
    onfit: () => void;
    onactual: () => void;
    oninvert: () => void;
    onoriginals: () => void;
  }
  let p: Props = $props();

  const toolButton = (tool: Tool, icon: IconName, name: string, key: string, disabled = false): Action => ({
    icon,
    name,
    key,
    disabled,
    run: () => p.ontool(tool),
    pressed: p.tool === tool,
  });

  const groups: Action[][] = $derived([
    [
      toolButton('select', 'select', 'Pilih dan ubah kotak', 'V'),
      toolButton('draw', 'draw', 'Tambah temuan', 'N', !p.editable),
      toolButton('pan', 'pan', 'Geser foto', 'H'),
      toolButton('window', 'window', 'Kecerahan dan kontras', 'W'),
    ],
    [
      { icon: 'undo', name: 'Urungkan', key: 'Ctrl Z', run: p.onundo, disabled: !p.canUndo },
      { icon: 'redo', name: 'Ulangi', key: 'Ctrl Y', run: p.onredo, disabled: !p.canRedo },
    ],
    [
      { icon: 'zoomIn', name: 'Perbesar', key: '+', run: () => p.onzoom(1.25) },
      { icon: 'zoomOut', name: 'Perkecil', key: '-', run: () => p.onzoom(0.8) },
      { icon: 'fit', name: 'Lihat seluruh foto', key: 'F', run: p.onfit },
    ],
    [
      { icon: 'invert', name: 'Balik hitam-putih', key: 'X', run: p.oninvert, pressed: p.invert },
      { icon: 'originals', name: 'Temuan asli AI', key: 'A', run: p.onoriginals, pressed: p.originals, disabled: !p.hasAi },
    ],
  ]);
</script>

<div class="rail" role="toolbar" aria-label="Alat" aria-orientation="vertical">
  {#each groups as actions, i (i)}
    <div class="group">
      {#each actions as { icon, name, key, run, disabled, pressed } (name)}
        <button
          type="button"
          class="icon plain"
          aria-label={name}
          aria-pressed={pressed}
          data-tip={name}
          data-key={key}
          data-side="right"
          disabled={p.disabled || disabled}
          onclick={run}
        >
          <Icon name={icon} />
        </button>
      {/each}
      {#if i === 2}
        <button
          type="button"
          class="icon plain actual"
          aria-label="Ukuran asli, 100%"
          data-tip="Ukuran asli, 100%"
          data-key="1"
          data-side="right"
          disabled={p.disabled}
          onclick={p.onactual}>1:1</button
        >
      {/if}
    </div>
  {/each}
</div>

<style>
  .rail {
    display: flex;
    flex-direction: column;
    padding: 6px;
    border-right: 1px solid var(--line);
  }
  .group {
    display: grid;
    gap: 2px;
    padding: 5px 0;
  }
  .group + .group {
    border-top: 1px solid var(--line);
  }
  .actual {
    font: 600 13px var(--mark);
  }
  /* A filled button and a bar at its side: on without relying on colour. */
  button[aria-pressed='true'] {
    background: var(--accent);
    color: var(--on-accent);
    box-shadow: -4px 0 0 var(--text);
  }
  button[aria-pressed='true']:hover:not(:disabled) {
    background: #b1d9f2;
  }
  button:disabled {
    border-color: transparent;
  }
</style>
