/** Mirror of `patient_side`, `zone` and `check_box` in src/cxr/geometry.py. Keep in step. */

export type Side = 'kanan' | 'kiri' | 'tengah';
export type Zone = 'atas' | 'tengah' | 'bawah';
/** x0, y0, x1, y1 in ORIGINAL image pixels, origin top left. */
export type Box = [number, number, number, number];

const MIDLINE_MIN_SHARE = 0.1;

/** The PATIENT's side: the patient's right is on the left of the picture. */
export function patientSide([x0, , x1]: Box, width: number, midline?: number | null): Side {
  const middle = midline ?? width / 2;
  const leftOfPicture = (Math.min(x1, middle) - Math.min(x0, middle)) / (x1 - x0);
  if (MIDLINE_MIN_SHARE <= leftOfPicture && leftOfPicture <= 1 - MIDLINE_MIN_SHARE) return 'tengah';
  return leftOfPicture > 0.5 ? 'kanan' : 'kiri';
}

/** Third of the IMAGE height that holds the box centre. Approximate: not lung zones. */
export function zone([, y0, , y1]: Box, height: number): Zone {
  const centre = (y0 + y1) / 2 / height;
  if (centre < 1 / 3) return 'atas';
  return centre < 2 / 3 ? 'tengah' : 'bawah';
}

export function isInside([x0, y0, x1, y1]: Box, width: number, height: number): boolean {
  return 0 <= x0 && x0 < x1 && x1 <= width && 0 <= y0 && y0 < y1 && y1 <= height;
}
