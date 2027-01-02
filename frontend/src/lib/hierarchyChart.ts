import type { DrilldownAsset, DrilldownLocation, DrilldownSite } from '../types';
import { locationKey, siteKey, unassignedKey, type SelectionId } from './hierarchySelection';
import { assetMatches, countAssets, locationMatches, queryText, siteMatches } from './treeSearch';

// ---- What the chart shows ----------------------------------------------------

/** One box of the chart: a site, a location, or the unassigned assets of a site. */
export interface ChartNode {
  key: string;
  selection: SelectionId;
  name: string;
  code: string;
  /** Assets in this box and in everything below it. */
  assets: number;
  /** Type or status, only when it is not the usual one. */
  note: string;
  /** The searched text is in the name or ID of this box. */
  matched: boolean;
  /** How many assets directly in this box match the search. */
  matchedAssets: number;
  children: ChartNode[];
}

/** The same words as in the tree. */
export const UNASSIGNED_ASSETS = 'Unassigned / Staged Assets';

export function locationName(location: DrilldownLocation): string {
  return location.description?.trim() || location.location_id;
}

/** NOT_READY becomes "Not Ready". */
function readableCode(code: string): string {
  return code
    .split(/[_\s]+/)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join(' ');
}

const USUAL_CODES = ['OPERATING', 'ACTIVE'];

/** The codes worth showing: everything except "Operating" and "Active". */
export function unusualCodes(...codes: Array<string | null | undefined>): string {
  return codes
    .filter((code): code is string => Boolean(code) && !USUAL_CODES.includes(code.toUpperCase()))
    .map(readableCode)
    .join(' · ');
}

/** All assets in a location and in the locations below it, sub-assemblies included. */
function countAssetsBelow(location: DrilldownLocation): number {
  return (location.children_locations || []).reduce(
    (sum, child) => sum + countAssetsBelow(child),
    countAssets(location.assets || []),
  );
}

/**
 * Turns the hierarchy into chart boxes.
 * `shown` may be shortened by a search. The asset counts always come from `all`.
 */
export function buildChart(shown: DrilldownSite[], all: DrilldownSite[], search: string): ChartNode[] {
  const query = queryText(search);
  const totals = new Map<string, number>();
  const addTotals = (siteId: string, location: DrilldownLocation) => {
    totals.set(locationKey(siteId, location.location_id), countAssetsBelow(location));
    location.children_locations?.forEach((child) => addTotals(siteId, child));
  };
  all.forEach((site) => {
    totals.set(siteKey(site.site_id), site.total_assets);
    totals.set(unassignedKey(site.site_id), countAssets(site.unassigned_assets));
    site.locations_tree.forEach((location) => addTotals(site.site_id, location));
  });

  const countMatches = (assets: DrilldownAsset[] | undefined): number =>
    query
      ? (assets || []).reduce(
          (sum, asset) => sum + (assetMatches(asset, query) ? 1 : 0) + countMatches(asset.children),
          0,
        )
      : 0;

  const locationNode = (siteId: string, location: DrilldownLocation): ChartNode => {
    const key = locationKey(siteId, location.location_id);
    return {
      key,
      selection: { kind: 'location', siteId, id: location.location_id },
      name: locationName(location),
      code: location.location_id,
      assets: totals.get(key) ?? 0,
      note: unusualCodes(location.type, location.status),
      matched: Boolean(query) && locationMatches(location, query),
      matchedAssets: countMatches(location.assets),
      children: (location.children_locations || []).map((child) => locationNode(siteId, child)),
    };
  };

  return shown.map((site) => {
    const key = siteKey(site.site_id);
    const children = site.locations_tree.map((location) => locationNode(site.site_id, location));
    if (site.unassigned_assets.length > 0) {
      const unassigned = unassignedKey(site.site_id);
      children.push({
        key: unassigned,
        selection: { kind: 'unassigned', siteId: site.site_id, id: '' },
        name: UNASSIGNED_ASSETS,
        code: '',
        assets: totals.get(unassigned) ?? 0,
        note: '',
        matched: false,
        matchedAssets: countMatches(site.unassigned_assets),
        children: [],
      });
    }
    return {
      key,
      selection: { kind: 'site', siteId: site.site_id, id: '' },
      name: site.site_name || site.site_id,
      code: site.site_id,
      assets: totals.get(key) ?? 0,
      note: unusualCodes(site.status),
      matched: Boolean(query) && siteMatches(site, query),
      matchedAssets: 0,
      children,
    };
  });
}

/** The keys of every box that has something below it. */
export function openableKeys(sites: DrilldownSite[]): string[] {
  const keys: string[] = [];
  const add = (siteId: string, location: DrilldownLocation) => {
    if (!location.children_locations?.length) return;
    keys.push(locationKey(siteId, location.location_id));
    location.children_locations.forEach((child) => add(siteId, child));
  };
  sites.forEach((site) => {
    keys.push(siteKey(site.site_id));
    site.locations_tree.forEach((location) => add(site.site_id, location));
  });
  return keys;
}

