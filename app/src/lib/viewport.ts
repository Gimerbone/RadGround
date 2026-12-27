/**
 * The only place that converts between ORIGINAL image pixels and pixels on screen.
 * The view stores the image point at the centre of the frame, so it stays put when the
 * window changes size.
 */
import type { Box } from './geometry';

export interface Size {
  width: number;
  height: number;
}
export interface Point {
  x: number;
  y: number;
}
export interface View {
  /** 1 fits the whole picture in the frame. */
  zoom: number;
  /** Image point shown at the centre of the frame. */
  cx: number;
  cy: number;
}

export const MAX_ZOOM = 12;

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

export const fitView = (image: Size): View => ({ zoom: 1, cx: image.width / 2, cy: image.height / 2 });

/** Screen pixels per image pixel. */
export const scaleOf = (view: View, image: Size, frame: Size): number =>
  view.zoom * Math.min(frame.width / image.width, frame.height / image.height);

export function toScreen(p: Point, view: View, image: Size, frame: Size): Point {
  const s = scaleOf(view, image, frame);
  return { x: (p.x - view.cx) * s + frame.width / 2, y: (p.y - view.cy) * s + frame.height / 2 };
}

export function toImage(p: Point, view: View, image: Size, frame: Size): Point {
  const s = scaleOf(view, image, frame);
  return { x: (p.x - frame.width / 2) / s + view.cx, y: (p.y - frame.height / 2) / s + view.cy };
}

export function boxToScreen([x0, y0, x1, y1]: Box, view: View, image: Size, frame: Size) {
  const a = toScreen({ x: x0, y: y0 }, view, image, frame);
  const b = toScreen({ x: x1, y: y1 }, view, image, frame);
  return { x: a.x, y: a.y, width: b.x - a.x, height: b.y - a.y };
}

/** Keeps the picture from being dragged away: an axis that fits is centred. */
export function clampView(view: View, image: Size, frame: Size): View {
  const zoom = clamp(view.zoom, 1, MAX_ZOOM);
  const s = scaleOf({ ...view, zoom }, image, frame);
  const axis = (centre: number, imageLength: number, frameLength: number) => {
    const half = Math.min(frameLength / s / 2, imageLength / 2);
    return clamp(centre, half, imageLength - half);
  };
  return { zoom, cx: axis(view.cx, image.width, frame.width), cy: axis(view.cy, image.height, frame.height) };
}

/** Zooms and keeps the image point under `anchor` (screen pixels) where it is. */
export function zoomAt(view: View, factor: number, anchor: Point, image: Size, frame: Size): View {
  const target = toImage(anchor, view, image, frame);
  const zoom = clamp(view.zoom * factor, 1, MAX_ZOOM);
  const s = scaleOf({ ...view, zoom }, image, frame);
  return clampView(
    { zoom, cx: target.x - (anchor.x - frame.width / 2) / s, cy: target.y - (anchor.y - frame.height / 2) / s },
    image,
    frame,
  );
}

export function panBy(view: View, dx: number, dy: number, image: Size, frame: Size): View {
  const s = scaleOf(view, image, frame);
  return clampView({ ...view, cx: view.cx - dx / s, cy: view.cy - dy / s }, image, frame);
}

/** Centres a box so that it takes up about half of the frame. */
export function focusBox([x0, y0, x1, y1]: Box, image: Size, frame: Size): View {
  const fit = scaleOf(fitView(image), image, frame);
  const wanted = 0.5 * Math.min(frame.width / (x1 - x0), frame.height / (y1 - y0));
  return clampView({ zoom: wanted / fit, cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 }, image, frame);
}
