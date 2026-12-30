<script lang="ts" module>
  export type Tool = 'select' | 'draw' | 'pan' | 'window';
</script>

<script lang="ts">
  import { COLORS } from '../lib/colors';
  import { dragDisplay, transfer, isNeutral, NEUTRAL, type Display } from '../lib/display';
  import { centredBox, drawBox, HANDLES, moveBox, resizeBox, type Handle } from '../lib/edit';
  import type { FilmBox } from '../lib/film';
  import type { Box } from '../lib/geometry';
  import {
    actualZoom,
    boxToScreen,
    clampView,
    fitView,
    magnification,
    panBy as pan,
    reveal as revealBox,
    scaleOf,
    toImage,
    toScreen,
    zoomAt,
    type Point,
    type Rect,
    type View,
  } from '../lib/viewport';
  import Icon, { type IconName } from './Icon.svelte';

  interface Props {
    image: { url: string; width: number; height: number };
    midline: number | null;
    boxes: FilmBox[];
    /** false: a click on a box points to it for a question. */
    editable: boolean;
    selected: string | null;
    /** Boxes that the question points to. */
    pointed: string[];
    hovered: string | null;
    tool: Tool;
    display: Display;
    /** Percent, for the status line. */
    zoom?: number;
    onselect: (key: string | null) => void;
    onpoint: (key: string) => void;
    onpreview: (preview: { id: string; box: Box } | null) => void;
    onchange: (key: string, box: Box) => void;
    ondraw: (box: Box) => void;
  }
  let {
    image,
    midline,
    boxes,
    editable,
    selected,
    pointed,
    hovered = $bindable(),
    tool,
    display = $bindable(),
    zoom = $bindable(100),
    onselect,
    onpoint,
    onpreview,
    onchange,
    ondraw,
  }: Props = $props();

  type Drag = { pointer: number; at: Point } & (
    /** key: of the box under the pointer, which a click without a drag points to. */
    | { kind: 'pan' | 'window'; key?: string }
    | { kind: 'draw'; from: Point }
    | { kind: 'move'; key: string; start: Box; from: Point }
    /** grab: from the pointer to the edge it holds, in image pixels. */
    | { kind: 'resize'; key: string; start: Box; handle: Handle; grab: Point }
  );

  const CLICK_SLACK = 3; // screen pixels before a press counts as a drag
  const HANDLE = 9;
  const HANDLE_HIT = 18;
  const HANDLE_ROOM = 30; // small boxes get their handles this far apart

  let size = $state({ width: 0, height: 0 });
  let dpr = $state(1);
  let requested = $state.raw<View | null>(null);
  let drag = $state.raw<Drag | null>(null);
  let moved = false;
  /** The box as it is being drawn or changed. */
  let live = $state.raw<Box | null>(null);

  const frame = $derived({ ...size, dpr });
  const ready = $derived(size.width > 0 && size.height > 0);
  const view = $derived(ready ? clampView(requested ?? fitView(image), image, frame) : fitView(image));
  const picture = $derived(boxToScreen([0, 0, image.width, image.height], view, image, frame));
  const line = $derived(transfer(display));

  const shown = $derived(
    boxes
      .map((b) => ({ ...b, rect: boxToScreen(b.box, view, image, frame) }))
      // Large boxes first, so a small one inside a large one can still be reached.
      .sort((a, b) => b.rect.width * b.rect.height - a.rect.width * a.rect.height),
  );
  const held = $derived(editable && tool === 'select' ? shown.find((b) => b.key === selected) : undefined);
  const drawn = $derived(drag?.kind === 'draw' && live ? boxToScreen(live, view, image, frame) : null);
  const midlineX = $derived(toScreen({ x: midline ?? image.width / 2, y: 0 }, view, image, frame).x);

  const ICONS: Partial<Record<FilmBox['kind'], IconName>> = {
    ai: 'ai',
    ai_edited: 'pencil',
    doctor: 'doctor',
    original: 'ai',
    cited: 'check',
  };

  $effect(() => {
    if (ready) zoom = Math.round(magnification(view, image, frame) * 100);
  });

  // ---- for the tool rail, the shortcuts and the finding list ----

  const middle = $derived({ x: size.width / 2, y: size.height / 2 });
  export const zoomBy = (factor: number, at = middle) => void (requested = zoomAt(view, factor, at, image, frame));
  export const panBy = (dx: number, dy: number) => void (requested = pan(view, dx, dy, image, frame));
  export const fit = () => void (requested = null);
  export const actualSize = () => void (requested = { ...view, zoom: actualZoom(image, frame) });
  export const reveal = (box: Box) => void (ready && (requested = revealBox(box, view, image, frame)));
  /** One step on screen, in whole image pixels: finer the closer the doctor looks. */
  export const nudgeStep = () => Math.max(1, Math.round(1 / scaleOf(view, image, frame)));
  /** For adding a box without a mouse. */
  export const middleBox = () =>
    centredBox({ x: view.cx, y: view.cy }, (0.25 * Math.min(size.width, size.height)) / scaleOf(view, image, frame), image);

  // ---- pointer ----

  function pointAt(event: PointerEvent | WheelEvent, node: HTMLElement): Point {
    const bounds = node.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  }

  // Not an onwheel attribute: Svelte adds that one as passive, and then it cannot stop scrolling.
  function wheelZoom(node: HTMLElement) {
    const onwheel = (event: WheelEvent) => {
      event.preventDefault();
      zoomBy(Math.exp(-event.deltaY * 0.0015), pointAt(event, node));
    };
    node.addEventListener('wheel', onwheel, { passive: false });
    return () => node.removeEventListener('wheel', onwheel);
  }

  function watchScale() {
    let query: MediaQueryList;
    const update = () => {
      dpr = window.devicePixelRatio;
      query = window.matchMedia(`(resolution: ${dpr}dppx)`);
      query.addEventListener('change', update, { once: true });
    };
    update();
    return () => query.removeEventListener('change', update);
  }

  function startDrag(event: PointerEvent, at: Point): Drag | null {
    const base = { pointer: event.pointerId, at };
    if (event.button === 1) return { ...base, kind: 'pan' };
    if (event.button === 2) return { ...base, kind: 'window' };
    if (event.button !== 0) return null;
    if (tool === 'pan' || tool === 'window') return { ...base, kind: tool };
    const from = toImage(at, view, image, frame);
    if (tool === 'draw' && editable) return { ...base, kind: 'draw', from };

    const target = event.target as Element;
    const handle = target.closest<SVGElement>('[data-handle]')?.dataset.handle as Handle | undefined;
    if (handle && held) {
      const [x0, y0, x1, y1] = held.box;
      const corner = { x: handle.includes('w') ? x0 : x1, y: handle.includes('n') ? y0 : y1 };
      return { ...base, kind: 'resize', key: held.key, start: held.box, handle, grab: { x: corner.x - from.x, y: corner.y - from.y } };
    }
    const key = target.closest<SVGElement | HTMLElement>('[data-key]')?.dataset.key;
    const hit = boxes.find((b) => b.key === key);
    if (!editable) return { ...base, kind: 'pan', key: hit?.key };
    onselect(hit?.key ?? null);
    return hit ? { ...base, kind: 'move', key: hit.key, start: hit.box, from } : { ...base, kind: 'pan' };
  }

  function onpointerdown(event: PointerEvent & { currentTarget: HTMLElement }) {
    if (drag) return;
    event.currentTarget.focus({ preventScroll: true });
    drag = startDrag(event, pointAt(event, event.currentTarget));
    moved = false;
    if (!drag) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function onpointermove(event: PointerEvent & { currentTarget: HTMLElement }) {
    if (drag?.pointer !== event.pointerId) return;
    const at = pointAt(event, event.currentTarget);
    const [dx, dy] = [at.x - drag.at.x, at.y - drag.at.y];
    if (!moved && Math.hypot(dx, dy) < CLICK_SLACK) return;
    moved = true;
    const here = toImage(at, view, image, frame);
    switch (drag.kind) {
      case 'pan':
        panBy(dx, dy);
        drag = { ...drag, at };
        return;
      case 'window':
        display = dragDisplay(display, dx, dy);
        drag = { ...drag, at };
        return;
      case 'draw':
        live = drawBox(drag.from, here, image);
        return;
      case 'move':
        live = moveBox(drag.start, here.x - drag.from.x, here.y - drag.from.y, image);
        break;
      case 'resize':
        live = resizeBox(drag.start, drag.handle, { x: here.x + drag.grab.x, y: here.y + drag.grab.y }, image);
    }
    onpreview({ id: drag.key, box: live });
  }

  function endDrag(keep: boolean) {
    const [done, box] = [drag, live];
    drag = null;
    live = null;
    if (done?.kind === 'pan' && done.key && keep && !moved) onpoint(done.key);
    if (!done || !box) return;
    onpreview(null);
    if (!keep) return;
    if (done.kind === 'draw') ondraw(box);
    else if (done.kind === 'move' || done.kind === 'resize') onchange(done.key, box);
  }

  function cancelDrag(event: KeyboardEvent) {
    if (event.key !== 'Escape' || !drag) return;
    event.stopPropagation(); // Esc during a drag only stops the drag
    endDrag(false);
  }

  // ---- drawing ----

  /** Handles sit on the box, or just outside when it is small on screen. */
  function handleSpots({ x, y, width, height }: Rect): { handle: Handle; x: number; y: number }[] {
    const growX = Math.max(0, (HANDLE_ROOM - width) / 2);
    const growY = Math.max(0, (HANDLE_ROOM - height) / 2);
    const xs = { w: x - growX, m: x + width / 2, e: x + width + growX };
    const ys = { n: y - growY, m: y + height / 2, s: y + height + growY };
    return HANDLES.map((handle) => ({
      handle,
      x: xs[handle.includes('w') ? 'w' : handle.includes('e') ? 'e' : 'm'],
      y: ys[handle.includes('n') ? 'n' : handle.includes('s') ? 's' : 'm'],
    }));
  }
</script>

<svelte:window onkeydowncapture={cancelDrag} />

<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  class={['frame', `tool-${tool}`, drag && `drag-${drag.kind}`, { pointing: !editable }]}
  role="group"
  aria-label="Foto rontgen"
  tabindex="0"
  bind:clientWidth={size.width}
  bind:clientHeight={size.height}
  {@attach wheelZoom}
  {@attach watchScale}
  {onpointerdown}
  {onpointermove}
  onpointerup={(event) => drag?.pointer === event.pointerId && endDrag(true)}
  onpointercancel={() => endDrag(false)}
  oncontextmenu={(event) => event.preventDefault()}
>
  <svg class="defs" aria-hidden="true">
    <filter id="film-window" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
      <feComponentTransfer>
        <feFuncR type="linear" slope={line.slope} intercept={line.intercept} />
        <feFuncG type="linear" slope={line.slope} intercept={line.intercept} />
        <feFuncB type="linear" slope={line.slope} intercept={line.intercept} />
      </feComponentTransfer>
    </filter>
  </svg>
  <img
    class={{ windowed: !isNeutral(display) }}
    src={image.url}
    alt="Foto rontgen dada yang dibuka"
    draggable="false"
    style:left="{picture.x}px"
    style:top="{picture.y}px"
    style:width="{picture.width}px"
    style:height="{picture.height}px"
  />

  <svg class="overlay" width={size.width} height={size.height} aria-hidden="true">
    {#if live}
      <line class="midline" x1={midlineX} x2={midlineX} y1={picture.y} y2={picture.y + picture.height} />
    {/if}
    {#each shown as { key, kind, label, rect } (key)}
      <g
        class={['box', kind, { selected: key === selected, hovered: key === hovered, pointed: pointed.includes(key) }]}
        style:--box={kind !== 'original' && label ? COLORS[label] : undefined}
        data-key={kind === 'original' ? undefined : key}
        role="presentation"
        onpointerenter={() => !drag && (hovered = key)}
        onpointerleave={() => !drag && (hovered = null)}
      >
        <rect class="halo" {...rect} />
        <rect class="line" {...rect} />
      </g>
    {/each}
    {#if drawn}
      <g class="box pending selected"><rect class="halo" {...drawn} /><rect class="line" {...drawn} /></g>
    {/if}
    {#if held}
      {#each handleSpots(held.rect) as { handle, x, y } (handle)}
        <g class="handle {handle}" data-handle={handle}>
          <rect class="hit" x={x - HANDLE_HIT / 2} y={y - HANDLE_HIT / 2} width={HANDLE_HIT} height={HANDLE_HIT} />
          <rect class="knob" x={x - HANDLE / 2} y={y - HANDLE / 2} width={HANDLE} height={HANDLE} />
        </g>
      {/each}
    {/if}
  </svg>

  {#each shown as { key, kind, rect, tag, label } (key)}
    <div
      class={['tag', kind, { selected: key === selected, hovered: key === hovered, pointed: pointed.includes(key) }]}
      style:--box={kind !== 'original' && label ? COLORS[label] : undefined}
      data-key={kind === 'original' ? undefined : key}
      style:left="{Math.min(Math.max(rect.x - 1, 0), Math.max(0, size.width - 40))}px"
      style:top="{Math.max(kind === 'original' ? rect.y + rect.height + 2 : rect.y - 24, 0)}px"
    >
      {#if ICONS[kind]}<Icon name={ICONS[kind]} size={13} />{/if}
      {tag}
      {#if key === selected || key === hovered || kind === 'pending' || pointed.includes(key)}<span>{label ?? 'pilih jenis temuan'}</span>{/if}
    </div>
  {/each}

  <span class="marker right">Kanan pasien</span>
  <span class="marker left">Kiri pasien</span>
</div>

{#if tool === 'window' || !isNeutral(display)}
  <div class="display">
    <label>Kecerahan <input type="range" min="-1" max="1" step="0.02" bind:value={display.brightness} /></label>
    <label>Kontras <input type="range" min="-1" max="1" step="0.02" bind:value={display.contrast} /></label>
    <button type="button" class="link" disabled={isNeutral(display)} onclick={() => (display = NEUTRAL)}>Kembalikan</button>
  </div>
{/if}

<style>
  .frame {
    position: absolute;
    inset: 0;
    overflow: hidden;
    background: var(--film);
    touch-action: none;
    user-select: none;
    cursor: default;
  }
  .frame:focus-visible {
    outline-offset: -2px;
  }
  .tool-pan,
  .frame.drag-pan {
    cursor: grab;
  }
  .frame.drag-pan {
    cursor: grabbing;
  }
  .tool-draw {
    cursor: crosshair;
  }
  .tool-window,
  .frame.drag-window {
    cursor: ns-resize;
  }
  .defs {
    position: absolute;
    width: 0;
    height: 0;
  }
  img {
    position: absolute;
    max-width: none;
  }
  img.windowed {
    filter: url(#film-window);
  }
  .overlay {
    position: absolute;
    inset: 0;
  }
  .midline {
    stroke: #fff;
    stroke-opacity: 0.6;
    stroke-dasharray: 2 6;
  }

  /* Its colour tells the kind of finding, its line where it comes from. The tag says both in words. */
  .box {
    --box: var(--accent);
    pointer-events: none;
  }
  .tool-select .box[data-key] {
    pointer-events: all;
    cursor: move;
  }
  .pointing.tool-select .box[data-key],
  .pointing.tool-select .tag[data-key] {
    cursor: pointer;
  }
  .box rect {
    fill: transparent;
  }
  .halo {
    stroke: #000;
    stroke-opacity: 0.55;
    stroke-width: 4;
  }
  .line {
    stroke: var(--box);
    stroke-width: 1.75;
  }
  .ai .line,
  .other .line,
  .pending .line {
    stroke-dasharray: 7 4;
  }
  /* Found, but not what was asked for. */
  .other:not(.hovered, .pointed) {
    opacity: 0.55;
  }
  .original {
    --box: #fff;
  }
  .original .line {
    stroke-width: 1.25;
    stroke-dasharray: 1.5 4;
  }
  .cited .line,
  .pointed .line {
    stroke-width: 2.5;
  }
  .pointed .line {
    fill: var(--box);
    fill-opacity: 0.12;
    stroke-dasharray: none;
  }
  .hovered .line {
    stroke-width: 3;
  }
  .selected .line {
    stroke-width: 2.5;
  }
  .handle {
    pointer-events: all;
  }
  .hit {
    fill: transparent;
  }
  .knob {
    fill: #fff;
    stroke: #000;
    stroke-width: 1.5;
  }
  .drag-move .handle,
  .drag-resize .hit {
    pointer-events: none;
  }
  .n,
  .s {
    cursor: ns-resize;
  }
  .e,
  .w {
    cursor: ew-resize;
  }
  .nw,
  .se {
    cursor: nwse-resize;
  }
  .ne,
  .sw {
    cursor: nesw-resize;
  }

  .tag {
    --box: var(--accent);
    position: absolute;
    display: flex;
    align-items: center;
    gap: 4px;
    height: 22px;
    padding: 0 6px;
    background: var(--box);
    color: #000;
    font: 600 13px var(--mark);
    white-space: nowrap;
    pointer-events: none;
  }
  .tag span {
    font-weight: 400;
  }
  .tag.original {
    background: rgb(0 0 0 / 0.75);
    color: #fff;
  }
  .tag.pointed,
  .tag.selected,
  .tag.hovered {
    z-index: 1;
  }
  .tool-select .tag[data-key] {
    pointer-events: auto;
    cursor: move;
  }

  /* Like the lead markers that lie next to a patient. */
  .marker {
    position: absolute;
    top: 12px;
    padding: 2px 8px;
    border: 1.5px solid #fff;
    background: rgb(0 0 0 / 0.6);
    color: #fff;
    font: 600 14px var(--mark);
    pointer-events: none;
  }
  .marker.right {
    left: 12px;
  }
  .marker.left {
    right: 12px;
  }
  .display {
    position: absolute;
    left: 50%;
    bottom: 12px;
    transform: translateX(-50%);
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 6px 14px;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--chrome);
    white-space: nowrap;
  }
  .display label {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .display input {
    width: 110px;
  }
</style>
