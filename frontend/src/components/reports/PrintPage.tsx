import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Printer } from 'lucide-react';
import { api } from '../../api/client';
import { useCompassxProfile } from '../../lib/compassxSession';
import { headerHeight } from '../../lib/headerBoxes';
import { headerChoices } from '../../lib/headerChoices';
import { fillFields, printDate, type HeaderValues } from '../../lib/headerFields';
import type { HeaderFit } from '../../lib/headerFit';
import { linkedNames, recordHeaderValues } from '../../lib/headerRecord';
import { recordTitle, shortId, withShortIds } from '../../lib/recordTitle';
import { navigate } from '../../lib/router';
import { printPieces } from '../../lib/printValue';
import { bodyRows, HEADER_GAP_MM, MARGIN_MM, paginateBlocks, paperMm, ROW_MM, type PageOrientation, type PaperSize } from '../../lib/printPages';
import type { EntityField, EntityRecord, ReportBlock, ReportLayout, ResolvedList } from '../../types';
import { HeaderBand, HeaderMeasure } from './HeaderBand';

interface PrintPageProps {
  entityType: string;
  recordId: string;
  reportId: string;
}

function placedBlocks(blocks: ReportBlock[]) {
  let cursor = 0;
  return blocks.map((block) => {
    const h = block.h ?? (block.kind === 'heading' || block.kind === 'section' ? 1 : block.kind === 'header' ? 3 : block.kind === 'footer' ? 2 : block.kind === 'choices' || block.kind === 'table' ? 6 : block.kind === 'signoff' ? 4 : 2);
    const w = block.w ?? (block.kind === 'field' || block.kind === 'yes_no' ? 6 : 12);
    const x = block.x ?? 0;
    const y = block.y ?? cursor;
    cursor = Math.max(cursor, y + h);
    return { ...block, x, y, w, h };
  });
}

function FieldValue({ value }: { value: unknown }) {
  const pieces = printPieces(value);
  return (
    <div className="min-h-6 border-b border-gray-300 pb-1 text-sm text-gray-900">
      {pieces.map((piece, index) => piece.type === 'image' ? (
        <img key={index} src={piece.src} alt={piece.alt} className="mt-1 max-h-48 max-w-full" />
      ) : (
        <span key={index}>{piece.text}{index < pieces.length - 1 ? ', ' : ''}</span>
      ))}
    </div>
  );
}

function FieldBlock({ label, value }: { label: string; value: unknown }) {
  return (
    <div>
      <p className="text-[11px] font-medium uppercase tracking-wide text-gray-500">{label}</p>
      <FieldValue value={value} />
    </div>
  );
}

const designOf = (layout: ReportLayout | null) => layout?.blocks.find((block) => block.kind === 'header')?.design;

/**
 * Inside the CompassX portal, the person comes from the portal and nowhere else, so a
 * late sign-in never prints another name. On its own, EAM asks its own server.
 */
async function localUserName(): Promise<string> {
  if (window.parent !== window) return '';
  const user = await api.getCurrentUser().catch(() => null);
  return user?.display_name || user?.actor_id || '';
}

