import { useLayoutEffect, useRef, type CSSProperties } from 'react';
import { headerHeight, innerHeight, LINE_PX } from '../../lib/headerBoxes';
import { fillFields, type HeaderChoice, type HeaderValues } from '../../lib/headerFields';
import { fitWords, LINE_HEIGHT, linesIn, TIGHT_LINE_HEIGHT, type BoxFit, type HeaderFit } from '../../lib/headerFit';
import { PX_PER_MM } from '../../lib/printPages';
import type { HeaderBox, HeaderDesign, HeaderLine } from '../../types';

const JUSTIFY = { left: 'flex-start', center: 'center', right: 'flex-end' } as const;

interface HeaderBandProps {
  header: HeaderDesign;
  /** What each field in the text prints. */
  values: HeaderValues;
  /** The boxes whose words print smaller, so they stay inside. */
  fit?: HeaderFit;
}

function wordStyle(item: HeaderBox, fit: BoxFit | undefined): CSSProperties {
  return {
    width: '100%',
    margin: 0,
    fontSize: `${fit?.font_pt ?? item.font_pt ?? 10}pt`,
    fontWeight: item.bold ? 600 : 400,
    lineHeight: fit ? TIGHT_LINE_HEIGHT : LINE_HEIGHT,
    textAlign: item.align,
    whiteSpace: 'pre-wrap',
    overflowWrap: 'anywhere',
  };
}

/** The choices of a field, with the record's own ticked. A record without the field has none. */
function TickList({ item, choices, fit }: { item: HeaderBox; choices: HeaderChoice[]; fit: BoxFit | undefined }) {
  const after = item.tick_side === 'right';
  return (
    <div
      data-words={item.id}
      style={{
        ...wordStyle(item, fit),
        display: 'grid',
        gridTemplateColumns: `repeat(${item.columns ?? 1}, minmax(0, 1fr))`,
        gap: '0.6mm 3mm',
        // When some choices do not fit, the first ones stay whole.
        alignSelf: fit?.cut ? 'flex-start' : undefined,
      }}
    >
      {choices.map((choice) => (
        <div key={choice.label} style={{ display: 'flex', gap: '1.5mm', flexDirection: after ? 'row-reverse' : 'row', justifyContent: after ? 'space-between' : undefined }}>
          <span style={{ flex: 'none', display: 'flex', alignItems: 'center', justifyContent: 'center', width: '1.1em', height: '1.1em', marginTop: '0.1em', border: '1px solid currentColor', lineHeight: 1 }}>
            {choice.ticked ? '✓' : ''}
          </span>
          <span>{choice.label}</span>
        </div>
      ))}
    </div>
  );
}

function drawnLine({ line_style, line_color }: HeaderLine): string {
  return `${LINE_PX[line_style]}px ${line_style === 'double' ? 'double' : 'solid'} ${line_color || '#1f2937'}`;
}

/** Each side on its own: with a shorthand, React can drop one line when only the others change. */
function sides(line: string, top: boolean, right: boolean, bottom: boolean, left: boolean): CSSProperties {
  return {
    borderTop: top ? line : undefined,
    borderRight: right ? line : undefined,
    borderBottom: bottom ? line : undefined,
    borderLeft: left ? line : undefined,
  };
}

/** The color and the line of a box, and how far its words stay away from them. */
function boxLook(item: HeaderBox): CSSProperties {
  const around = item.line === 'around';
  const beside = around || item.line === 'left' || item.line === 'right';
  return {
    backgroundColor: item.fill,
    color: item.color,
    ...sides(drawnLine(item), around || item.line === 'above', around || item.line === 'right', around || item.line === 'below', around || item.line === 'left'),
    padding: item.kind !== 'image' && (item.fill || beside) ? '0 1.5mm' : undefined,
  };
}

/** Words that are still too long at the smallest size end with three dots, which need room after the last word. */
function cutStyle(item: HeaderBox, fit: BoxFit): CSSProperties {
  return {
    display: '-webkit-box',
    WebkitBoxOrient: 'vertical',
    WebkitLineClamp: linesIn(item, fit.font_pt),
    overflow: 'hidden',
    paddingRight: item.align === 'left' ? undefined : '1em',
    paddingLeft: item.align === 'center' ? '1em' : undefined,
  };
}

