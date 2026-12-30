/**
 * One colour for each kind of finding, the same on the film and in every list.
 *
 * Chosen by a search over all colours that are bright enough on a dark film, so that the kinds that
 * doctors marked together most often differ most, also for people who see red and green alike.
 * Fourteen colours cannot all be far apart, so the number and the name always stand with a box.
 */
import type { Label } from './contracts';

export const COLORS: Record<Label, string> = {
  'Aortic enlargement': '#f44896',
  Atelectasis: '#f583d3',
  Calcification: '#fed27c',
  Cardiomegaly: '#ffa673',
  Consolidation: '#9abc07',
  ILD: '#a97dc6',
  Infiltration: '#1adaa2',
  'Lung Opacity': '#eaf019',
  'Nodule/Mass': '#56e3ff',
  'Other lesion': '#94fecb',
  'Pleural effusion': '#849fff',
  'Pleural thickening': '#ce44ff',
  Pneumothorax: '#f97879',
  'Pulmonary fibrosis': '#a89213',
};
