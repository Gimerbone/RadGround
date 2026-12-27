import { describe, expect, it } from 'vitest';
import type { Box } from '../src/lib/geometry';
import {
  actualZoom,
  boxToScreen,
  clampView,
  fitView,
  magnification,
  panBy,
  reveal,
  toImage,
  toScreen,
  zoomAt,
  zoomRange,
} from '../src/lib/viewport';

const image = { width: 2336, height: 2836 };
const frames = [
  { width: 800, height: 700, dpr: 1 },
  { width: 1500, height: 400, dpr: 1.25 },
  { width: 300, height: 900, dpr: 1.5 },
];
const close = (a: { x: number; y: number }, b: { x: number; y: number }) => {
  expect(a.x).toBeCloseTo(b.x, 6);
  expect(a.y).toBeCloseTo(b.y, 6);
};

describe.each(frames)('frame $width x $height at $dpr', (frame) => {
  const zoomed = clampView({ zoom: 3, cx: 700, cy: 2000 }, image, frame);

  it('fits the whole picture, centred', () => {
    const r = boxToScreen([0, 0, image.width, image.height], fitView(image), image, frame);
    expect(r.width / r.height).toBeCloseTo(image.width / image.height, 6);
    expect(r.width).toBeLessThanOrEqual(frame.width + 1e-6);
    expect(r.height).toBeLessThanOrEqual(frame.height + 1e-6);
    expect(r.x).toBeCloseTo((frame.width - r.width) / 2, 6);
    expect(r.y).toBeCloseTo((frame.height - r.height) / 2, 6);
  });

  it('a box keeps its place in the picture', () => {
    const box: Box = [312, 1804, 905, 2410];
    for (const view of [fitView(image), zoomed]) {
      const picture = boxToScreen([0, 0, image.width, image.height], view, image, frame);
      const r = boxToScreen(box, view, image, frame);
      expect((r.x - picture.x) / picture.width).toBeCloseTo(312 / 2336, 9);
      expect((r.y - picture.y) / picture.height).toBeCloseTo(1804 / 2836, 9);
      expect(r.width / picture.width).toBeCloseTo((905 - 312) / 2336, 9);
      expect(r.height / picture.height).toBeCloseTo((2410 - 1804) / 2836, 9);
    }
  });

  it('screen and image convert back and forth', () => {
    const p = { x: 123.4, y: 2500 };
    close(toImage(toScreen(p, zoomed, image, frame), zoomed, image, frame), p);
  });

  it('zooming keeps the point under the cursor', () => {
    const start = clampView({ zoom: 4, cx: 1168, cy: 1418 }, image, frame);
    const anchor = { x: frame.width * 0.6, y: frame.height * 0.45 };
    const next = zoomAt(start, 1.5, anchor, image, frame);
    expect(next.zoom).toBe(6);
    close(toImage(anchor, next, image, frame), toImage(anchor, start, image, frame));
  });

  it('dragging moves the picture with the pointer', () => {
    const start = clampView({ zoom: 6, cx: 1168, cy: 1418 }, image, frame);
    const p = { x: 1168, y: 1418 };
    const before = toScreen(p, start, image, frame);
    close(toScreen(p, panBy(start, 30, -20, image, frame), image, frame), { x: before.x + 30, y: before.y - 20 });
  });

  it('cannot lose the picture', () => {
    const far = panBy(zoomed, 1e6, -1e6, image, frame);
    const r = boxToScreen([0, 0, image.width, image.height], far, image, frame);
    expect(r.x).toBeLessThan(frame.width / 2);
    expect(r.x + r.width).toBeGreaterThan(frame.width / 2);
    expect(zoomAt(fitView(image), 0.01, { x: 0, y: 0 }, image, frame).zoom).toBe(zoomRange(image, frame).min);
    expect(zoomAt(zoomed, 1e3, { x: 0, y: 0 }, image, frame).zoom).toBe(zoomRange(image, frame).max);
  });

  it('100% puts one image pixel on one monitor pixel', () => {
    const view = { ...fitView(image), zoom: actualZoom(image, frame) };
    expect(magnification(clampView(view, image, frame), image, frame)).toBeCloseTo(1, 9);
  });

  it('reveal brings a box into sight, and leaves the view alone when it already is', () => {
    const box: Box = [1600, 500, 1650, 560];
    const view = reveal(box, zoomed, image, frame);
    const r = boxToScreen(box, view, image, frame);
    expect(r.x).toBeGreaterThanOrEqual(0);
    expect(r.y).toBeGreaterThanOrEqual(0);
    expect(r.x + r.width).toBeLessThanOrEqual(frame.width);
    expect(r.y + r.height).toBeLessThanOrEqual(frame.height);
    expect(view.zoom).toBe(zoomed.zoom);
    expect(reveal(box, view, image, frame)).toEqual(view);
  });
});

it('a picture smaller than the frame can still be shown at 100%', () => {
  const small = { width: 200, height: 200 };
  const frame = { width: 1000, height: 800, dpr: 1 };
  const view = clampView({ ...fitView(small), zoom: actualZoom(small, frame) }, small, frame);
  expect(magnification(view, small, frame)).toBeCloseTo(1, 9);
});
