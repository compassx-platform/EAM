import { useRef, type KeyboardEvent, type PointerEvent } from 'react';
import { BOX_NAMES, headerHeight, LINE_PX, nudge, placeOf, reshape, type Grip } from '../../lib/headerBoxes';
import type { HeaderValues } from '../../lib/headerFields';
import type { HeaderFit } from '../../lib/headerFit';
import { PX_PER_MM } from '../../lib/printPages';
import type { HeaderDesign, HeaderBox, HeaderBoxPlace } from '../../types';
import { ScaledHeaderBand } from './HeaderBand';

/** A click moves the mouse a little. Only a longer move is a drag. */
const DRAG_PX = 3;

const CORNERS: Array<{ grip: Grip; place: string }> = [
  { grip: 'nw', place: '-left-[5px] -top-[5px] cursor-nwse-resize' },
  { grip: 'ne', place: '-right-[5px] -top-[5px] cursor-nesw-resize' },
  { grip: 'sw', place: '-bottom-[5px] -left-[5px] cursor-nesw-resize' },
  { grip: 'se', place: '-bottom-[5px] -right-[5px] cursor-nwse-resize' },
];

/** The header as it prints, with a frame over each box to move and resize it. */
export function HeaderCanvas({ header, values, fit, widthMm, widthPx, selectedId, onSelect, onChange }: {
  header: HeaderDesign;
  values: HeaderValues;
  fit: HeaderFit;
  widthMm: number;
  widthPx: number;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onChange: (items: HeaderBox[]) => void;
}) {
  const drag = useRef<{ id: string; grip: Grip; startX: number; startY: number; from: HeaderBoxPlace; moved: boolean } | null>(null);
  const pxPerMm = widthPx / widthMm;
  /** The boxes start inside the line around the header. */
  const edge = header.lines === 'box' ? (LINE_PX[header.line_style] / PX_PER_MM) * pxPerMm : 0;

  const place = (id: string, next: HeaderBoxPlace) => {
    onChange(header.items.map((item) => (item.id === id ? { ...item, ...next } : item)));
  };

  const begin = (item: HeaderBox, grip: Grip) => (event: PointerEvent<HTMLElement>) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { id: item.id, grip, startX: event.clientX, startY: event.clientY, from: placeOf(item), moved: false };
    onSelect(item.id);
  };

  const track = (event: PointerEvent<HTMLElement>) => {
    const active = drag.current;
    if (!active) return;
    const dx = event.clientX - active.startX;
    const dy = event.clientY - active.startY;
    if (!active.moved && Math.hypot(dx, dy) < DRAG_PX) return;
    active.moved = true;
    place(active.id, reshape(active.from, active.grip, (dx / widthPx) * 100, dy / pxPerMm, header.height_mm));
  };

  const finish = () => { drag.current = null; };

  const onKeyDown = (item: HeaderBox) => (event: KeyboardEvent) => {
    if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault();
      onChange(header.items.filter((other) => other.id !== item.id));
      onSelect(null);
      return;
    }
    const next = nudge(placeOf(item), event.key, header.height_mm);
    if (!next) return;
    event.preventDefault();
    place(item.id, next);
  };

  return (
    <div
      className="relative select-none"
      style={{ width: widthPx, height: headerHeight(header) * pxPerMm, touchAction: 'none' }}
      onPointerDown={() => onSelect(null)}
      onPointerMove={track}
      onPointerUp={finish}
      onPointerCancel={finish}
    >
      <div className="pointer-events-none">
        <ScaledHeaderBand header={header} values={values} fit={fit} widthMm={widthMm} widthPx={widthPx} />
      </div>
      <div className="absolute" style={{ top: edge, left: edge, right: edge }}>
        {header.items.map((item) => {
          const active = item.id === selectedId;
          const warn = fit[item.id]?.cut || (item.kind === 'ticks' && !values.choices[item.field_name || '']);
          return (
            <div
              key={item.id}
              role="button"
              tabIndex={0}
              aria-pressed={active}
              aria-label={`${BOX_NAMES[item.kind]} ${item.text || item.image_name || item.field_name || ''}`.trim()}
              onFocus={() => onSelect(item.id)}
              onKeyDown={onKeyDown(item)}
              onPointerDown={begin(item, 'move')}
              // A color box stays behind, so the words on it can still be picked.
              className={`absolute cursor-move focus:outline-none ${active ? (item.kind === 'block' ? '' : 'z-10') : 'hover:bg-gray-100/40'}`}
              style={{
                left: `${item.x}%`,
                top: item.y * pxPerMm,
                width: `${item.w}%`,
                height: item.h * pxPerMm,
                outline: active ? '2px solid #2563eb' : warn ? '1px dashed #d97706' : '1px dashed #d1d5db',
              }}
            >
              {active && CORNERS.map(({ grip, place: at }) => (
                <span key={grip} data-grip={grip} onPointerDown={begin(item, grip)} className={`absolute z-20 h-2.5 w-2.5 border border-blue-600 bg-white ${at}`} />
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
