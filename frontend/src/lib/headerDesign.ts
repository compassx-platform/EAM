import type { HeaderBox, HeaderDesign, ReportBlock } from '../types';
import { MAX_HEIGHT_MM } from './headerBoxes';
import { PX_PER_MM } from './printPages';

const PLAIN = { align: 'left', line: 'none', line_style: 'thin' } as const;
/** The room around the words of a cell, and the height of one line of them. */
const PAD_MM = 2.1;
const LINE_MM = 4.2;
/** About how many characters fit on one line of a cell, and of the larger title. */
const CELL_CHARS = 34;
const TITLE_CHARS = 22;

const tenth = (value: number) => Math.round(value * 10) / 10;
const linesOf = (text: string, chars: number) => text.split('\n').reduce((sum, line) => sum + Math.max(1, Math.ceil(line.length / chars)), 0);

/**
 * What a header block prints, as boxes that can be moved. Until its design is edited,
 * a header has only its three texts, and these boxes stand where those texts print.
 */
export function headerDesign(block: ReportBlock): HeaderDesign {
  if (block.design) return block.design;
  const [left, title, right] = [block.left, block.text, block.right].map((text) => (text || '').trim());
  const lines = Math.max(linesOf(left, CELL_CHARS), linesOf(right, CELL_CHARS), linesOf(title, TITLE_CHARS) * 1.5);
  const height_mm = Math.min(MAX_HEIGHT_MM, Math.round((lines * 16 + 16) / PX_PER_MM));
  const cell = (id: string, x: number, w: number, text: string, look: Partial<HeaderBox>): HeaderBox => ({
    ...PLAIN, id, x, w, y: 0, h: height_mm, line: 'left', ...(text ? { kind: 'text', text, ...look } : { kind: 'block' }),
  });
  const items = [
    cell('title', 33.3, 33.4, title, { align: 'center', font_pt: 12, bold: true }),
    cell('right', 66.7, 33.3, right, { font_pt: 9 }),
  ];
  if (left) {
    const h = Math.min(tenth(linesOf(left, CELL_CHARS) * LINE_MM), height_mm - PAD_MM);
    items.unshift({ ...PLAIN, id: 'left', kind: 'text', text: left, font_pt: 9, x: 1.1, y: PAD_MM, w: 31, h });
  }
  return { lines: 'box', line_style: 'thin', height_mm, items };
}
