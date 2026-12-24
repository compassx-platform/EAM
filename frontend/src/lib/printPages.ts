import type { ReportBlock } from '../types';

export type PaperSize = 'a4' | 'letter';
export type PageOrientation = 'portrait' | 'landscape';

/** Shared margin, the way one master page sets the edge for every print view. */
export const MARGIN_MM = 12;
const FOOTER_MM = 10;
const HEADER_BAND_MM = 22;
/** The space between a free-form header and the report. */
export const HEADER_GAP_MM = 3.2;
export const PX_PER_MM = 96 / 25.4;
const FOOTER_BAND_MM = 18;
/** One composer row, in millimetres, so a page edge lines up with the grid. */
export const ROW_MM = 8;
const TABLE_CHROME = 2;

export interface PaperMm {
  width: number;
  height: number;
}

export function paperMm(size: PaperSize, orientation: PageOrientation): PaperMm {
  const base = size === 'letter' ? { width: 216, height: 279 } : { width: 210, height: 297 };
  return orientation === 'landscape' ? { width: base.height, height: base.width } : base;
}

/** A header taller than the usual band leaves fewer rows for the body. */
export function bodyRows(size: PaperSize, orientation: PageOrientation, hasHeader: boolean, hasFooter = false, headerMm = 0): number {
  const sheet = paperMm(size, orientation);
  const header = hasHeader ? Math.max(HEADER_BAND_MM, headerMm) : 0;
  const footer = hasFooter ? FOOTER_BAND_MM : FOOTER_MM;
  const inner = sheet.height - MARGIN_MM * 2 - header - footer;
  return Math.max(4, Math.floor(inner / ROW_MM));
}

export interface FlowBlock extends ReportBlock {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface PrintPageSlice {
  blocks: FlowBlock[];
}

interface Strip {
  blocks: FlowBlock[];
  top: number;
  bottom: number;
}

function asFlow(blocks: ReportBlock[]): FlowBlock[] {
  return blocks.map((block) => ({
    ...block,
    x: block.x ?? 0,
    y: block.y ?? 0,
    w: block.w ?? 12,
    h: block.h ?? 1,
  }));
}

function strips(blocks: FlowBlock[]): Strip[] {
  const sorted = [...blocks].sort((a, b) => a.y - b.y || a.x - b.x);
  const grouped: Strip[] = [];
  for (const block of sorted) {
    const last = grouped[grouped.length - 1];
    if (last && block.y < last.bottom) {
      last.blocks.push(block);
      last.bottom = Math.max(last.bottom, block.y + block.h);
    } else {
      grouped.push({ blocks: [block], top: block.y, bottom: block.y + block.h });
    }
  }
  return grouped;
}

function tableHeight(block: FlowBlock): number {
  return Math.max(block.h, TABLE_CHROME + (block.row_count || 5));
}

/**
 * Pack body blocks onto pages. Header and footer blocks are not included; they
 * repeat outside the body. A section marked page_break starts a page. A block that
 * fits stays whole. A table that does not fit is split between rows, and each
 * piece keeps its title.
 */
export function paginateBlocks(
  blocks: ReportBlock[],
  rowsPerPage: number,
): { pages: PrintPageSlice[]; breaks: number[] } {
  const flow = asFlow(blocks);
  const body = flow.filter((block) => block.kind !== 'header' && block.kind !== 'footer');
  const capacity = Math.max(rowsPerPage, TABLE_CHROME + 1);
  const pages: FlowBlock[][] = [];
  const breaks: number[] = [];
  let current: FlowBlock[] = [];
  let used = 0;

  const flush = () => {
    if (current.length === 0) return;
    pages.push(current);
    current = [];
    used = 0;
  };

  const place = (block: FlowBlock, y: number, h: number) => {
    current.push({ ...block, y, h });
    used = y + h;
  };

  const placeStrip = (strip: Strip) => {
    const height = strip.bottom - strip.top;
    const shift = used - strip.top;
    for (const block of strip.blocks) {
      current.push({ ...block, y: block.y + shift });
    }
    used += height;
  };

  for (const strip of strips(body)) {
    const startNew = strip.blocks.some((block) => block.kind === 'section' && block.page_break);
    if (startNew && current.length > 0) {
      breaks.push(strip.top);
      flush();
    }

    const only = strip.blocks.length === 1 ? strip.blocks[0] : null;
    if (only?.kind === 'table') {
      const height = tableHeight(only);
      const rows = only.row_count || 5;
      if (height <= capacity) {
        if (used > 0 && used + height > capacity) {
          breaks.push(only.y);
          flush();
        }
        place({ ...only, row_count: rows }, used, height);
        continue;
      }
      let remaining = rows;
      let consumed = 0;
      while (remaining > 0) {
        let room = capacity - used - TABLE_CHROME;
        if (room < 1) {
          if (current.length > 0) breaks.push(only.y + TABLE_CHROME + consumed);
          flush();
          room = capacity - TABLE_CHROME;
        }
        const take = Math.min(remaining, room);
        place(
          { ...only, id: consumed === 0 ? only.id : `${only.id}:${consumed}`, row_count: take },
          used,
          TABLE_CHROME + take,
        );
        consumed += take;
        remaining -= take;
      }
      continue;
    }

    const height = strip.bottom - strip.top;
    if (used > 0 && used + height > capacity) {
      breaks.push(strip.top);
      flush();
    }
    placeStrip(strip);
  }

  if (current.length > 0 || pages.length === 0) pages.push(current);
  return { pages: pages.map((page) => ({ blocks: page })), breaks };
}
