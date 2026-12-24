import type { HeaderBox, HeaderBoxPlace, HeaderDesign, HeaderLine } from '../types';
import { PX_PER_MM } from './printPages';

/** The server checks the same limits, in backend/services/report_header.py. */
export const MAX_BOXES = 20;
export const MIN_HEIGHT_MM = 8;
export const MAX_HEIGHT_MM = 100;
const MIN_W = 2;
const MIN_H = 3;
const NUDGE = 0.5;
export const LINE_PX = { thin: 1, thick: 3, double: 5 } as const;

export const BOX_NAMES: Record<HeaderBox['kind'], string> = {
  text: 'Text box',
  image: 'Image box',
  block: 'Color box',
  ticks: 'Tick boxes',
};

/** The whole box, or one of its corners. */
export type Grip = 'move' | 'nw' | 'ne' | 'sw' | 'se';

const clamp = (value: number, low: number, high: number) => Math.min(Math.max(value, low), Math.max(low, high));

export function placeOf({ x, y, w, h }: HeaderBoxPlace): HeaderBoxPlace {
  return { x, y, w, h };
}

export function fits({ x, y, w, h }: HeaderBoxPlace, heightMm: number): boolean {
  return x >= 0 && y >= 0 && w >= MIN_W && h >= MIN_H && x + w <= 100 && y + h <= heightMm;
}

/** Where a box ends up after a drag, on whole steps and inside the header. */
export function reshape(from: HeaderBoxPlace, grip: Grip, dx: number, dy: number, heightMm: number): HeaderBoxPlace {
  if (grip === 'move') {
    return {
      ...from,
      x: clamp(Math.round(from.x + dx), 0, 100 - from.w),
      y: clamp(Math.round(from.y + dy), 0, heightMm - from.h),
    };
  }
  let left = from.x;
  let top = from.y;
  let right = from.x + from.w;
  let bottom = from.y + from.h;
  if (grip.endsWith('w')) left = clamp(Math.round(left + dx), 0, right - MIN_W);
  else right = clamp(Math.round(right + dx), left + MIN_W, 100);
  if (grip.startsWith('n')) top = clamp(Math.round(top + dy), 0, bottom - MIN_H);
  else bottom = clamp(Math.round(bottom + dy), top + MIN_H, heightMm);
  return { x: left, y: top, w: right - left, h: bottom - top };
}

/** One small step for an arrow key, or null for any other key. */
export function nudge(from: HeaderBoxPlace, key: string, heightMm: number): HeaderBoxPlace | null {
  const step = { ArrowLeft: [-NUDGE, 0], ArrowRight: [NUDGE, 0], ArrowUp: [0, -NUDGE], ArrowDown: [0, NUDGE] }[key];
  if (!step) return null;
  return {
    ...from,
    x: clamp(from.x + step[0], 0, 100 - from.w),
    y: clamp(from.y + step[1], 0, heightMm - from.h),
  };
}

const lineMm = ({ line_style }: HeaderLine) => LINE_PX[line_style] / PX_PER_MM;

/** The room inside a box, between the line above and the line below it. */
export function innerHeight(item: HeaderBox): number {
  const lines = item.line === 'around' ? 2 : item.line === 'above' || item.line === 'below' ? 1 : 0;
  return item.h - lines * lineMm(item);
}

/** The printed height of the header. The data of a record never changes it. */
export function headerHeight(header: HeaderDesign): number {
  const lines = header.lines === 'box' ? 2 : header.lines === 'below' ? 1 : 0;
  const lowest = Math.max(0, ...header.items.map((item) => item.y + item.h));
  return Math.max(header.height_mm, lowest + lines * lineMm(header));
}

/** The least height that still holds every box. */
export function lowestEdge(items: HeaderBox[]): number {
  return Math.max(MIN_HEIGHT_MM, ...items.map((item) => Math.ceil(item.y + item.h)));
}

/** The first place, from the top left, where a new box covers no other. */
export function freeSpot(items: HeaderBox[], w: number, h: number, heightMm: number): { x: number; y: number } {
  for (let y = 0; y + h <= heightMm; y += 1) {
    for (let x = 0; x + w <= 100; x += 1) {
      if (!items.some((item) => x < item.x + item.w && x + w > item.x && y < item.y + item.h && y + h > item.y)) return { x, y };
    }
  }
  return { x: 0, y: 0 };
}
