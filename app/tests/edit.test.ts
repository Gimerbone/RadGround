import { describe, expect, it } from 'vitest';
import { dragDisplay, isNeutral, NEUTRAL, transfer } from '../src/lib/display';
import { centredBox, drawBox, HANDLES, minSide, moveBox, placeBox, resizeBox } from '../src/lib/edit';
import { isInside, type Box } from '../src/lib/geometry';
import { clampView, toImage, toScreen } from '../src/lib/viewport';

const image = { width: 2336, height: 2836 };
const box: Box = [312, 1804, 905, 2410];
const MIN = minSide(image);

function valid(b: Box) {
  expect(b.every(Number.isInteger)).toBe(true);
  expect(isInside(b, image.width, image.height)).toBe(true);
}

describe('move', () => {
  it('keeps the size and lands on whole pixels', () => {
    expect(moveBox(box, 10.4, -20.6, image)).toEqual([322, 1783, 915, 2389]);
    const moved = moveBox([10.3, 20.7, 110.9, 90.2], 5, 5, image);
    valid(moved);
    expect([moved[2] - moved[0], moved[3] - moved[1]]).toEqual([101, 70]);
  });

  it('stops at every edge', () => {
    expect(moveBox(box, -1e6, -1e6, image)).toEqual([0, 0, 593, 606]);
    expect(moveBox(box, 1e6, 1e6, image)).toEqual([2336 - 593, 2836 - 606, 2336, 2836]);
    expect(moveBox([-5, -5, 5000, 5000], 3, 3, image)).toEqual([0, 0, 2336, 2836]);
  });
});

describe('resize', () => {
  it('moves only the edges the handle holds', () => {
    const to = { x: 1000, y: 2500 };
    expect(resizeBox(box, 'e', to, image)).toEqual([312, 1804, 1000, 2410]);
    expect(resizeBox(box, 's', to, image)).toEqual([312, 1804, 905, 2500]);
    expect(resizeBox(box, 'se', to, image)).toEqual([312, 1804, 1000, 2500]);
    expect(resizeBox(box, 'nw', { x: 100.4, y: 1700.6 }, image)).toEqual([100, 1701, 905, 2410]);
    expect(resizeBox(box, 'ne', { x: 1000, y: 1700 }, image)).toEqual([312, 1700, 1000, 2410]);
    expect(resizeBox(box, 'sw', { x: 100, y: 2500 }, image)).toEqual([100, 1804, 905, 2500]);
  });

  it('turns over when dragged across the opposite edge', () => {
    expect(resizeBox(box, 'w', { x: 1200, y: 0 }, image)).toEqual([905, 1804, 1200, 2410]);
    expect(resizeBox(box, 'e', { x: 100, y: 0 }, image)).toEqual([100, 1804, 312, 2410]);
    expect(resizeBox(box, 'nw', { x: 1200, y: 2600 }, image)).toEqual([905, 2410, 1200, 2600]);
  });

  it('is never too small, on either side of the fixed edge', () => {
    expect(resizeBox(box, 'e', { x: 312, y: 0 }, image)).toEqual([312, 1804, 312 + MIN, 2410]);
    expect(resizeBox(box, 'e', { x: 311, y: 0 }, image)).toEqual([312 - MIN, 1804, 312, 2410]);
    expect(resizeBox(box, 'w', { x: 905, y: 0 }, image)).toEqual([905 - MIN, 1804, 905, 2410]);
  });

  it('stays inside, also when the minimum does not fit at the edge', () => {
    const corner: Box = [2300, 2800, 2336, 2836];
    expect(resizeBox(corner, 'w', { x: 1e9, y: 0 }, image)).toEqual([2336 - MIN, 2800, 2336, 2836]);
    for (const handle of HANDLES) {
      for (const x of [-1e9, 0, 311.5, 700.2, 2336, 1e9]) {
        for (const y of [-1e9, 0, 1804, 2410.5, 2836, 1e9]) {
          const next = resizeBox(box, handle, { x, y }, image);
          valid(next);
          expect(next[2] - next[0]).toBeGreaterThanOrEqual(MIN);
          expect(next[3] - next[1]).toBeGreaterThanOrEqual(MIN);
        }
      }
    }
  });

  it('gives the same box at any zoom for the same place in the picture', () => {
    const target = { x: 1200, y: 2600 };
    const frame = { width: 900, height: 600, dpr: 1.25 };
    const results = [1, 2.5, 9].map((zoom) => {
      const view = clampView({ zoom, cx: 1100, cy: 2300 }, image, frame);
      return resizeBox(box, 'se', toImage(toScreen(target, view, image, frame), view, image, frame), image);
    });
    expect(new Set(results.map(String)).size).toBe(1);
    expect(results[0]).toEqual([312, 1804, 1200, 2600]);
  });
});

describe('new boxes', () => {
  it('can be drawn in any direction', () => {
    const [a, b] = [{ x: 100.2, y: 200.7 }, { x: 400, y: 50 }];
    expect(drawBox(a, b, image)).toEqual([100, 50, 400, 201]);
    expect(drawBox(b, a, image)).toEqual([100, 50, 400, 201]);
  });

  it('stay inside and large enough', () => {
    valid(drawBox({ x: 2336, y: 2836 }, { x: 5000, y: 5000 }, image));
    valid(drawBox({ x: -50, y: -50 }, { x: -10, y: -10 }, image));
    valid(centredBox({ x: 0, y: 0 }, 1, image));
    valid(centredBox({ x: 1000, y: 1000 }, 1e6, image));
  });

  it('typed numbers are kept inside', () => {
    expect(placeBox(100, 200, 300, 400, image)).toEqual([100, 200, 400, 600]);
    valid(placeBox(-10, 1e6, 1e6, 0, image));
    expect(placeBox(100, 200, 1e6, 0, image)).toEqual([100, 200, 2336, 200 + MIN]);
  });

  it('works on a picture smaller than the minimum', () => {
    expect(drawBox({ x: 0, y: 0 }, { x: 1, y: 1 }, { width: 2, height: 3 })).toEqual([0, 0, 2, 2]);
  });
});

describe('brightness and contrast', () => {
  const at = (value: number, d: Parameters<typeof transfer>[0]) => transfer(d).slope * value + transfer(d).intercept;

  it('changes nothing at first', () => {
    expect(transfer(NEUTRAL)).toEqual({ slope: 1, intercept: 0 });
    expect(isNeutral(NEUTRAL)).toBe(true);
  });

  it('inverts black and white', () => {
    expect(at(0, { ...NEUTRAL, invert: true })).toBe(1);
    expect(at(1, { ...NEUTRAL, invert: true })).toBe(0);
  });

  it('right is more contrast, up is brighter, and both have limits', () => {
    const more = dragDisplay(NEUTRAL, 100, -100);
    expect(at(0.9, more) - at(0.1, more)).toBeGreaterThan(0.8);
    expect(at(0.5, more)).toBeGreaterThan(0.5);
    expect(dragDisplay(NEUTRAL, 1e6, 1e6)).toMatchObject({ contrast: 1, brightness: -1 });
  });
});
