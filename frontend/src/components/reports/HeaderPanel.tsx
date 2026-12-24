import { useState, type ReactNode } from 'react';
import { ImagePlus, ListChecks, Square, Trash2, Type } from 'lucide-react';
import { BOX_NAMES, fits, freeSpot, lowestEdge, MAX_BOXES, MAX_HEIGHT_MM, MIN_HEIGHT_MM, placeOf } from '../../lib/headerBoxes';
import { fieldLabel, type FieldGroup, type HeaderValues } from '../../lib/headerFields';
import type { HeaderFit } from '../../lib/headerFit';
import type { EntityField, HeaderBox, HeaderBoxPlace, HeaderDesign, HeaderLine, HeaderLineStyle } from '../../types';
import { InfoTooltip } from '../people/InfoTooltip';
import { AlignChoice, Choice, ColorInput, ImageButton, INPUT, newId, SizeAndBold, TextControls } from './headerControls';

const ADD = 'flex items-center gap-1 rounded-md border border-gray-200 px-2 py-1 text-[11px] text-gray-700 hover:bg-gray-50';
const PLACES: Array<{ key: keyof HeaderBoxPlace; label: string }> = [
  { key: 'x', label: 'Left, %' },
  { key: 'y', label: 'Top, mm' },
  { key: 'w', label: 'Width, %' },
  { key: 'h', label: 'Height, mm' },
];
const TICK_COLUMNS = [1, 2, 3, 4, 5, 6];
/** The room one tick box line needs at 9 pt. */
const TICK_LINE_MM = 5;

/** Width divided by height, so a new image box has the shape of its image. */
function imageRatio(src: string): Promise<number> {
  return new Promise((resolve) => {
    const image = new Image();
    image.onload = () => resolve(image.naturalWidth / image.naturalHeight || 1);
    image.onerror = () => resolve(1);
    image.src = src;
  });
}

/** Applies a number only while the box still fits. Anything else is dropped when the field is left. */
function PlaceInput({ label, value, accepts, onChange }: {
  label: string;
  value: number;
  accepts: (value: number) => boolean;
  onChange: (value: number) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <label className="block text-[11px] text-gray-500">
      {label}
      <input
        type="number"
        step={0.5}
        value={draft ?? value}
        onChange={(e) => {
          setDraft(e.target.value);
          const next = Math.round(Number(e.target.value) * 10) / 10;
          if (e.target.value.trim() && accepts(next)) onChange(next);
        }}
        onBlur={() => setDraft(null)}
        className={INPUT}
      />
    </label>
  );
}

/** Where a line goes. Its style and color show up once there is a line. */
function LineControls({ label, where, line, onChange, children }: {
  label: string;
  where: { value: string; onChange: (value: string) => void };
  line: HeaderLine;
  onChange: (patch: Partial<HeaderLine>) => void;
  children: ReactNode;
}) {
  return (
    <>
      <label className="block text-[11px] text-gray-500">
        {label}
        <select value={where.value} onChange={(e) => where.onChange(e.target.value)} className={INPUT}>{children}</select>
      </label>
      {where.value !== 'none' && (
        <div className="grid grid-cols-2 gap-1.5">
          <label className="block text-[11px] text-gray-500">
            Line style
            <select value={line.line_style} onChange={(e) => onChange({ line_style: e.target.value as HeaderLineStyle })} className={INPUT}>
              <option value="thin">Thin</option>
              <option value="thick">Thick</option>
              <option value="double">Double</option>
            </select>
          </label>
          <ColorInput label="Line color" value={line.line_color} unset="Dark" shown="#1f2937" onChange={(line_color) => onChange({ line_color })} />
        </div>
      )}
    </>
  );
}

