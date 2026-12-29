<script lang="ts">
  import { UNTRAINED_TEXT } from '../lib/text';
  import Icon from './Icon.svelte';

  let { about }: { about: keyof typeof UNTRAINED_TEXT } = $props();
</script>

<p><Icon name="warn" /><span>{UNTRAINED_TEXT[about]}</span></p>

<style>
  p {
    display: flex;
    gap: 10px;
    padding: 10px 16px;
    border-bottom: 1px solid var(--line);
    color: var(--warn);
  }
</style>
