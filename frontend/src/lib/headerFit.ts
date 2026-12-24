import type { HeaderBox, HeaderDesign } from '../types';
import { innerHeight } from './headerBoxes';
import { PX_PER_MM } from './printPages';

/** Smaller words cannot be read on paper. */
const MIN_PT = 6;
const STEP_PT = 0.5;
const PX_PER_PT = 96 / 72;
/** Kept free above and below smaller words, so they do not touch the color or the line of their box. */
const GAP_PX = 2;
export const LINE_HEIGHT = 1.3;
/** Lines move closer together before their words get smaller. */
export const TIGHT_LINE_HEIGHT = 1.15;

/** The words of a box that do not fit at their own size: the size they print at, and whether even that is too large. */
export interface BoxFit {
  font_pt: number;
  cut: boolean;
}

/** Only the boxes that need it, by box id. */
export type HeaderFit = Record<string, BoxFit>;

const roomPx = (item: HeaderBox) => innerHeight(item) * PX_PER_MM + 0.5;

/** How many whole lines of words a box holds, once they are close together. */
export function linesIn(item: HeaderBox, font_pt: number): number {
  return Math.max(1, Math.floor(roomPx(item) / (font_pt * PX_PER_PT * TIGHT_LINE_HEIGHT)));
}

/** Finds, for each box in a drawn header, the largest size at which its words stay inside the box. */
export function fitWords(root: HTMLElement, header: HeaderDesign): HeaderFit {
  const fit: HeaderFit = {};
  const drawn = new Map([...root.querySelectorAll<HTMLElement>('[data-words]')].map((words) => [words.dataset.words, words]));
  for (const item of header.items) {
    const words = drawn.get(item.id);
    if (!words) continue;
    const own = item.font_pt ?? 10;
    const least = Math.min(own, MIN_PT);
    const gap = item.fill || item.line !== 'none' ? GAP_PX * 2 : 0;
    const fits = (pt: number, free = 0) => {
      words.style.fontSize = `${pt}pt`;
      return words.getBoundingClientRect().height + free <= roomPx(item);
    };
    // Paper can break a line a little earlier than the screen, so a little width is kept free.
    words.style.width = '98%';
    if (!fits(own)) {
      words.style.lineHeight = String(TIGHT_LINE_HEIGHT);
      let pt = own;
      while (pt > least && !fits(pt, gap)) pt = Math.max(least, pt - STEP_PT);
      fit[item.id] = { font_pt: pt, cut: !fits(pt) };
    }
    words.style.width = '100%';
    words.style.fontSize = `${own}pt`;
    words.style.lineHeight = String(LINE_HEIGHT);
  }
  return fit;
}