/** The settings of the header: height, lines, and the box picked on the page. */
export function HeaderPanel({ header, contentMm, values, fit, textFields, tickFields, selectedId, onSelect, onChange, onError }: {
  header: HeaderDesign;
  contentMm: number;
  values: HeaderValues;
  fit: HeaderFit;
  textFields: FieldGroup[];
  tickFields: EntityField[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onChange: (patch: Partial<HeaderDesign>) => void;
  onError: (message: string) => void;
}) {
  const item = header.items.find((box) => box.id === selectedId);
  const tight = item && fit[item.id];
  const smaller = tight && tight.font_pt < (item.font_pt ?? 10);
  const setItem = (patch: Partial<HeaderBox>) => {
    onChange({ items: header.items.map((box) => (box.id === selectedId ? { ...box, ...patch } : box)) });
  };

  const add = (box: Pick<HeaderBox, 'kind' | 'w' | 'h'> & Partial<HeaderBox>) => {
    const blocks = header.items.filter((other) => other.kind === 'block');
    const contents = header.items.filter((other) => other.kind !== 'block');
    const height_mm = Math.max(header.height_mm, box.h);
    // Color goes behind the words, so words may land on it.
    const spot = freeSpot(box.kind === 'block' ? header.items : contents, box.w, box.h, height_mm);
    const added: HeaderBox = { align: 'left', line: 'none', line_style: 'thin', ...box, ...spot, id: newId('box') };
    onChange({ items: box.kind === 'block' ? [...blocks, added, ...contents] : [...blocks, ...contents, added], height_mm });
    onSelect(added.id);
  };
  const addImage = async (image: string, image_name: string) => {
    const h = 15;
    const w = Math.min(50, Math.max(5, Math.round(((await imageRatio(image)) * h * 100) / contentMm)));
    add({ kind: 'image', image, image_name, w, h });
  };
  const addTicks = () => {
    const { field_name } = tickFields.find((field) => values.choices[field.field_name]) ?? tickFields[0];
    const lines = values.choices[field_name]?.length ?? 1;
    add({ kind: 'ticks', field_name, columns: 1, tick_side: 'left', font_pt: 9, w: 40, h: Math.min(MAX_HEIGHT_MM, Math.max(TICK_LINE_MM, lines * TICK_LINE_MM)) });
  };

  return (
    <>
      <LineControls
        label="Lines"
        where={{ value: header.lines, onChange: (lines) => onChange({ lines: lines as HeaderDesign['lines'] }) }}
        line={header}
        onChange={onChange}
      >
        <option value="box">Around the header</option>
        <option value="below">Below the header</option>
        <option value="none">None</option>
      </LineControls>
      <label className="block text-[11px] text-gray-500">
        Header height, {header.height_mm} mm
        <input
          type="range"
          min={MIN_HEIGHT_MM}
          max={MAX_HEIGHT_MM}
          value={header.height_mm}
          onChange={(e) => onChange({ height_mm: Math.max(Number(e.target.value), lowestEdge(header.items)) })}
          className="mt-1 w-full accent-gray-700"
        />
      </label>

      <div className="space-y-2 border-t border-gray-100 pt-3">
        <span className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-gray-700">
          Boxes
          <InfoTooltip text="Arrow keys move a box, Delete removes it" />
        </span>
        {header.items.length < MAX_BOXES && (
          <div className="grid grid-cols-2 gap-1.5">
            <button type="button" onClick={() => add({ kind: 'text', text: 'Text', font_pt: 10, w: 30, h: 8 })} className={ADD}>
              <Type className="h-3 w-3 text-gray-500" /> Text
            </button>
            <ImageButton onImage={(image, name) => void addImage(image, name)} onError={onError} className={ADD}>
              <ImagePlus className="h-3 w-3 text-gray-500" /> Image
            </ImageButton>
            <button type="button" title="A color or a line behind the other boxes" onClick={() => add({ kind: 'block', fill: '#d1d5db', w: 25, h: 10 })} className={ADD}>
              <Square className="h-3 w-3 text-gray-500" /> Color
            </button>
            {tickFields.length > 0 && (
              <button type="button" title="The choices of a field, with the record's own ticked" onClick={addTicks} className={ADD}>
                <ListChecks className="h-3 w-3 text-gray-500" /> Tick boxes
              </button>
            )}
          </div>
        )}
      </div>

      {!item && <p className="text-[11px] text-gray-500">Drag a box to move it. Pull a corner to resize it.</p>}

      {item && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <p className="text-[11px] font-bold uppercase tracking-wider text-gray-700">{BOX_NAMES[item.kind]}</p>
            <button
              type="button"
              title="Remove this box"
              onClick={() => {
                onChange({ items: header.items.filter((box) => box.id !== item.id) });
                onSelect(null);
              }}
              className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>

          {item.kind === 'text' && <TextControls key={item.id} content={item} fields={textFields} onChange={setItem} />}
          {item.kind === 'image' && (
            <ImageButton
              onImage={(image, image_name) => setItem({ image, image_name })}
              onError={onError}
              className="flex w-full min-w-0 items-center gap-1.5 rounded-md border border-gray-300 px-2 py-1.5 text-xs text-gray-700 hover:bg-gray-50"
            >
              <ImagePlus className="h-3.5 w-3.5 shrink-0 text-gray-500" />
              <span className="truncate">Replace {item.image_name || 'image'}</span>
            </ImageButton>
          )}
          {item.kind === 'ticks' && (
            <>
              <div className="flex items-end gap-1.5">
                <label className="block min-w-0 flex-1 text-[11px] text-gray-500">
                  Choices of
                  <select value={item.field_name} onChange={(e) => setItem({ field_name: e.target.value })} className={INPUT}>
                    {tickFields.map((field) => <option key={field.field_name} value={field.field_name}>{fieldLabel(field)}</option>)}
                  </select>
                </label>
                <span className="pb-2"><InfoTooltip text="Ticks come from the record when you print" /></span>
              </div>
              {!values.choices[item.field_name || ''] && (
                <p role="status" className="text-[11px] text-amber-800">This field has no choices yet. Add them to it in Forms.</p>
              )}
              <SizeAndBold content={item} onChange={setItem} />
              <div className="grid grid-cols-2 items-end gap-1.5">
                <label className="block text-[11px] text-gray-500">
                  Columns
                  <select value={item.columns ?? 1} onChange={(e) => setItem({ columns: Number(e.target.value) })} className={INPUT}>
                    {TICK_COLUMNS.map((count) => <option key={count} value={count}>{count}</option>)}
                  </select>
                </label>
                <div className="flex rounded-md bg-gray-100 p-0.5">
                  <Choice active={item.tick_side !== 'right'} title="Box before the words" onClick={() => setItem({ tick_side: 'left' })}>☐ A</Choice>
                  <Choice active={item.tick_side === 'right'} title="Box after the words" onClick={() => setItem({ tick_side: 'right' })}>A ☐</Choice>
                </div>
              </div>
            </>
          )}

          {tight && (tight.cut || smaller) && (
            <p role="status" className={`text-[11px] ${tight.cut ? 'text-amber-800' : 'text-gray-500'}`}>
              {tight.cut ? 'Too long for this box, so the end is cut. Make the box larger.' : `Prints at ${tight.font_pt} pt to stay inside the box.`}
            </p>
          )}
          {(item.kind === 'text' || item.kind === 'image') && <AlignChoice align={item.align} onChange={(align) => setItem({ align })} />}
          <div className="grid grid-cols-2 gap-1.5">
            {(item.kind === 'text' || item.kind === 'ticks') && (
              <ColorInput label="Text color" value={item.color} unset="Black" shown="#111827" onChange={(color) => setItem({ color })} />
            )}
            <ColorInput
              label="Fill"
              value={item.fill}
              unset="None"
              // Not white: picking the color a swatch already shows changes nothing, and white is a common fill.
              shown="#e5e7eb"
              // A color box with no color and no line would be nothing at all.
              fixed={item.kind === 'block' && item.line === 'none'}
              onChange={(fill) => setItem({ fill })}
            />
          </div>
          <LineControls
            label="Line"
            where={{
              value: item.line,
              onChange: (line) => setItem({ line: line as HeaderBox['line'], ...(item.kind === 'block' && line === 'none' ? { fill: item.fill ?? '#d1d5db' } : {}) }),
            }}
            line={item}
            onChange={setItem}
          >
            <option value="none">None</option>
            <option value="around">Around</option>
            <option value="above">Above</option>
            <option value="below">Below</option>
            <option value="left">Left side</option>
            <option value="right">Right side</option>
          </LineControls>

          <details>
            <summary className="cursor-pointer text-[11px] text-gray-500 hover:text-gray-800">Position and size</summary>
            <div className="mt-1 grid grid-cols-2 gap-1.5">
              {PLACES.map(({ key, label }) => (
                <PlaceInput
                  key={`${item.id}-${key}`}
                  label={label}
                  value={item[key]}
                  accepts={(value) => fits({ ...placeOf(item), [key]: value }, header.height_mm)}
                  onChange={(value) => setItem({ [key]: value })}
                />
              ))}
            </div>
          </details>
        </div>
      )}
    </>
  );
}
