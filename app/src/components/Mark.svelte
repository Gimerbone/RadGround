<script lang="ts">
  import { COLORS } from '../lib/colors';
  import type { Label } from '../lib/contracts';

  /** The colour of a kind of finding, with the number of its box as on the film. */
  let { label, number }: { label: Label; number?: number | string } = $props();
</script>

<span class={['mark', { bare: number === undefined }]} style:background={COLORS[label]} aria-hidden={number === undefined}>{number}</span>

<style>
  .mark {
    display: inline-block;
    min-width: 20px;
    height: 20px;
    padding: 0 5px;
    border-radius: 3px;
    color: #000;
    font: 600 13px/20px var(--mark);
    text-align: center;
    flex: none;
  }
  .bare {
    min-width: 0;
    width: 10px;
    height: 10px;
    padding: 0;
  }
</style>
