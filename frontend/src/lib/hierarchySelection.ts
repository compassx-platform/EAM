import type { DrilldownAsset, DrilldownLocation, DrilldownSite } from '../types';

export type HierarchyView = 'tree' | 'chart';

/** The item shown in the details panel of the asset hierarchy. */
export type SelectedNodeType =
  | { kind: 'site'; data: DrilldownSite }
  | { kind: 'location'; data: DrilldownLocation; siteId: string }
  | { kind: 'asset'; data: DrilldownAsset; siteId: string; locationId?: string | null }
  /** The unassigned assets of a site. */
  | { kind: 'unassigned'; data: DrilldownSite };

/**
 * What the page remembers about the selected item: only its ID, never a copy of its data.
 * The details then always come from the newest load, and never from a list shortened by a search.
 */
export interface SelectionId {
  kind: SelectedNodeType['kind'];
  siteId: string;
  /** Location ID or asset ID. Empty for a site. */
  id: string;
}

export interface FoundSelection {
  node: SelectedNodeType;
  /** Everything above the item, from the site down. */
  trail: SelectionId[];
}

export const siteKey = (siteId: string) => `site:${siteId}`;
export const locationKey = (siteId: string, locationId: string) => `loc:${siteId}:${locationId}`;
export const unassignedKey = (siteId: string) => `unassigned:${siteId}`;
const assetKey = (siteId: string, assetId: string) => `asset:${siteId}:${assetId}`;

export function selectionKey({ kind, siteId, id }: SelectionId): string {
  if (kind === 'location') return locationKey(siteId, id);
  if (kind === 'asset') return assetKey(siteId, id);
  return kind === 'unassigned' ? unassignedKey(siteId) : siteKey(siteId);
}

export function selectionOf(node: SelectedNodeType): SelectionId {
  switch (node.kind) {
    case 'location':
      return { kind: 'location', siteId: node.siteId, id: node.data.location_id };
    case 'asset':
      return { kind: 'asset', siteId: node.siteId, id: node.data.asset_id };
    default:
      return { kind: node.kind, siteId: node.data.site_id, id: '' };
  }
}

/** Looks the selected item up in the loaded data. Null when it is no longer there. */
export function findSelection(sites: DrilldownSite[], wanted: SelectionId | null): FoundSelection | null {
  const site = wanted ? sites.find((row) => row.site_id === wanted.siteId) : undefined;
  if (!wanted || !site) return null;
  if (wanted.kind === 'site') return { node: { kind: 'site', data: site }, trail: [] };

  const trail: SelectionId[] = [{ kind: 'site', siteId: site.site_id, id: '' }];
  if (wanted.kind === 'unassigned') {
    return site.unassigned_assets.length > 0 ? { node: { kind: 'unassigned', data: site }, trail } : null;
  }
  return (
    findInLocations(site.locations_tree, wanted, trail) ||
    findInAssets(site.unassigned_assets, wanted, null, [
      ...trail,
      { kind: 'unassigned', siteId: site.site_id, id: '' },
    ])
  );
}

function findInLocations(
  locations: DrilldownLocation[] | undefined,
  wanted: SelectionId,
  trail: SelectionId[],
): FoundSelection | null {
  for (const location of locations || []) {
    if (wanted.kind === 'location' && location.location_id === wanted.id) {
      return { node: { kind: 'location', data: location, siteId: wanted.siteId }, trail };
    }
    const below: SelectionId[] = [
      ...trail,
      { kind: 'location', siteId: wanted.siteId, id: location.location_id },
    ];
    const found =
      findInAssets(location.assets, wanted, location.location_id, below) ||
      findInLocations(location.children_locations, wanted, below);
    if (found) return found;
  }
  return null;
}

function findInAssets(
  assets: DrilldownAsset[] | undefined,
  wanted: SelectionId,
  locationId: string | null,
  trail: SelectionId[],
): FoundSelection | null {
  if (wanted.kind !== 'asset') return null;
  for (const asset of assets || []) {
    if (asset.asset_id === wanted.id) {
      return { node: { kind: 'asset', data: asset, siteId: wanted.siteId, locationId }, trail };
    }
    const found = findInAssets(asset.children, wanted, locationId, [
      ...trail,
      { kind: 'asset', siteId: wanted.siteId, id: asset.asset_id },
    ]);
    if (found) return found;
  }
  return null;
}

/** What is selected before the user has clicked anything. */
export function startingSelection(sites: DrilldownSite[], view: HierarchyView): SelectionId | null {
  const site = sites[0];
  if (!site) return null;
  const location = view === 'tree' ? site.locations_tree[0] : undefined;
  if (!location) return { kind: 'site', siteId: site.site_id, id: '' };
  const asset = location.assets?.[0];
  return asset
    ? { kind: 'asset', siteId: site.site_id, id: asset.asset_id }
    : { kind: 'location', siteId: site.site_id, id: location.location_id };
}

/**
 * The chart box an item belongs to, and the boxes above it.
 * Assets have no box of their own, so they belong to the box of their location.
 */
export function chartBoxOf({ node, trail }: FoundSelection): { box: SelectionId; above: SelectionId[] } {
  const boxes = [...trail, selectionOf(node)].filter((step) => step.kind !== 'asset');
  return { box: boxes[boxes.length - 1], above: boxes.slice(0, -1) };
}
