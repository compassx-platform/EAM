import React, { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  Controls,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  ViewportPortal,
  useReactFlow,
  type Node,
  type NodeProps,
  type Viewport,
} from '@xyflow/react';
import { Minus } from 'lucide-react';
import type { DrilldownSite } from '../../types';
import type { SelectionId } from '../../lib/hierarchySelection';
import {
  buildChart,
  fitWidth,
  layoutChart,
  openableKeys,
  openingViewport,
  UNREADABLE_ZOOM,
  viewportCentered,
  viewportOn,
  viewportOnChart,
  viewportShowing,
  type ChartLayout,
  type PlacedBox,
  type ScreenSize,
} from '../../lib/hierarchyChart';
import { InfoTooltip } from '../people/InfoTooltip';

/**
 * Which boxes of the chart are open.
 * A search opens everything it finds, and leaves what was open before untouched.
 */
export function useOpenBoxes(sites: DrilldownSite[], shownSites: DrilldownSite[], search: string) {
  const searching = Boolean(search.trim());
  const [opened, setOpened] = useState<Set<string>>(() => new Set());
  const [closedInSearch, setClosedInSearch] = useState<Set<string>>(() => new Set());
  const [startOver, setStartOver] = useState(0);

  useEffect(() => {
    setClosedInSearch(new Set());
  }, [search]);

  const keys = useMemo(
    () =>
      searching
        ? new Set(openableKeys(shownSites).filter((key) => !closedInSearch.has(key)))
        : opened,
    [searching, shownSites, closedInSearch, opened],
  );

  return {
    keys,
    toggle: (key: string) => {
      const update = searching ? setClosedInSearch : setOpened;
      update((previous) => {
        const next = new Set(previous);
        if (!next.delete(key)) next.add(key);
        return next;
      });
    },
    openAll: () => {
      if (searching) setClosedInSearch(new Set());
      else setOpened(new Set(openableKeys(sites)));
      setStartOver((count) => count + 1);
    },
    closeAll: () => {
      if (searching) setClosedInSearch(new Set(openableKeys(shownSites)));
      else setOpened(new Set());
      setStartOver((count) => count + 1);
    },
    /** Goes up each time everything is opened or closed at once. The chart then starts at the top. */
    startOver,
    /** Opens these boxes as well. */
    open: (more: string[]) =>
      setOpened((previous) =>
        more.every((key) => previous.has(key)) ? previous : new Set([...previous, ...more]),
      ),
    /** Opens these boxes and closes all others. */
    reset: (only: string[]) => setOpened(new Set(only)),
  };
}

type BoxNode = Node<
  {
    box: PlacedBox;
    selected: boolean;
    onSelect: (selection: SelectionId) => void;
    onToggle: (key: string) => void;
  },
  'box'
>;

const BORDERS: Record<string, string> = {
  site: 'border-gray-400',
  location: 'border-gray-200',
  unassigned: 'border-dashed border-gray-300',
};