function BoxContent({ item, values, fit }: { item: HeaderBox; values: HeaderValues; fit: BoxFit | undefined }) {
  if (item.kind === 'text') {
    return <p data-words={item.id} style={{ ...wordStyle(item, fit), ...(fit?.cut ? cutStyle(item, fit) : {}) }}>{fillFields(item.text || '', values)}</p>;
  }
  if (item.kind === 'ticks') return <TickList item={item} choices={values.choices[item.field_name || ''] || []} fit={fit} />;
  if (item.kind === 'image' && item.image) {
    return (
      <img
        src={item.image}
        alt={item.image_name || 'Header image'}
        decoding="sync"
        style={{ height: `${innerHeight(item)}mm`, maxWidth: '100%', objectFit: 'contain', objectPosition: item.align }}
      />
    );
  }
  return null;
}

/**
 * A free-form header. The editor and the printed page both draw it with this component,
 * so what is designed is what is printed. Sizes are in millimetres and points, never in
 * screen units.
 *
 * Every box shares one grid cell and is pushed into place by its margins. A box never grows:
 * whatever the record holds, nothing leaves its box, and so nothing leaves the header.
 */
export function HeaderBand({ header, values, fit = {} }: HeaderBandProps) {
  const around = header.lines === 'box';
  return (
    <div
      style={{
        display: 'grid',
        gridTemplateColumns: 'minmax(0, 1fr)',
        alignItems: 'start',
        minHeight: `${header.height_mm}mm`,
        color: '#111827',
        ...sides(drawnLine(header), around, around, around || header.lines === 'below', around),
        // Browsers leave colors out of a print unless the page insists.
        printColorAdjust: 'exact',
        WebkitPrintColorAdjust: 'exact',
      }}
    >
      {header.items.map((item) => (
        <div
          key={item.id}
          style={{
            gridArea: '1 / 1',
            marginLeft: `${item.x}%`,
            marginTop: `${item.y}mm`,
            width: `${item.w}%`,
            height: `${item.h}mm`,
            overflow: 'hidden',
            boxSizing: 'border-box',
            display: 'flex',
            alignItems: 'center',
            justifyContent: JUSTIFY[item.align],
            ...boxLook(item),
          }}
        >
          <BoxContent item={item} values={values} fit={fit[item.id]} />
        </div>
      ))}
    </div>
  );
}

/**
 * Draws the header out of sight at its own sizes, and reports which words must print smaller.
 * The pages that are not on screen cannot be measured, so all of them share this answer.
 * Page numbers are measured at two digits.
 */
export function HeaderMeasure({ header, values, widthMm, onFit }: Omit<HeaderBandProps, 'fit'> & {
  widthMm: number;
  onFit: (fit: HeaderFit) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const known = useRef('');

  useLayoutEffect(() => {
    if (!ref.current) return;
    const fit = fitWords(ref.current, header);
    const answer = JSON.stringify(fit);
    if (answer === known.current) return;
    known.current = answer;
    onFit(fit);
  });

  return (
    <div aria-hidden="true" style={{ position: 'absolute', top: 0, left: 0, width: 0, height: 0, overflow: 'hidden', visibility: 'hidden' }}>
      <div ref={ref} style={{ width: `${widthMm}mm` }}>
        <HeaderBand header={header} values={{ ...values, page: '88', pages: '88' }} />
      </div>
    </div>
  );
}

/** The header at its printed proportions, shrunk or grown to fit a preview. */
export function ScaledHeaderBand({ widthMm, widthPx, ...band }: HeaderBandProps & {
  widthMm: number;
  widthPx: number;
}) {
  const scale = widthPx / (widthMm * PX_PER_MM);
  return (
    <div style={{ width: widthPx, height: headerHeight(band.header) * PX_PER_MM * scale }}>
      <div style={{ width: `${widthMm}mm`, transform: `scale(${scale})`, transformOrigin: 'top left' }}>
        <HeaderBand {...band} />
      </div>
    </div>
  );
}
