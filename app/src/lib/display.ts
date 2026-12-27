/** How the film looks. Display only: neither the file nor any box changes. */
export interface Display {
  /** -1 to 1. */
  brightness: number;
  /** -1 to 1, 0 is as delivered. */
  contrast: number;
  invert: boolean;
}

export const NEUTRAL: Display = { brightness: 0, contrast: 0, invert: false };

const clamp = (value: number) => Math.round(Math.min(Math.max(value, -1), 1) * 100) / 100;

export const isNeutral = (d: Display) => d.brightness === 0 && d.contrast === 0 && !d.invert;

/** Dragging right gives more contrast, dragging up more light. 400 screen pixels go from 0 to the limit. */
export const dragDisplay = (d: Display, dx: number, dy: number): Display => ({
  ...d,
  brightness: clamp(d.brightness - dy / 400),
  contrast: clamp(d.contrast + dx / 400),
});

/** The straight line that maps a grey value of the picture (0 to 1) to one on screen. */
export function transfer({ brightness, contrast, invert }: Display): { slope: number; intercept: number } {
  const slope = Math.exp(contrast * 2);
  const intercept = 0.5 - 0.5 * slope + brightness * 0.7;
  return invert ? { slope: -slope, intercept: 1 - intercept } : { slope, intercept };
}