const ChartBox = memo(({ data: { box, selected, onSelect, onToggle } }: NodeProps<BoxNode>) => {
  const { node, open } = box;
  const code = node.code !== node.name ? node.code : '';
  const highlight = 'rounded bg-amber-100 text-amber-900';
  const count = node.assets === 0 ? 'No assets' : `${node.assets.toLocaleString()} ${node.assets === 1 ? 'asset' : 'assets'}`;
  const below = `${node.children.length.toLocaleString()} below`;

  return (
    <>
      <button
        type="button"
        onClick={() => onSelect(node.selection)}
        aria-pressed={selected}
        title={[node.name, code].filter(Boolean).join('\n')}
        className={`flex h-full w-full cursor-pointer flex-col items-start justify-center gap-0.5 rounded-lg border px-3 text-left transition-colors ${
          selected
            ? 'border-sky-600 bg-sky-50 ring-1 ring-sky-600'
            : `bg-white hover:border-gray-500 ${BORDERS[node.selection.kind]}`
        }`}
      >
        <span
          className={`line-clamp-2 max-w-full break-words text-xs font-semibold leading-tight text-gray-900 ${
            node.matched && !code ? highlight : ''
          }`}
        >
          {node.name}
        </span>
        {code && (
          <span
            className={`max-w-full truncate font-mono text-[10px] leading-tight ${
              node.matched ? `px-1 ${highlight}` : 'text-gray-500'
            }`}
          >
            {code}
          </span>
        )}
        <span className="flex max-w-full items-center gap-1.5 text-[10px] leading-tight text-gray-500">
          <span className="shrink-0">{count}</span>
          {node.matchedAssets > 0 && (
            <span className={`shrink-0 px-1 ${highlight}`}>
              {node.matchedAssets.toLocaleString()} {node.matchedAssets === 1 ? 'match' : 'matches'}
            </span>
          )}
          {node.note && (
            <span className="truncate rounded border border-gray-200 bg-gray-100 px-1 text-gray-600">
              {node.note}
            </span>
          )}
        </span>
      </button>

      {node.children.length > 0 && (
        <button
          type="button"
          onClick={() => onToggle(node.key)}
          aria-expanded={open}
          aria-label={`${node.name}: ${open ? 'hide' : 'show'} ${below}`}
          title={open ? `Hide ${below}` : `Show ${below}`}
          className="absolute -bottom-2.5 left-1/2 flex h-5 min-w-5 -translate-x-1/2 cursor-pointer items-center justify-center rounded-full border border-gray-300 bg-white px-1 text-[10px] font-semibold text-gray-600 transition-colors hover:border-sky-600 hover:text-sky-700"
        >
          {open ? <Minus className="h-3 w-3" /> : `+${node.children.length.toLocaleString()}`}
        </button>
      )}
    </>
  );
});

const nodeTypes = { box: ChartBox };
const MOVE = { duration: 200 };
/** Small enough to show about 1,500 boxes at once. */
const MIN_ZOOM = 0.02;

interface HierarchyChartProps {
  /** The sites to draw. A search may have shortened them. */
  sites: DrilldownSite[];
  /** The same sites in full, for the asset counts. */
  allSites: DrilldownSite[];
  search: string;
  openKeys: Set<string>;
  startOver: number;
  selectedKey: string | null;
  onToggle: (key: string) => void;
  onSelect: (selection: SelectionId) => void;
}

