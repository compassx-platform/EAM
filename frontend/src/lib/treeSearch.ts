import type { DrilldownAsset, DrilldownLocation, DrilldownSite } from '../types';

export function queryText(query: string): string {
  return query.trim().toLowerCase();
}

export function textMatches(query: string, ...values: Array<string | null | undefined>): boolean {
  const q = queryText(query);
  if (!q) return true;
  return values.some((value) => (value || '').toLowerCase().includes(q));
}

export function assetMatches(asset: DrilldownAsset, query: string): boolean {
  return textMatches(
    query,
    asset.asset_id,
    asset.name,
    asset.description,
    asset.serial_num,
    asset.manufacturer,
    asset.model,
    asset.item_num,
  );
}

export function locationMatches(location: DrilldownLocation, query: string): boolean {
  return textMatches(query, location.location_id, location.description, location.gl_account);
}

export function siteMatches(site: DrilldownSite, query: string): boolean {
  return textMatches(query, site.site_id, site.site_name, site.org_id);
}

export function filterDrilldownAsset(asset: DrilldownAsset, query: string): DrilldownAsset | null {
  const children = (asset.children || [])
    .map((child) => filterDrilldownAsset(child, query))
    .filter((child): child is DrilldownAsset => Boolean(child));
  const self = assetMatches(asset, query);
  if (!self && children.length === 0) return null;
  return { ...asset, children };
}

export function filterDrilldownLocation(location: DrilldownLocation, query: string): DrilldownLocation | null {
  const children = (location.children_locations || [])
    .map((child) => filterDrilldownLocation(child, query))
    .filter((child): child is DrilldownLocation => Boolean(child));
  const assets = (location.assets || [])
    .map((asset) => filterDrilldownAsset(asset, query))
    .filter((asset): asset is DrilldownAsset => Boolean(asset));
  const self = locationMatches(location, query);
  if (!self && children.length === 0 && assets.length === 0) return null;
  return { ...location, children_locations: children, assets };
}

export function filterDrilldownSite(site: DrilldownSite, query: string): DrilldownSite | null {
  const locations = site.locations_tree
    .map((location) => filterDrilldownLocation(location, query))
    .filter((location): location is DrilldownLocation => Boolean(location));
  const unassigned = site.unassigned_assets
    .map((asset) => filterDrilldownAsset(asset, query))
    .filter((asset): asset is DrilldownAsset => Boolean(asset));
  const self = siteMatches(site, query);
  if (!self && locations.length === 0 && unassigned.length === 0) return null;
  return {
    ...site,
    locations_tree: locations,
    unassigned_assets: unassigned,
    total_locations: countLocations(locations),
    total_assets: countLocationAssets(locations) + countAssets(unassigned),
  };
}

export function filterDrilldownTree(sites: DrilldownSite[], query: string): DrilldownSite[] {
  if (!queryText(query)) return sites;
  return sites
    .map((site) => filterDrilldownSite(site, query))
    .filter((site): site is DrilldownSite => Boolean(site));
}

function countLocations(locations: DrilldownLocation[]): number {
  return locations.reduce(
    (sum, location) => sum + 1 + countLocations(location.children_locations || []),
    0,
  );
}

export function countAssets(assets: DrilldownAsset[]): number {
  return assets.reduce((sum, asset) => sum + 1 + countAssets(asset.children || []), 0);
}

function countLocationAssets(locations: DrilldownLocation[]): number {
  return locations.reduce(
    (sum, location) => sum + countAssets(location.assets || []) + countLocationAssets(location.children_locations || []),
    0,
  );
}
