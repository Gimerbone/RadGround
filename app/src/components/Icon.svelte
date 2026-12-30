<script lang="ts" module>
  // 20 x 20, one stroke width. Drawn for this app.
  const PATHS = {
    home: 'M3 9.5L10 3.5l7 6M5 8v8.5h10V8M8.3 16.5v-5h3.4v5',
    search: 'M8.5 3a5.5 5.5 0 100 11 5.5 5.5 0 000-11zM12.6 12.6L17 17',
    open: 'M2.5 15.5v-11h5l2 2.5h8v8.5z',
    folder: 'M2.5 15.5v-11h5l2 2.5h8v8.5zM10 9v4.5M7.7 11.2h4.6',
    list: 'M3 4.5h2M8 4.5h9M3 10h2M8 10h9M3 15.5h2M8 15.5h9',
    previous: 'M12.5 4l-6 6 6 6',
    next: 'M7.5 4l6 6-6 6',
    pause: 'M7 4.5v11M13 4.5v11',
    play: 'M6.5 4l9 6-9 6z',
    stop: 'M5.5 5.5h9v9h-9z',
    waiting: 'M10 3a7 7 0 100 14 7 7 0 000-14zM10 6v4l2.8 2',
    names: 'M5 2.5h7l3 3v12H5zM7.5 9h5M7.5 12h5',
    select: 'M5 3l10.5 6.5-4.7 1.2L8.3 15.5z',
    pan: 'M10 2.5v15M2.5 10h15M7.5 5L10 2.5 12.5 5M7.5 15l2.5 2.5 2.5-2.5M5 7.5L2.5 10 5 12.5M15 7.5l2.5 2.5-2.5 2.5',
    draw: 'M3 12V3h9M3 7.5V3M14 11v6M11 14h6',
    window: 'M10 3a7 7 0 100 14 7 7 0 000-14zM10 3v14M10 6h4.9M10 10h7M10 14h4.9',
    zoomIn: 'M8.5 3a5.5 5.5 0 100 11 5.5 5.5 0 000-11zM12.6 12.6L17 17M8.5 6v5M6 8.5h5',
    zoomOut: 'M8.5 3a5.5 5.5 0 100 11 5.5 5.5 0 000-11zM12.6 12.6L17 17M6 8.5h5',
    fit: 'M3 7V3h4M13 3h4v4M17 13v4h-4M7 17H3v-4',
    invert: 'M3 3h14v14H3zM3 17L17 3M6 7h4M12.5 13h3',
    reset: 'M4 4v4h4M4.3 8A6.5 6.5 0 1110 16.5',
    originals: 'M3 3h10v10H3zM7 13v4h10V7h-4',
    undo: 'M7 4L3.5 7.5 7 11M3.5 7.5H12a4.5 4.5 0 010 9H8',
    redo: 'M13 4l3.5 3.5L13 11M16.5 7.5H8a4.5 4.5 0 000 9h4',
    info: 'M10 2.5a7.5 7.5 0 100 15 7.5 7.5 0 000-15zM10 9v5M10 6v.5',
    settings: 'M3 6h8M15 6h2M3 14h2M9 14h8M13 4v4M7 12v4',
    remove: 'M4 5.5h12M8 5.5V3h4v2.5M5.5 5.5L6.3 17h7.4l.8-11.5M8.5 8.5v5.5M11.5 8.5v5.5',
    close: 'M4.5 4.5l11 11M15.5 4.5l-11 11',
    warn: 'M10 3l7.5 13.5h-15zM10 8v4M10 14v.5',
    check: 'M3.5 10.5l4 4 9-9.5',
    doctor: 'M10 3a3 3 0 100 6 3 3 0 000-6zM4 17c0-3.5 2.5-5.5 6-5.5s6 2 6 5.5',
    pencil: 'M4 16l.8-3.5L13.5 3.8l2.7 2.7-8.7 8.7z',
    ask: 'M3 4h14v10H9l-4 3.5V14H3z',
    ai: 'M5 5h10v10H5zM8 2.5V5M12 2.5V5M8 15v2.5M12 15v2.5M2.5 8H5M2.5 12H5M15 8h2.5M15 12h2.5',
  } as const;
  export type IconName = keyof typeof PATHS;
</script>

<script lang="ts">
  let { name, size = 18 }: { name: IconName; size?: number } = $props();
</script>

<svg width={size} height={size} viewBox="0 0 20 20" aria-hidden="true">
  <path d={PATHS[name]} fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
</svg>

<style>
  svg {
    flex: none;
  }
</style>
