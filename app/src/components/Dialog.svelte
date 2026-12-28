<script lang="ts">
  import type { Snippet } from 'svelte';

  interface Props {
    title: string;
    children: Snippet;
    actions: Snippet;
    /** Esc. */
    oncancel: () => void;
  }
  let { title, children, actions, oncancel }: Props = $props();
  const id = $props.id();

  // showModal keeps the focus inside, and close() gives it back to where it was.
  function modal(node: HTMLDialogElement) {
    node.showModal();
    return () => node.close();
  }
</script>

<dialog
  aria-labelledby={id}
  {@attach modal}
  oncancel={(event) => {
    event.preventDefault();
    oncancel();
  }}
>
  <h2 {id}>{title}</h2>
  <div class="body">{@render children()}</div>
  <div class="actions">{@render actions()}</div>
</dialog>

<style>
  dialog[open] {
    display: flex;
    flex-direction: column;
  }
  dialog {
    width: min(480px, calc(100vw - 48px));
    max-height: calc(100vh - 48px);
    padding: 22px 24px 20px;
    border: 1px solid var(--edge);
    border-radius: 6px;
    background: var(--chrome);
    color: var(--text);
    overflow: hidden;
  }
  dialog::backdrop {
    background: rgb(0 0 0 / 0.6);
  }
  h2 {
    font-size: 18px;
    line-height: 1.3;
  }
  /* Only this part scrolls, so the buttons are always there. The padding is for focus rings. */
  .body {
    min-height: 0;
    margin: 6px -6px 16px;
    padding: 4px 6px;
    overflow: hidden auto;
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 8px;
  }
</style>
