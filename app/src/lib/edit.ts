/**
 * Changing a box, always in ORIGINAL image pixels. Nothing here knows the zoom. Edited boxes
 * lie on whole pixels, inside the image, and are never smaller than `minSide`.
 */
import type { Box } from './geometry';
import type { Point, Size } from './viewport';

export type Handle = 'n' | 's' | 'w' | 'e' | 'nw' | 'ne' | 'sw' | 'se';
export const HANDLES: Handle[] = ['n', 's', 'w', 'e', 'nw', 'ne', 'sw', 'se'];

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

/** Half a percent of the longer side: about 2 mm on a chest X-ray, still easy to see. */
export function minSide(image: Size): number {
  const wanted = Math.max(4, Math.round(0.005 * Math.max(image.width, image.height)));
  return Math.min(wanted, image.width, image.height);
}

/** Keeps the size and stops at the edge of the image. */
export function moveBox([x0, y0, x1, y1]: Box, dx: number, dy: number, image: Size): Box {
  const width = clamp(Math.round(x1 - x0), 1, image.width);
  const height = clamp(Math.round(y1 - y0), 1, image.height);
  const left = clamp(Math.round(x0 + dx), 0, image.width - width);
  const top = clamp(Math.round(y0 + dy), 0, image.height - height);
  return [left, top, left + width, top + height];
}

/**
 * One edge goes to `to`, the other stays. Dragging past the fixed edge turns the box over, so
 * the pointer always holds the edge. `outward` is the direction to use when both coincide.
 */
function stretch(fixed: number, to: number, outward: 1 | -1, limit: number, min: number): [number, number] {
  const still = clamp(Math.round(fixed), 0, limit);
  let edge = clamp(Math.round(to), 0, limit);
  if (Math.abs(edge - still) < min) {
    const direction = edge === still ? outward : Math.sign(edge - still);
    edge = still + direction * min;
    if (edge < 0 || edge > limit) edge = still - direction * min;
  }
  return edge < still ? [edge, still] : [still, edge];
}

/** `to` is where the dragged corner or edge should be. */
export function resizeBox([x0, y0, x1, y1]: Box, handle: Handle, to: Point, image: Size): Box {
  const min = minSide(image);
  let [left, right] = [x0, x1];
  let [top, bottom] = [y0, y1];
  if (handle.includes('w')) [left, right] = stretch(x1, to.x, -1, image.width, min);
  if (handle.includes('e')) [left, right] = stretch(x0, to.x, 1, image.width, min);
  if (handle.includes('n')) [top, bottom] = stretch(y1, to.y, -1, image.height, min);
  if (handle.includes('s')) [top, bottom] = stretch(y0, to.y, 1, image.height, min);
  return wholePixels([left, top, right, bottom]);
}

/** A new box between two points. */
export function drawBox(from: Point, to: Point, image: Size): Box {
  const min = minSide(image);
  const [left, right] = stretch(from.x, to.x, 1, image.width, min);
  const [top, bottom] = stretch(from.y, to.y, 1, image.height, min);
  return [left, top, right, bottom];
}

/** For the number fields: position first, then size within what is left of the image. */
export function placeBox(left: number, top: number, width: number, height: number, image: Size): Box {
  const min = minSide(image);
  const x0 = clamp(Math.round(left), 0, image.width - min);
  const y0 = clamp(Math.round(top), 0, image.height - min);
  return [
    x0,
    y0,
    x0 + clamp(Math.round(width), min, image.width - x0),
    y0 + clamp(Math.round(height), min, image.height - y0),
  ];
}

/** A new box in the middle of what is on screen, for working without a mouse. */
export function centredBox(centre: Point, side: number, image: Size): Box {
  const length = clamp(Math.round(side), minSide(image), Math.min(image.width, image.height));
  return moveBox([0, 0, length, length], centre.x - length / 2, centre.y - length / 2, image);
}

const wholePixels = (box: Box): Box => box.map(Math.round) as Box;
