import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';
import type { DrilldownAsset, DrilldownLocation } from '../../types';
import type { SelectedNodeType } from '../../lib/hierarchySelection';
import { assetGroups, unusualCodes, type AssetGroup } from '../../lib/hierarchyChart';
import { assetMatches, countAssets, filterDrilldownAsset } from '../../lib/treeSearch';

const PAGE = 50;

interface LocationAssetListProps {
  siteId: string;
  /** The opened location. Null for the unassigned assets of a site. */
  location: DrilldownLocation | null;
  unassigned?: DrilldownAsset[];
  search: string;
  /** The asset the user has just come back from. It is scrolled into view and marked. */
  returnedFrom?: string | null;
  onSelect: (node: SelectedNodeType) => void;
}

const contains = (assets: DrilldownAsset[] | undefined, assetId: string): boolean =>
  (assets || []).some((asset) => asset.asset_id === assetId || contains(asset.children, assetId));

/** Puts what the search found first, so that it is not hidden behind "Show more". */
function matchesFirst(groups: AssetGroup[], search: string): AssetGroup[] {
  const first: AssetGroup[] = [];
  const rest: AssetGroup[] = [];
  groups.forEach((group) => {
    const found = new Set(group.assets.filter((asset) => filterDrilldownAsset(asset, search)));
    const assets = [...found, ...group.assets.filter((asset) => !found.has(asset))];
    (found.size > 0 ? first : rest).push({ ...group, assets });
  });
  return [...first, ...rest];
}

/** The assets in a location and in the locations below it, grouped by location. */
export const LocationAssetList: React.FC<LocationAssetListProps> = ({
  siteId,
  location,
  unassigned,
  search,
  returnedFrom,
  onSelect,
}) => {
  const searching = Boolean(search.trim());
  const groups = useMemo(() => {
    const all = location ? assetGroups(location) : [{ location: null, path: [], assets: unassigned || [] }];
    return searching ? matchesFirst(all, search) : all;
  }, [location, unassigned, search, searching]);

  const rowCount = groups.reduce((sum, group) => sum + group.assets.length, 0);
  const assetCount = groups.reduce((sum, group) => sum + countAssets(group.assets), 0);
  const hasArrows = groups.some((group) => group.assets.some((asset) => asset.children?.length));

  const [shown, setShown] = useState(() => {
    if (!returnedFrom) return PAGE;
    const rows = groups.flatMap((group) => group.assets);
    return Math.max(PAGE, rows.findIndex((asset) => contains([asset], returnedFrom)) + 1);
  });
  // Assets the user has opened or closed by hand, as opposed to how they start.
  const [flipped, setFlipped] = useState<Set<string>>(() => new Set());

  const marked = useRef<HTMLDivElement>(null);
  useEffect(() => {
    marked.current?.scrollIntoView({ block: 'center' });
  }, []);

  const renderAsset = (asset: DrilldownAsset, group: AssetGroup, depth: number): React.ReactNode => {
    const children = asset.children || [];
    const startsOpen =
      (Boolean(returnedFrom) && contains(children, returnedFrom)) ||
      (searching && children.some((child) => filterDrilldownAsset(child, search)));
    const open = children.length > 0 && startsOpen !== flipped.has(asset.asset_id);
    const note = unusualCodes(asset.status);
    const isMarked = asset.asset_id === returnedFrom;

    return (
      <React.Fragment key={asset.asset_id}>
        <div
          ref={isMarked ? marked : undefined}
          style={{ paddingLeft: depth * 14 }}
          className={`flex items-center gap-1 rounded-md pr-2 transition-colors hover:bg-slate-50 ${
            isMarked ? 'bg-slate-100' : ''
          }`}
        >
          {children.length > 0 ? (
            <button
              type="button"
              aria-expanded={open}
              aria-label={`${asset.name}: ${open ? 'hide' : 'show'} sub-assemblies`}
              onClick={() =>
                setFlipped((previous) => {
                  const next = new Set(previous);
                  if (!next.delete(asset.asset_id)) next.add(asset.asset_id);
                  return next;
                })
              }
              className="flex h-5 w-5 shrink-0 items-center justify-center rounded text-gray-400 hover:bg-gray-200/60 hover:text-gray-700"
            >
              {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </button>
          ) : (
            hasArrows && <span className="w-5 shrink-0" />
          )}
          <button
            type="button"
            onClick={() =>
              onSelect({ kind: 'asset', data: asset, siteId, locationId: group.location?.location_id ?? null })
            }
            title={`${asset.name}\n${asset.asset_id}`}
            className={`min-w-0 flex-1 cursor-pointer py-1 text-left ${hasArrows ? '' : 'pl-2'}`}
          >
            <span className="block truncate text-xs font-medium text-gray-800">{asset.name}</span>
            <span className="flex">
              <span
                className={`truncate font-mono text-[10px] ${
                  searching && assetMatches(asset, search)
                    ? 'rounded bg-amber-100 px-1 text-amber-900'
                    : 'text-gray-500'
                }`}
              >
                {asset.asset_id}
              </span>
            </span>
          </button>
          {note && (
            <span className="shrink-0 rounded border border-gray-200 bg-gray-100 px-1.5 text-[10px] text-gray-600">
              {note}
            </span>
          )}
          {children.length > 0 && !open && (
            <span className="shrink-0 text-[10px] text-gray-400" title="Sub-assemblies inside">
              +{countAssets(children).toLocaleString()}
            </span>
          )}
        </div>
        {open && children.map((child) => renderAsset(child, group, depth + 1))}
      </React.Fragment>
    );
  };

  let room = shown;
  return (
    <div className="space-y-2 rounded-xl border border-gray-200 bg-white p-4">
      <h4 className="text-xs font-bold uppercase tracking-wider text-gray-400">
        Assets ({assetCount.toLocaleString()})
      </h4>
      {rowCount === 0 && <p className="text-xs text-gray-400">No assets here yet.</p>}

      {groups.map((group) => {
        const rows = group.assets.slice(0, Math.max(0, room));
        room -= rows.length;
        if (rows.length === 0) return null;
        const isBelow = group.path.length > 0;
        return (
          <div key={group.location?.location_id ?? ''} className="space-y-0.5">
            {isBelow ? (
              <button
                type="button"
                onClick={() => onSelect({ kind: 'location', data: group.location, siteId })}
                title={`Open ${group.path.join(' / ')}`}
                className="flex w-full cursor-pointer items-baseline gap-1.5 border-t border-gray-100 pt-2 text-left text-[11px] font-semibold text-gray-600 hover:text-sky-700"
              >
                <span className="truncate">{group.path.join(' / ')}</span>
                <span className="shrink-0 font-normal text-gray-400">
                  {countAssets(group.assets).toLocaleString()}
                </span>
              </button>
            ) : (
              groups.length > 1 && (
                <p className="text-[11px] font-semibold text-gray-600">
                  In this location{' '}
                  <span className="font-normal text-gray-400">{countAssets(group.assets).toLocaleString()}</span>
                </p>
              )
            )}
            {rows.map((asset) => renderAsset(asset, group, 0))}
          </div>
        );
      })}

      {rowCount > shown && (
        <div className="flex items-center gap-3 border-t border-gray-100 pt-2 text-[11px] font-medium text-sky-700">
          <button type="button" onClick={() => setShown(shown + PAGE)} className="cursor-pointer hover:underline">
            Show more
          </button>
          <button type="button" onClick={() => setShown(rowCount)} className="cursor-pointer hover:underline">
            Show all {rowCount.toLocaleString()}
          </button>
        </div>
      )}
    </div>
  );
};