export function PrintPage({ entityType, recordId, reportId }: PrintPageProps) {
  const profile = useCompassxProfile();
  const [localName, setLocalName] = useState('');
  const [layout, setLayout] = useState<ReportLayout | null>(null);
  const [record, setRecord] = useState<EntityRecord | null>(null);
  const [fields, setFields] = useState<EntityField[]>([]);
  const [lists, setLists] = useState<Record<string, ResolvedList>>({});
  /** What the tick boxes of the header can show. */
  const [choices, setChoices] = useState<Record<string, string[]>>({});
  /** The names behind the ids of the linked records that the header prints. */
  const [names, setNames] = useState<Record<string, string>>({});
  const [linkedNumbers, setLinkedNumbers] = useState<Record<string, string>>({});
  /** Which words of the header print smaller. Null until the header has been measured. */
  const [headerFit, setHeaderFit] = useState<HeaderFit | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const [frameWidth, setFrameWidth] = useState(720);
  const frameRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [report, loaded, registry] = await Promise.all([
          api.getReport(reportId),
          api.getEntity(entityType, recordId),
          api.listFields(entityType),
        ]);
        if (!alive) return;
        if (report.entity_type !== entityType) {
          setError('This print view belongs to a different entity.');
          return;
        }
        const design = designOf(report);
        if (design) {
          const [linked, userName, offered] = await Promise.all([
            linkedNames(design, registry, loaded.entity),
            localUserName(),
            design.items.some((box) => box.kind === 'ticks') ? headerChoices(entityType, registry) : {},
          ]);
          if (!alive) return;
          setNames(linked);
          setLocalName(userName);
          setChoices(offered);
        }
        setLayout(report);
        setRecord(loaded.entity);
        setLinkedNumbers(loaded.linked_numbers || {});
        setFields(registry);
      } catch (err) {
        if (alive) setError(err instanceof Error ? err.message : 'The print view could not be opened.');
      }
    };
    void load();
    return () => {
      alive = false;
    };
  }, [entityType, recordId, reportId]);

  useEffect(() => {
    const keys = fields.map((field) => field.option_list_key).filter((key): key is string => Boolean(key));
    if (keys.length === 0) return;
    let alive = true;
    api.resolveLists(keys).then((result) => { if (alive) setLists(result.resolved); }).catch(() => undefined);
    return () => { alive = false; };
  }, [fields]);

  const labelFor = (name: string) => fields.find((field) => field.field_name === name)?.label || name;
  const valueFor = (name: string) => withShortIds(record?.custom_fields?.[name], linkedNumbers);
  const fieldFor = (name: string) => fields.find((field) => field.field_name === name);
  const optionsFor = (name: string): string[] => {
    const field = fieldFor(name);
    if (!field) return [];
    if (field.select_options?.length) return field.select_options;
    const list = field.option_list_key ? lists[field.option_list_key] : undefined;
    if (!list) return [];
    return list.items.map((item) => typeof item === 'string' ? item : item.label).filter(Boolean);
  };
  const design = designOf(layout);
  const measured = headerFit !== null;
  const plan = useMemo(() => {
    if (!layout || (design && !measured)) return null;
    const size: PaperSize = layout.paper_size === 'letter' ? 'letter' : 'a4';
    const direction: PageOrientation = layout.orientation === 'landscape' ? 'landscape' : 'portrait';
    const placed = placedBlocks(layout.blocks);
    const headers = placed.filter((block) => block.kind === 'header');
    const footers = placed.filter((block) => block.kind === 'footer');
    const rows = bodyRows(size, direction, headers.length > 0, footers.length > 0, design ? headerHeight(design) + HEADER_GAP_MM : 0);
    return {
      size,
      direction,
      headers,
      footers,
      mm: paperMm(size, direction),
      ...paginateBlocks(placed, rows),
    };
  }, [layout, design, measured]);

  const headerValues: HeaderValues = {
    report_name: layout?.name || '',
    record_number: record ? shortId(record) : '',
    record_title: recordTitle(record) || '',
    record_status: record?.status || '',
    print_date: printDate(),
    printed_by: profile?.displayName || profile?.email || localName,
    ...recordHeaderValues(fields, record, choices, names),
    page: '',
    pages: String(plan?.pages.length ?? ''),
  };
  const cutTexts = (design?.items || []).filter((box) => headerFit?.[box.id]?.cut)
    .map((box) => (box.kind === 'ticks' ? labelFor(box.field_name || '') : fillFields(box.text || '', headerValues).replace(/\s+/g, ' ').slice(0, 40)));

  useEffect(() => {
    setPageIndex(0);
  }, [layout?.id, layout?.paper_size, layout?.orientation]);

  useEffect(() => {
    const node = frameRef.current;
    if (!node) return;
    const measure = () => setFrameWidth(Math.max(node.clientWidth, 280));
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [plan]);

  const pageCount = plan?.pages.length ?? 1;
  const safeIndex = Math.min(pageIndex, pageCount - 1);

  const chosen = (value: unknown) => new Set(
    printPieces(value)
      .flatMap((piece) => piece.type === 'text' ? piece.text.split(',') : [])
      .map((part) => part.trim().toLowerCase())
      .filter(Boolean),
  );

  const renderBlock = (block: ReportBlock) => {
    if (block.kind === 'heading') {
      return <h1 className="text-xl font-semibold text-gray-900">{block.text}</h1>;
    }
    if (block.kind === 'section') {
      return <h2 className="border border-gray-800 bg-gray-50 px-2 py-1 text-center text-sm font-semibold">{block.text}</h2>;
    }
    if (block.kind === 'header') {
      return (
        <div className="grid grid-cols-3 border border-gray-800 text-xs">
          <p className="whitespace-pre-wrap border-r border-gray-800 p-2">{block.left}</p>
          <p className="flex items-center justify-center p-2 text-center text-base font-semibold">{block.text}</p>
          <p className="whitespace-pre-wrap border-l border-gray-800 p-2">{block.right}</p>
        </div>
      );
    }
    if (block.kind === 'text') {
      return <p className="whitespace-pre-wrap text-sm text-gray-800">{block.text}</p>;
    }
    if (block.kind === 'field' && block.field_name) {
      return <FieldBlock label={labelFor(block.field_name)} value={valueFor(block.field_name)} />;
    }
    if (block.kind === 'choices' && block.field_name) {
      const marks = chosen(valueFor(block.field_name));
      const options = optionsFor(block.field_name);
      const shown = options.length > 0 ? options : [...marks];
      const columns = block.columns || 2;
      return (
        <div>
          <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-gray-500">{labelFor(block.field_name)}</p>
          <div className="grid gap-1" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
            {shown.map((option) => (
              <label key={option} className="flex items-start gap-2 text-sm">
                <span className="mt-0.5 inline-flex h-3.5 w-3.5 items-center justify-center border border-gray-800 text-[10px]">{marks.has(option.toLowerCase()) ? '✓' : ''}</span>
                <span>{option}</span>
              </label>
            ))}
          </div>
        </div>
      );
    }
    if (block.kind === 'yes_no' && block.field_name) {
      const marks = chosen(valueFor(block.field_name));
      const yes = marks.has('yes') || marks.has('y');
      const no = marks.has('no') || marks.has('n');
      return (
        <div className="flex items-center justify-between gap-3 text-sm">
          <span>{labelFor(block.field_name)}</span>
          <span className="flex gap-2">
            <span className="inline-flex h-6 w-6 items-center justify-center border border-gray-800 text-xs">{yes ? 'Y' : ''}</span>
            <span className="inline-flex h-6 w-6 items-center justify-center border border-gray-800 text-xs">{no ? 'N' : ''}</span>
          </span>
        </div>
      );
    }
    if (block.kind === 'signoff') {
      const bound = block.fields || [];
      return (
        <div className="space-y-2 text-sm">
          <p className="font-semibold">{block.text}</p>
          {bound.length === 0 ? (
            <>
              <p>Name <span className="inline-block min-w-40 border-b border-gray-800" /></p>
              <p>Date <span className="inline-block min-w-24 border-b border-gray-800" /> Time <span className="inline-block min-w-16 border-b border-gray-800" /></p>
            </>
          ) : bound.map((name) => (
            <FieldBlock key={name} label={labelFor(name)} value={valueFor(name)} />
          ))}
          <p className="pt-2">Signature <span className="inline-block min-w-48 border-b border-gray-800" /></p>
        </div>
      );
    }
    if (block.kind === 'table') {
      const headers = block.headers || [];
      const count = block.row_count || 5;
      return (
        <div>
          <p className="mb-1 text-sm font-semibold">{block.text}</p>
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr>{headers.map((header) => <th key={header} className="border border-gray-800 px-2 py-1 text-left">{header}</th>)}</tr>
            </thead>
            <tbody>
              {Array.from({ length: count }, (_, index) => (
                <tr key={index}>{headers.map((header) => <td key={header} className="h-7 border border-gray-800" />)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }
    if (block.kind === 'row') {
      return (
        <div className="grid gap-4" style={{ gridTemplateColumns: `repeat(${Math.max((block.fields || []).filter(Boolean).length, 1)}, minmax(0, 1fr))` }}>
          {(block.fields || []).filter(Boolean).map((name, index) => (
            <FieldBlock key={`${name}-${index}`} label={labelFor(name)} value={valueFor(name)} />
          ))}
        </div>
      );
    }
    return null;
  };

  return (
    <div className="min-h-screen bg-gray-100 text-gray-900">
      <div className="no-print flex items-center justify-between border-b border-gray-200 bg-white px-6 py-3">
        <button type="button" onClick={() => navigate('/records', { type: entityType, selected: recordId })} className="text-xs text-gray-600 hover:text-gray-900">
          Back to record
        </button>
        {plan && (
          <div className="flex items-center gap-2 text-xs text-gray-700">
            <button type="button" disabled={safeIndex === 0} onClick={() => setPageIndex((index) => Math.max(0, index - 1))} className="rounded-md border border-gray-200 p-1 disabled:opacity-40" title="Previous page">
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
            <span>Page {safeIndex + 1} of {pageCount}</span>
            <button type="button" disabled={safeIndex >= pageCount - 1} onClick={() => setPageIndex((index) => Math.min(pageCount - 1, index + 1))} className="rounded-md border border-gray-200 p-1 disabled:opacity-40" title="Next page">
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
        <button type="button" onClick={() => window.print()} className="flex items-center gap-1.5 rounded-lg bg-gray-900 px-3 py-1.5 text-xs font-semibold text-white">
          <Printer className="h-3.5 w-3.5" />
          Print
        </button>
      </div>
      <main ref={frameRef} className="mx-auto my-6 w-full max-w-[840px] px-4 print:my-0 print:max-w-none print:px-0">
        {error && <p className="text-sm text-red-700">{error}</p>}
        {!error && !plan && <p className="text-sm text-gray-500">Preparing the page…</p>}
        {layout && design && (
          <HeaderMeasure
            header={design}
            values={headerValues}
            widthMm={paperMm(layout.paper_size === 'letter' ? 'letter' : 'a4', layout.orientation === 'landscape' ? 'landscape' : 'portrait').width - MARGIN_MM * 2}
            onFit={setHeaderFit}
          />
        )}
        {cutTexts.length > 0 && (
          <p role="alert" className="no-print mb-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
            Too long for its box in the header, so the end is cut: {cutTexts.map((text) => `“${text}…”`).join(', ')}. Make the box larger in the print view.
          </p>
        )}
        {layout && plan && plan.pages.map((slice, index) => {
          const natural = plan.mm.width * (96 / 25.4);
          const scale = Math.min(1, frameWidth / natural);
          const slotHeight = plan.mm.height * (96 / 25.4) * scale;
          return (
            <div key={index} className={`sheet-slot relative ${index === safeIndex ? 'is-current' : ''}`} style={{ height: slotHeight }}>
              <article
                className="sheet absolute left-0 top-0 bg-white shadow-sm print:shadow-none"
                style={{ width: `${plan.mm.width}mm`, height: `${plan.mm.height}mm`, padding: `${MARGIN_MM}mm`, transform: `scale(${scale})` }}
              >
                {plan.headers.map((block) => block.design ? (
                  <div key={block.id} className="shrink-0" style={{ marginBottom: `${HEADER_GAP_MM}mm` }}>
                    <HeaderBand header={block.design} values={{ ...headerValues, page: String(index + 1) }} fit={headerFit ?? undefined} />
                  </div>
                ) : (
                  <div key={block.id} className="mb-3">{renderBlock(block)}</div>
                ))}
                <div className="grid flex-1 grid-cols-12 content-start gap-x-3" style={{ gridAutoRows: `${ROW_MM}mm` }}>
                  {slice.blocks.map((block) => (
                    <div key={block.id} style={{ gridColumn: `${block.x + 1} / span ${block.w}`, gridRow: `${block.y + 1} / span ${block.h}` }}>
                      {renderBlock(block)}
                    </div>
                  ))}
                </div>
                <footer className="mt-auto border-t border-gray-800 pt-2">
                  {plan.footers.map((block) => (
                    <div key={block.id} className="grid grid-cols-3 gap-2 text-xs">
                      <p className="whitespace-pre-wrap">{block.left}</p>
                      <p className="text-center font-semibold">{block.text}</p>
                      <p className="whitespace-pre-wrap text-right">{block.right}</p>
                    </div>
                  ))}
                  <p className="text-right text-[11px] text-gray-700">{layout.name} · {index + 1} of {plan.pages.length}</p>
                </footer>
              </article>
            </div>
          );
        })}
      </main>
      <style>{`
        .sheet { box-sizing: border-box; display: flex; flex-direction: column; transform-origin: top left; }
        @media screen {
          .sheet-slot { display: none; }
          .sheet-slot.is-current { display: block; }
        }
        @media print {
          .no-print { display: none !important; }
          body { background: white; }
          .sheet-slot { display: block !important; position: static !important; height: auto !important; }
          .sheet { position: static !important; transform: none !important; break-after: page; page-break-after: always; }
          .sheet-slot:last-child .sheet { break-after: auto; page-break-after: auto; }
        }
        @page { size: ${plan ? `${plan.mm.width}mm ${plan.mm.height}mm` : 'A4'}; margin: 0; }
      `}</style>
    </div>
  );
}