/** The assets of one location, for the list in the details panel. */
export interface AssetGroup {
  location: DrilldownLocation | null;
  /** Names of the locations between the opened one and this one. Empty for the opened one. */
  path: string[];
  assets: DrilldownAsset[];
}

/** The assets in a location, followed by those of each location below it. */
export function assetGroups(location: DrilldownLocation, path: string[] = []): AssetGroup[] {
  const own = location.assets?.length ? [{ location, path, assets: location.assets }] : [];
  const below = (location.children_locations || []).flatMap((child) =>
    assetGroups(child, [...path, locationName(child)]),
  );
  return [...own, ...below];
}

// ---- Where the boxes go --------------------------------------------------------

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface PlacedBox extends Rect {
  node: ChartNode;
  open: boolean;
  /** The space taken by this box together with everything open below it. */
  area: Rect;
}

export interface ChartLine {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface ChartLayout {
  boxes: PlacedBox[];
  lines: ChartLine[];
  width: number;
  height: number;
}

const BOX_WIDTH = 172;
const BOX_HEIGHT = 76;
const GAP_X = 16;
const GAP_Y = 44;
/** An open site stands apart from the sites above and below it. */
const GAP_AROUND_SITE = 88;
/** Room on the left of wrapped rows, for the line that joins them. */
const TRUNK = 24;
/** A group of sub-locations never wraps before it has this many boxes side by side. */
const GROUP_COLUMNS = 4;
/** How much wider than tall a large group of sub-locations should be. */
const GROUP_SHAPE = 2.5;

interface Row {
  blocks: Block[];
  width: number;
  height: number;
}

/** A box together with the rows of boxes open below it. */
interface Block {
  node: ChartNode;
  rows: Row[];
  width: number;
  height: number;
  /** Left edge of the box, measured from the left edge of the block. */
  boxX: number;
}

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));
const widthOf = (columns: number) => columns * (BOX_WIDTH + GAP_X) - GAP_X;

function wrap(blocks: Block[], limit: number): Row[] {
  const rows: Row[] = [];
  blocks.forEach((block) => {
    const row = rows[rows.length - 1];
    if (row && row.width + GAP_X + block.width <= limit) {
      row.blocks.push(block);
      row.width += GAP_X + block.width;
      row.height = Math.max(row.height, block.height);
    } else {
      rows.push({ blocks: [block], width: block.width, height: block.height });
    }
  });
  return rows;
}

/** Keeps a group of sub-locations compact, so that it can share a row with its neighbours. */
function groupWidth(blocks: Block[]): number {
  let area = 0;
  let widest = widthOf(GROUP_COLUMNS);
  blocks.forEach((block) => {
    area += (block.width + GAP_X) * (block.height + GAP_Y);
    widest = Math.max(widest, block.width);
  });
  return Math.max(widest, Math.sqrt(area * GROUP_SHAPE));
}

function measure(node: ChartNode, openKeys: Set<string>, maxWidth: number, isTop: boolean): Block {
  if (node.children.length === 0 || !openKeys.has(node.key)) {
    return { node, rows: [], width: BOX_WIDTH, height: BOX_HEIGHT, boxX: 0 };
  }
  const room = Math.max(BOX_WIDTH, maxWidth - TRUNK);
  const blocks = node.children.map((child) => measure(child, openKeys, room, false));
  const rows = wrap(blocks, isTop ? room : Math.min(room, groupWidth(blocks)));
  const indent = rows.length > 1 ? TRUNK : 0;
  const width = indent + rows.reduce((widest, row) => Math.max(widest, row.width), 0);

  // One row: the box sits above the middle of the boxes below it. Several rows: above them all.
  let center = indent + (width - indent) / 2;
  if (rows.length === 1) {
    const last = blocks[blocks.length - 1];
    center = (blocks[0].boxX + (width - last.width + last.boxX) + BOX_WIDTH) / 2;
  }
  return {
    node,
    rows,
    width,
    height: rows.reduce((sum, row) => sum + GAP_Y + row.height, BOX_HEIGHT),
    boxX: clamp(center - BOX_WIDTH / 2, 0, width - BOX_WIDTH),
  };
}

function place(block: Block, x: number, y: number, layout: ChartLayout): void {
  const boxX = x + block.boxX;
  layout.boxes.push({
    node: block.node,
    x: boxX,
    y,
    width: BOX_WIDTH,
    height: BOX_HEIGHT,
    open: block.rows.length > 0,
    area: { x, y, width: block.width, height: block.height },
  });
  if (block.rows.length === 0) return;

  const addLine = (x1: number, y1: number, x2: number, y2: number) => {
    if (x1 !== x2 || y1 !== y2) layout.lines.push({ x1, y1, x2, y2 });
  };
  const wrapped = block.rows.length > 1;
  const trunkX = x + TRUNK / 2;
  const middle = boxX + BOX_WIDTH / 2;
  const firstBar = y + BOX_HEIGHT + GAP_Y / 2;
  addLine(middle, y + BOX_HEIGHT, middle, firstBar);

  let top = y + BOX_HEIGHT;
  block.rows.forEach((row, index) => {
    const bar = top + GAP_Y / 2;
    const rowTop = top + GAP_Y;
    const ends = wrapped ? [trunkX] : [];
    if (index === 0) ends.push(middle);

    let left = x + (wrapped ? TRUNK : 0);
    row.blocks.forEach((child) => {
      const childMiddle = left + child.boxX + BOX_WIDTH / 2;
      ends.push(childMiddle);
      addLine(childMiddle, bar, childMiddle, rowTop);
      place(child, left, rowTop, layout);
      left += child.width + GAP_X;
    });
    addLine(Math.min(...ends), bar, Math.max(...ends), bar);
    if (wrapped && index === block.rows.length - 1) addLine(trunkX, firstBar, trunkX, bar);
    top = rowTop + row.height;
  });
}

