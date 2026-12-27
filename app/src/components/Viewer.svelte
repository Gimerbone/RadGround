<script lang="ts">
  import type { Analysis } from '../lib/contracts';
  import type { Box } from '../lib/geometry';
  import { roleOf } from '../lib/text';
  import { boxToScreen, clampView, fitView, focusBox, panBy, toScreen, zoomAt, type View } from '../lib/viewport';

  interface Props {
    image: { url: string; width: number; height: number };
    analysis: Analysis | null;
    showOthers: boolean;
    active: string | null;
    mock: boolean;
  }
  let { image, analysis, showOthers, active = $bindable(), mock }: Props = $props();

  let frame = $state({ width: 0, height: 0 });
  let requested = $state<View | null>(null);
  let drag: { id: number; x: number; y: number } | null = null;
  let dragging = $state(false);

  const ready = $derived(frame.width > 0 && frame.height > 0);
  const view = $derived(ready ? clampView(requested ?? fitView(image), image, frame) : fitView(image));
  const picture = $derived(boxToScreen([0, 0, image.width, image.height], view, image, frame));
  const boxes = $derived(
    (analysis?.detector.findings ?? [])
      .map((finding) => ({
        finding,
        role: roleOf(finding.id, analysis!.checked),
        rect: boxToScreen(finding.box_xyxy_px as Box, view, image, frame),
      }))
      .filter((b) => showOthers || b.role !== 'other' || b.finding.id === active)
      // Large boxes first, so a small one inside a large one can still be pointed at.
      .sort((a, b) => b.rect.width * b.rect.height - a.rect.width * a.rect.height),
  );
  const midlineX = $derived(
    analysis?.detector.midline_px == null
      ? null
      : toScreen({ x: analysis.detector.midline_px, y: 0 }, view, image, frame).x,
  );

  const centre = $derived({ x: frame.width / 2, y: frame.height / 2 });
  const zoom = (factor: number, at = centre) => (requested = zoomAt(view, factor, at, image, frame));
  const pan = (dx: number, dy: number) => (requested = panBy(view, dx, dy, image, frame));
  const reset = () => (requested = null);

  export function focus(box: Box) {
    if (ready) requested = focusBox(box, image, frame);
  }

  // Not an onwheel attribute: Svelte would add it as passive, and the page would scroll.
  function wheelZoom(node: HTMLElement) {
    const onwheel = (event: WheelEvent) => {
      event.preventDefault();
      const bounds = node.getBoundingClientRect();
      zoom(Math.exp(-event.deltaY * 0.0015), { x: event.clientX - bounds.left, y: event.clientY - bounds.top });
    };
    node.addEventListener('wheel', onwheel, { passive: false });
    return () => node.removeEventListener('wheel', onwheel);
  }

  function onpointerdown(event: PointerEvent & { currentTarget: HTMLElement }) {
    if (event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
    dragging = true;
  }
  function onpointermove(event: PointerEvent) {
    if (drag?.id !== event.pointerId) return;
    pan(event.clientX - drag.x, event.clientY - drag.y);
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
  }
  function endDrag() {
    drag = null;
    dragging = false;
  }

  const KEYS: Record<string, () => void> = {
    '+': () => zoom(1.25),
    '=': () => zoom(1.25),
    '-': () => zoom(0.8),
    '0': reset,
    ArrowLeft: () => pan(60, 0),
    ArrowRight: () => pan(-60, 0),
    ArrowUp: () => pan(0, 60),
    ArrowDown: () => pan(0, -60),
  };
  function onkeydown(event: KeyboardEvent) {
    const action = event.ctrlKey || event.metaKey || event.altKey ? undefined : KEYS[event.key];
    if (!action) return;
    event.preventDefault();
    action();
  }
</script>

<div class="viewer">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class={['frame', { dragging }]}
    role="group"
    aria-label="Foto rontgen. Tombol plus dan minus untuk zum, panah untuk menggeser, nol untuk melihat seluruh foto."
    tabindex="0"
    bind:clientWidth={frame.width}
    bind:clientHeight={frame.height}
    {@attach wheelZoom}
    {onpointerdown}
    {onpointermove}
    onpointerup={endDrag}
    onpointercancel={endDrag}
    ondblclick={reset}
    {onkeydown}
  >
    <img
      src={image.url}
      alt="Foto rontgen dada yang dibuka"
      draggable="false"
      style:left="{picture.x}px"
      style:top="{picture.y}px"
      style:width="{picture.width}px"
      style:height="{picture.height}px"
    />
    <svg width={frame.width} height={frame.height} aria-hidden="true">
      {#if midlineX !== null}
        <line class="midline" x1={midlineX} x2={midlineX} y1={picture.y} y2={picture.y + picture.height} />
      {/if}
      {#each boxes as { finding, role, rect } (finding.id)}
        <g
          class={['box', role, { active: finding.id === active }]}
          data-id={finding.id}
          role="presentation"
          onpointerenter={() => (active = finding.id)}
          onpointerleave={() => (active = null)}
        >
          <rect class="halo" {...rect} />
          <rect class="line" {...rect} />
          <g transform="translate({Math.max(rect.x, 0)} {Math.max(rect.y - 22, 0)})">
            <rect class="tag" width={finding.id === active ? 12 + 7.2 * (finding.id.length + 1 + finding.label.length) : 14 + 8 * finding.id.length} height="22" />
            <text x="7" y="16">{finding.id}{finding.id === active ? ` ${finding.label}` : ''}</text>
          </g>
        </g>
      {/each}
    </svg>
  </div>

  <span class="marker right">Kanan pasien</span>
  <span class="marker left">Kiri pasien</span>
  {#if mock && analysis}
    <span class="mock">Kotak contoh, bukan hasil nyata</span>
  {/if}

  <div class="zoom">
    <button type="button" onclick={() => zoom(0.8)} aria-label="Perkecil" disabled={view.zoom <= 1}>−</button>
    <output aria-label="Zum">{Math.round(view.zoom * 100)}%</output>
    <button type="button" onclick={() => zoom(1.25)} aria-label="Perbesar">+</button>
    <button type="button" onclick={reset} disabled={view.zoom === 1}>Lihat semua</button>
  </div>
</div>

<style>
  .viewer,
  .frame {
    position: absolute;
    inset: 0;
    overflow: hidden;
  }
  .frame {
    background: #000;
    cursor: grab;
    touch-action: none;
    user-select: none;
  }
  .frame.dragging {
    cursor: grabbing;
  }
  .frame:focus-visible {
    outline: 3px solid var(--cited);
    outline-offset: -3px;
  }
  img {
    position: absolute;
    max-width: none;
  }
  svg {
    position: absolute;
    inset: 0;
  }
  .midline {
    stroke: #fff;
    stroke-opacity: 0.45;
    stroke-dasharray: 2 7;
  }
  .box {
    --line: var(--other);
  }
  .box.cited {
    --line: var(--cited);
  }
  .box.disputed {
    --line: var(--disputed);
  }
  .halo,
  .line {
    fill: none;
    pointer-events: all;
  }
  .halo {
    stroke: #000;
    stroke-opacity: 0.6;
    stroke-width: 5;
  }
  .line {
    stroke: var(--line);
    stroke-width: 1.5;
  }
  .other .line {
    stroke-dasharray: 6 4;
  }
  .cited .line,
  .disputed .line {
    stroke-width: 3;
  }
  .active .line {
    stroke-width: 4;
    stroke-dasharray: none;
    fill: var(--line);
    fill-opacity: 0.18;
  }
  .tag {
    fill: var(--line);
  }
  text {
    fill: #000;
    font: 600 14px var(--display);
  }
  .marker,
  .mock {
    position: absolute;
    pointer-events: none;
    padding: 3px 9px;
    font: 600 15px var(--display);
  }
  .marker {
    top: 12px;
    color: #fff;
    background: rgb(0 0 0 / 0.65);
    border: 2px solid #fff;
  }
  .marker.right {
    left: 12px;
  }
  .marker.left {
    right: 12px;
  }
  .mock {
    left: 12px;
    bottom: 12px;
    color: #fff;
    background: var(--mock);
  }
  .zoom {
    position: absolute;
    right: 12px;
    bottom: 12px;
    display: flex;
    align-items: stretch;
    background: var(--film);
    color: var(--ink);
  }
  .zoom button {
    border: 0;
    background: none;
    min-width: 36px;
  }
  .zoom output {
    align-self: center;
    min-width: 3.4em;
    text-align: center;
    font-variant-numeric: tabular-nums;
  }
</style>
