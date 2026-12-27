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
  dialog {
    width: min(480px, calc(100vw - 48px));
    max-height: calc(100vh - 48px);
    padding: 22px 24px 20px;
    border: 1px solid var(--edge);
    border-radius: 6px;
    background: var(--chrome);
    color: var(--text);
    overflow-y: auto;
  }
  dialog::backdrop {
    background: rgb(0 0 0 / 0.6);
  }
  h2 {
    font-size: 18px;
    line-height: 1.3;
  }
  .body {
    margin: 10px 0 20px;
    display: grid;
    gap: 12px;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 8px;
  }
</style>