/** Places every visible box. Rows wrap so that the chart gets no wider than `maxWidth`. */
export function layoutChart(roots: ChartNode[], openKeys: Set<string>, maxWidth: number): ChartLayout {
  const rows = wrap(
    roots.map((root) => measure(root, openKeys, maxWidth, true)),
    maxWidth,
  );
  const layout: ChartLayout = { boxes: [], lines: [], width: 0, height: 0 };
  rows.forEach((row, index) => {
    const isOpen = row.height > BOX_HEIGHT || rows[index - 1]?.height > BOX_HEIGHT;
    const y = index === 0 ? 0 : layout.height + (isOpen ? GAP_AROUND_SITE : GAP_Y);
    let x = 0;
    row.blocks.forEach((block) => {
      place(block, x, y, layout);
      x += block.width + GAP_X;
    });
    layout.width = Math.max(layout.width, row.width);
    layout.height = y + row.height;
  });
  return layout;
}

// ---- What part of the chart is on screen -------------------------------------------

export interface ChartViewport {
  x: number;
  y: number;
  zoom: number;
}

export interface ScreenSize {
  width: number;
  height: number;
}

/** Space kept free around the chart, in screen pixels. */
const EDGE = 16;
/** Below this zoom no text can be read, for example when a large site is shown as a whole. */
export const UNREADABLE_ZOOM = 0.5;
/** The chart is drawn at full size, unless fewer boxes than this fit side by side. */
const MIN_COLUMNS = 3;

/** The zoom of the first view, and how wide the chart may get at that zoom. */
export function fitWidth(screenWidth: number): { zoom: number; maxWidth: number } {
  const room = screenWidth - 2 * EDGE;
  const zoom = clamp(room / (TRUNK + widthOf(MIN_COLUMNS)), UNREADABLE_ZOOM, 1);
  return { zoom, maxWidth: room / zoom };
}

/** While the whole width of the chart fits on the screen, the chart is in the middle. */
export function viewportCentered(
  viewport: ChartViewport,
  layout: ChartLayout,
  screen: ScreenSize,
): ChartViewport {
  const width = layout.width * viewport.zoom;
  const fits = width <= screen.width - 2 * EDGE + 0.5;
  return fits ? { ...viewport, x: (screen.width - width) / 2 } : viewport;
}

/** The first view: the top of the chart. The zoom depends only on the screen, not on how much is open. */
export function openingViewport(layout: ChartLayout, screen: ScreenSize): ChartViewport {
  return viewportCentered({ zoom: fitWidth(screen.width).zoom, x: EDGE, y: EDGE }, layout, screen);
}

/** Goes to one box, at the zoom of the first view. */
export function viewportOn(rect: Rect, layout: ChartLayout, screen: ScreenSize): ChartViewport {
  const { zoom } = openingViewport(layout, screen);
  const viewport = {
    zoom,
    x: screen.width / 2 - (rect.x + rect.width / 2) * zoom,
    y: screen.height / 2 - (rect.y + rect.height / 2) * zoom,
  };
  return viewportCentered(viewport, layout, screen);
}

function shiftIntoView(start: number, length: number, room: number): number {
  const end = start + length;
  if (start >= EDGE && end <= room - EDGE) return 0;
  if (length > room - 2 * EDGE) return EDGE - start;
  if (end < 0 || start > room) return (room - length) / 2 - start;
  return start < EDGE ? EDGE - start : room - EDGE - end;
}

/** Moves the view just enough to show this part of the chart. */
export function viewportShowing(viewport: ChartViewport, rect: Rect, screen: ScreenSize): ChartViewport {
  const { zoom } = viewport;
  return {
    zoom,
    x: viewport.x + shiftIntoView(rect.x * zoom + viewport.x, rect.width * zoom, screen.width),
    y: viewport.y + shiftIntoView(rect.y * zoom + viewport.y, rect.height * zoom, screen.height),
  };
}

/** Brings the chart back after scrolling too far: it covers half of the screen, or is visible as a whole. */
export function viewportOnChart(
  viewport: ChartViewport,
  layout: ChartLayout,
  screen: ScreenSize,
): ChartViewport {
  const { zoom } = viewport;
  const keep = (start: number, length: number, room: number) => {
    const visible = Math.min(room / 2, length);
    return clamp(start, visible - length, room - visible);
  };
  return {
    zoom,
    x: keep(viewport.x, layout.width * zoom, screen.width),
    y: keep(viewport.y, layout.height * zoom, screen.height),
  };
}
