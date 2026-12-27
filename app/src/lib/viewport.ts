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
/** The film area in CSS pixels. `dpr`: device pixels per CSS pixel (Windows scaling). */
export interface Frame extends Size {
  dpr?: number;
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
export interface Rect extends Point, Size {}

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

const fitScale = (image: Size, frame: Size) => Math.min(frame.width / image.width, frame.height / image.height);

export const fitView = (image: Size): View => ({ zoom: 1, cx: image.width / 2, cy: image.height / 2 });

/** CSS pixels per image pixel. */
export const scaleOf = (view: View, image: Size, frame: Size): number => view.zoom * fitScale(image, frame);

/** 1 means one image pixel on one pixel of the monitor. */
export const magnification = (view: View, image: Size, frame: Frame): number =>
  scaleOf(view, image, frame) * (frame.dpr ?? 1);

/** The zoom at which one image pixel covers one pixel of the monitor. */
export const actualZoom = (image: Size, frame: Frame): number => 1 / (fitScale(image, frame) * (frame.dpr ?? 1));

export function zoomRange(image: Size, frame: Frame): { min: number; max: number } {
  const actual = actualZoom(image, frame);
  return { min: Math.min(1, actual), max: Math.max(4, actual * 8) };
}

export function toScreen(p: Point, view: View, image: Size, frame: Size): Point {
  const s = scaleOf(view, image, frame);
  return { x: (p.x - view.cx) * s + frame.width / 2, y: (p.y - view.cy) * s + frame.height / 2 };
}

export function toImage(p: Point, view: View, image: Size, frame: Size): Point {
  const s = scaleOf(view, image, frame);
  return { x: (p.x - frame.width / 2) / s + view.cx, y: (p.y - frame.height / 2) / s + view.cy };
}

export function boxToScreen([x0, y0, x1, y1]: Box, view: View, image: Size, frame: Size): Rect {
  const a = toScreen({ x: x0, y: y0 }, view, image, frame);
  const b = toScreen({ x: x1, y: y1 }, view, image, frame);
  return { x: a.x, y: a.y, width: b.x - a.x, height: b.y - a.y };
}

/** Keeps the picture from being dragged away: an axis that fits is centred. */
export function clampView(view: View, image: Size, frame: Frame): View {
  const range = zoomRange(image, frame);
  const zoom = clamp(view.zoom, range.min, range.max);
  const s = scaleOf({ ...view, zoom }, image, frame);
  const axis = (centre: number, imageLength: number, frameLength: number) => {
    const half = Math.min(frameLength / s / 2, imageLength / 2);
    return clamp(centre, half, imageLength - half);
  };
  return { zoom, cx: axis(view.cx, image.width, frame.width), cy: axis(view.cy, image.height, frame.height) };
}

/** Zooms and keeps the image point under `anchor` (screen pixels) where it is. */
export function zoomAt(view: View, factor: number, anchor: Point, image: Size, frame: Frame): View {
  const range = zoomRange(image, frame);
  const target = toImage(anchor, view, image, frame);
  const zoom = clamp(view.zoom * factor, range.min, range.max);
  const s = scaleOf({ ...view, zoom }, image, frame);
  return clampView(
    { zoom, cx: target.x - (anchor.x - frame.width / 2) / s, cy: target.y - (anchor.y - frame.height / 2) / s },
    image,
    frame,
  );
}

export function panBy(view: View, dx: number, dy: number, image: Size, frame: Frame): View {
  const s = scaleOf(view, image, frame);
  return clampView({ ...view, cx: view.cx - dx / s, cy: view.cy - dy / s }, image, frame);
}

/** Moves the view only as much as needed to bring a box into sight. */
export function reveal([x0, y0, x1, y1]: Box, view: View, image: Size, frame: Frame): View {
  const s = scaleOf(view, image, frame);
  const margin = 24 / s;
  const axis = (centre: number, low: number, high: number, frameLength: number) => {
    const half = frameLength / s / 2;
    if (high - low + 2 * margin > 2 * half) return (low + high) / 2;
    return clamp(centre, high + margin - half, low - margin + half);
  };
  return clampView(
    { ...view, cx: axis(view.cx, x0, x1, frame.width), cy: axis(view.cy, y0, y1, frame.height) },
    image,
    frame,
  );
}
