<script lang="ts">
  import type { Label } from '../lib/contracts';
  import { searchLabels } from '../lib/text';
  import Mark from './Mark.svelte';

  interface Props {
    value?: Label;
    onpick: (label: Label) => void;
    oncancel: () => void;
  }
  let { value, onpick, oncancel }: Props = $props();

  const id = $props.id();
  let query = $state('');
  let index = $state<number | null>(null);
  const options = $derived(searchLabels(query));
  const active = $derived(Math.min(index ?? Math.max(0, value ? options.indexOf(value) : 0), options.length - 1));

  function onkeydown(event: KeyboardEvent) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    const chosen = options[active];
    if (step && options.length) index = (active + step + options.length) % options.length;
    else if (event.key === 'Enter' && chosen) onpick(chosen);
    else if (event.key === 'Escape') oncancel();
    else return;
    event.preventDefault();
    event.stopPropagation();
  }
</script>

<div class="picker">
  <input
    type="text"
    role="combobox"
    aria-label="Cari jenis temuan"
    aria-expanded="true"
    aria-controls="{id}-list"
    aria-activedescendant={active >= 0 ? `${id}-${active}` : undefined}
    aria-autocomplete="list"
    autocomplete="off"
    spellcheck="false"
    placeholder="Cari, misalnya efusi"
    value={query}
    oninput={(event) => {
      query = event.currentTarget.value;
      index = 0;
    }}
    {onkeydown}
    {@attach (node) => node.focus()}
  />
  <ul id="{id}-list" role="listbox" aria-label="Jenis temuan">
    {#each options as label, i (label)}
      <!-- The keyboard works through the search field, as in every combobox. -->
      <!-- svelte-ignore a11y_click_events_have_key_events -->
      <li
        id="{id}-{i}"
        role="option"
        aria-selected={label === value}
        class={{ active: i === active }}
        onpointerdown={(event) => event.preventDefault()}
        onclick={() => onpick(label)}
        {@attach (node) => {
          if (i === active) node.scrollIntoView({ block: 'nearest' });
        }}
      >
        <Mark {label} /> {label}{#if label === value}<span>sekarang</span>{/if}
      </li>
    {:else}
      <li class="none" role="presentation">Tidak ada jenis temuan dengan nama itu.</li>
    {/each}
  </ul>
</div>

<style>
  ul {
    max-height: 196px;
    margin-top: 4px;
    overflow-y: auto;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--field);
  }
  li {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 5px 9px;
    cursor: pointer;
  }
  li > span:last-child:not(:first-child) {
    margin-left: auto;
  }
  li:hover {
    background: var(--raised);
  }
  li.active {
    background: var(--accent);
    color: var(--on-accent);
  }
  li.none {
    color: var(--soft);
    cursor: default;
  }
</style>