const ChartCanvas: React.FC<HierarchyChartProps> = ({
  sites,
  allSites,
  search,
  openKeys,
  startOver,
  selectedKey,
  onToggle,
  onSelect,
}) => {
  const frame = useRef<HTMLDivElement>(null);
  const [screen, setScreen] = useState<ScreenSize | null>(null);
  const { getViewport, setViewport } = useReactFlow();

  useLayoutEffect(() => {
    const element = frame.current;
    const measure = () => {
      const { clientWidth: width, clientHeight: height } = element;
      if (width > 0 && height > 0) setScreen({ width, height });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const width = screen?.width;
  const roots = useMemo(() => buildChart(sites, allSites, search), [sites, allSites, search]);
  const layout = useMemo(
    () => (width ? layoutChart(roots, openKeys, fitWidth(width).maxWidth) : null),
    [roots, openKeys, width],
  );

  const toggled = useRef<string | null>(null);
  const actions = useRef({ onSelect, onToggle });
  actions.current = { onSelect, onToggle };

  const nodes = useMemo<BoxNode[]>(
    () =>
      (layout?.boxes || []).map((box) => ({
        id: box.node.key,
        type: 'box',
        position: { x: box.x, y: box.y },
        width: box.width,
        height: box.height,
        // Boxes cannot be dragged or connected, and then the library ignores clicks unless told otherwise.
        style: { pointerEvents: 'all' },
        data: {
          box,
          selected: box.node.key === selectedKey,
          onSelect: (selection) => {
            actions.current.onSelect(selection);
            // The effect below goes to a newly selected box. This one is already selected.
            if (box.node.key === selectedKey && getViewport().zoom < UNREADABLE_ZOOM) {
              setViewport(viewportOn(box, layout, screen), MOVE);
            }
          },
          onToggle: (key) => {
            toggled.current = key;
            actions.current.onToggle(key);
          },
        },
      })),
    [layout, screen, selectedKey, getViewport, setViewport],
  );

  const lines = useMemo(
    () => (layout?.lines || []).map(({ x1, y1, x2, y2 }) => `M${x1} ${y1}L${x2} ${y2}`).join(''),
    [layout],
  );

  // These start at the top of the chart again. Any other change leaves the view where it is.
  const scene = [width, startOver, search.trim(), ...sites.map((site) => site.site_id)].join('|');
  const shown = useRef<{ layout: ChartLayout; scene: string; selectedKey: string | null } | null>(null);

  useEffect(() => {
    if (!layout || !screen) return;
    const boxIn = (from: ChartLayout, key: string | null) => from.boxes.find((box) => box.node.key === key);
    const before = shown.current?.scene === scene ? shown.current : null;
    const toggledBox = boxIn(layout, toggled.current);
    const selectedBox = boxIn(layout, selectedKey);
    let viewport: Viewport = getViewport();

    if (!before) {
      viewport = openingViewport(layout, screen);
      setViewport(viewport);
    } else if (before.layout !== layout) {
      viewport = viewportCentered(viewport, layout, screen);
      setViewport(viewport);
    }

    // Bring into view what was just opened, or else the selected box when it is new or has moved
    let target = viewportOnChart(viewport, layout, screen);
    if (toggledBox) {
      target = viewportShowing(viewportShowing(target, toggledBox.area, screen), toggledBox, screen);
    } else if (selectedBox) {
      const old = before?.selectedKey === selectedKey ? boxIn(before.layout, selectedKey) : undefined;
      if (!old && viewport.zoom < UNREADABLE_ZOOM) target = viewportOn(selectedBox, layout, screen);
      else if (old?.x !== selectedBox.x || old?.y !== selectedBox.y) {
        target = viewportShowing(target, selectedBox, screen);
      }
    }
    // Set even when nothing has to move: it stops an earlier move that is still running.
    const hasToMove =
      target.x !== viewport.x || target.y !== viewport.y || target.zoom !== viewport.zoom;
    setViewport(target, hasToMove ? MOVE : undefined);

    toggled.current = null;
    shown.current = { layout, scene, selectedKey };
  }, [layout, scene, selectedKey, screen, getViewport, setViewport]);

  const handleMoveEnd = useCallback(
    (event: MouseEvent | TouchEvent | null, viewport: Viewport) => {
      if (!event || !layout || !screen) return;
      const next = viewportOnChart(viewport, layout, screen);
      if (next.x !== viewport.x || next.y !== viewport.y) setViewport(next, MOVE);
    },
    [layout, screen, setViewport],
  );

  return (
    <div ref={frame} className="h-full w-full">
      <ReactFlow<BoxNode>
        nodes={nodes}
        nodeTypes={nodeTypes}
        onMoveEnd={handleMoveEnd}
        minZoom={MIN_ZOOM}
        maxZoom={1.6}
        onlyRenderVisibleElements
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        elementsSelectable={false}
        panOnScroll
        panOnScrollSpeed={1}
        zoomOnDoubleClick={false}
        paneClickDistance={4}
        // These keys are not used here, and the library would take them from the whole page.
        panActivationKeyCode={null}
        selectionKeyCode={null}
        multiSelectionKeyCode={null}
        deleteKeyCode={null}
        proOptions={{ hideAttribution: true }}
      >
        <ViewportPortal>
          <svg
            aria-hidden="true"
            width={1}
            height={1}
            className="pointer-events-none absolute left-0 top-0 -z-10 overflow-visible"
          >
            <path d={lines} fill="none" stroke="#cbd5e1" strokeWidth={1.5} strokeLinecap="square" />
          </svg>
        </ViewportPortal>
        <Controls
          position="bottom-left"
          orientation="horizontal"
          showInteractive={false}
          fitViewOptions={{ padding: 0.08, minZoom: MIN_ZOOM, maxZoom: 1 }}
        />
        <Panel position="bottom-left" style={{ left: 88 }} className="flex rounded bg-white p-1 shadow-xs">
          <InfoTooltip text="Scroll to move, Ctrl + scroll to zoom" />
        </Panel>
      </ReactFlow>
    </div>
  );
};

/** The asset hierarchy as an organization chart: each site on top, its locations as boxes below. */
export const HierarchyChart: React.FC<HierarchyChartProps> = (props) => (
  <ReactFlowProvider>
    <ChartCanvas {...props} />
  </ReactFlowProvider>
);
