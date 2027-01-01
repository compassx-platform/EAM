import { useState, useRef, useEffect } from 'react';
import {
  Trash2,
  Plus,
  Minus,
  X,
  Eye,
  EyeOff,
  Layers,
  Info,
  MoreVertical,
  ChevronDown,
  ChevronUp,
  ShieldCheck,
  ListFilter,
  Paperclip,
  Settings2,
  Table2,
  Folder,
  Code2,
  History,
  Loader2,
  CornerDownRight,
} from 'lucide-react';
import type {
  EntityFormItem,
  FormTab,
  OptionListSummary,
  ResolvedList,
  ChecklistItem,
  ConditionDefinition,
  DocFolder,
  EntityField,
  EntityTypeDefinition,
} from '../../types';
import { listDocumentFolders } from '../../api/documents';
import { api } from '../../api/client';
import { FormConditionSelector } from './FormConditionSelector';
import { catalogLabel } from '../../lib/catalogTargets';
import { canFill, fillFieldsOf } from '../../lib/listDetails';
import { FillFieldsDialog } from './FillFieldsDialog';
import { bindFieldChoices, minRowsForItem, registryFieldLabel, supportsInputAffix } from './formUtils';

interface FormInspectorProps {
  selectedItem: EntityFormItem | null;
  allItems: EntityFormItem[];
  tabs?: FormTab[];
  cols: number;
  publishedLists: OptionListSummary[];
  resolvedLists: Record<string, ResolvedList>;
  conditions: ConditionDefinition[];
  entityType: string;
  fields?: EntityField[];
  onPatchItem: (id: string, patch: Partial<EntityFormItem>) => void;
  onRemoveItem: (id: string) => void;
  onEnsureResolved: (keys: (string | null | undefined)[]) => void;
  onOpenConditionModal: (condition?: ConditionDefinition | null, anchorY?: number | null) => void;
  onCreateGroup: () => string; // returns new group ID
  onClose?: () => void;
  showGrid?: boolean;
  onShowGridChange?: (show: boolean) => void;
  onOpenJson?: () => void;
  onOpenHistory?: () => void;
  onDeleteForm?: () => void;
  deletingForm?: boolean;
}

const INPUT_CLS =
  'w-full rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-800 placeholder:text-gray-400 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500';

function computeAnchoredDialogStyle(anchorY?: number | null, estimatedHeight = 440) {
  const PADDING = 16;
  const vh = typeof window !== 'undefined' ? window.innerHeight : 800;
  if (anchorY === null || anchorY === undefined) {
    return {
      top: 64,
      arrowTop: null,
    };
  }
  const desiredTop = anchorY - 48;
  const top = Math.max(PADDING, Math.min(vh - estimatedHeight - PADDING, desiredTop));
  const arrowTop = Math.max(16, Math.min(estimatedHeight - 20, anchorY - top - 7));
  return { top, arrowTop };
}

function InfoTooltip({ text }: { text: string }) {
  return (
    <span className="group relative inline-flex items-center">
      <Info className="h-3 w-3 cursor-default text-gray-400 transition-colors hover:text-gray-600" />
      <span className="pointer-events-none absolute left-0 top-full z-50 mt-1 hidden w-56 rounded-md border border-gray-700 bg-slate-900 px-2 py-1.5 text-[10px] font-medium normal-case leading-snug text-white shadow-xl group-hover:block">
        {text}
      </span>
    </span>
  );
}

function InspectorField({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between">
        <label className="text-[10px] font-bold uppercase tracking-wider text-gray-400">
          {label}
        </label>
        {hint && <InfoTooltip text={hint} />}
      </div>
      {children}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Modals for Progressive Deep Configuration
// ---------------------------------------------------------------------------

function ItemVisibilityModal({
  title,
  listKey,
  items,
  hiddenOptions,
  anchorY,
  onSave,
  onClose,
}: {
  title: string;
  listKey: string;
  items: (string | ChecklistItem)[];
  hiddenOptions: string[];
  anchorY?: number | null;
  onSave: (hidden: string[]) => void;
  onClose: () => void;
}) {
  const [localHidden, setLocalHidden] = useState<string[]>(hiddenOptions || []);
  const [search, setSearch] = useState('');
  const dialogRef = useRef<HTMLDivElement>(null);
  const { top, arrowTop } = computeAnchoredDialogStyle(anchorY, 440);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (dialogRef.current && !dialogRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    const timer = setTimeout(() => {
      document.addEventListener('mousedown', handleOutside);
    }, 10);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('mousedown', handleOutside);
    };
  }, [onClose]);

  const hiddenSet = new Set(localHidden);

  const filteredItems = items.filter((raw) => {
    const label = typeof raw === 'string' ? raw : raw.label;
    return label.toLowerCase().includes(search.toLowerCase());
  });

  const toggleItem = (label: string) => {
    const next = new Set(hiddenSet);
    if (next.has(label)) {
      next.delete(label);
    } else {
      next.add(label);
    }
    const updated = Array.from(next);
    setLocalHidden(updated);
    onSave(updated);
  };

  const handleShowAll = () => {
    setLocalHidden([]);
    onSave([]);
  };

  const handleHideAll = () => {
    const allLabels = items.map((raw) => (typeof raw === 'string' ? raw : raw.label));
    setLocalHidden(allLabels);
    onSave(allLabels);
  };

  return (
    <div
      ref={dialogRef}
      style={{ top: `${top}px` }}
      className="fixed right-[332px] z-40 flex max-h-[88vh] w-[380px] flex-col rounded-xl border border-gray-200 bg-white shadow-2xl origin-right animate-in fade-in zoom-in-95 duration-150"
    >
      {arrowTop !== null && (
        <div
          className="pointer-events-none absolute -right-[7px] z-10 h-3.5 w-3.5 rotate-45 border-r border-t border-gray-200 bg-white"
          style={{ top: `${arrowTop}px` }}
        />
      )}
      {/* Dialog Header */}
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
        <div>
          <h3 className="text-sm font-bold text-gray-900">Item Visibility on Form</h3>
          <p className="text-xs text-gray-500 truncate max-w-[260px]">
            {title} &bull; <span className="font-mono text-gray-700">{listKey}</span>
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Search & Batch Actions */}
      <div className="flex items-center gap-2 border-b border-gray-100 bg-gray-50/50 px-4 py-2">
        <input
          type="text"
          placeholder="Search items..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full rounded border border-gray-200 bg-white px-2.5 py-1 text-xs text-gray-800 placeholder:text-gray-400 focus:border-blue-500 focus:outline-none"
        />
        <button
          type="button"
          onClick={handleShowAll}
          className="shrink-0 rounded border border-gray-200 bg-white px-2 py-1 text-[11px] font-medium text-gray-600 hover:bg-gray-50"
        >
          Show All
        </button>
        <button
          type="button"
          onClick={handleHideAll}
          className="shrink-0 rounded border border-gray-200 bg-white px-2 py-1 text-[11px] font-medium text-gray-600 hover:bg-gray-50"
        >
          Hide All
        </button>
      </div>

      {/* List of Items */}
      <div className="flex-1 divide-y divide-gray-100 overflow-y-auto p-2">
        {filteredItems.length === 0 ? (
          <p className="p-4 text-center text-xs text-gray-400">No items found</p>
        ) : (
          filteredItems.map((raw) => {
            const label = typeof raw === 'string' ? raw : raw.label;
            const isHidden = hiddenSet.has(label);
            return (
              <div
                key={label}
                onClick={() => toggleItem(label)}
                className={`flex cursor-pointer items-center justify-between rounded-md px-3 py-2 text-xs transition-colors ${
                  isHidden ? 'bg-gray-50 text-gray-400' : 'hover:bg-blue-50/40 text-gray-800'
                }`}
              >
                <span className={isHidden ? 'line-through opacity-60' : 'font-medium'}>
                  {label}
                </span>
                <span
                  className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-semibold ${
                    isHidden
                      ? 'bg-amber-100 text-amber-800'
                      : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                  }`}
                >
                  {isHidden ? <EyeOff className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
                  <span>{isHidden ? 'Hidden' : 'Visible'}</span>
                </span>
              </div>
            );
          })
        )}
      </div>

      {/* Dialog Footer */}
      <div className="flex items-center justify-between border-t border-gray-100 bg-gray-50/50 px-4 py-2.5">
        <span className="text-xs text-gray-500">
          {items.length - hiddenOptions.length} of {items.length} visible
        </span>
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg bg-blue-600 px-4 py-1 text-xs font-semibold text-white shadow-xs hover:bg-blue-700"
        >
          Done
        </button>
      </div>
    </div>
  );
}

function CustomOptionsModal({
  title,
  options,
  anchorY,
  onSave,
  onClose,
}: {
  title: string;
  options: string[];
  anchorY?: number | null;
  onSave: (options: string[]) => void;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const { top, arrowTop } = computeAnchoredDialogStyle(anchorY, 400);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (dialogRef.current && !dialogRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    const timer = setTimeout(() => {
      document.addEventListener('mousedown', handleOutside);
    }, 10);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('mousedown', handleOutside);
    };
  }, [onClose]);

  const currentOpts = options && options.length ? options : ['Option 1', 'Option 2'];

  const handleUpdate = (idx: number, val: string) => {
    const next = [...currentOpts];
    next[idx] = val;
    onSave(next);
  };

  const handleRemove = (idx: number) => {
    const next = currentOpts.filter((_, i) => i !== idx);
    onSave(next);
  };

  const handleAdd = () => {
    const n = currentOpts.length + 1;
    const next = [...currentOpts, `Option ${n}`];
    onSave(next);
  };

  return (
    <div
      ref={dialogRef}
      style={{ top: `${top}px` }}
      className="fixed right-[332px] z-40 flex max-h-[88vh] w-[380px] flex-col rounded-xl border border-gray-200 bg-white shadow-2xl origin-right animate-in fade-in zoom-in-95 duration-150"
    >
      {arrowTop !== null && (
        <div
          className="pointer-events-none absolute -right-[7px] z-10 h-3.5 w-3.5 rotate-45 border-r border-t border-gray-200 bg-white"
          style={{ top: `${arrowTop}px` }}
        />
      )}
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
        <div>
          <h3 className="text-sm font-bold text-gray-900">Edit Choices</h3>
          <p className="text-xs text-gray-500 truncate max-w-[260px]">
            {title} &bull; Form-specific choices
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto p-4">
        {currentOpts.map((opt, idx) => (
          <div key={idx} className="flex items-center gap-2">
            <span className="w-5 text-right font-mono text-xs text-gray-400">{idx + 1}.</span>
            <input
              type="text"
              value={opt}
              onChange={(e) => handleUpdate(idx, e.target.value)}
              placeholder={`Option ${idx + 1}`}
              className="flex-1 rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
            />
            <button
              type="button"
              onClick={() => handleRemove(idx)}
              title="Remove choice"
              className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600 transition-colors"
            >
              <Minus className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}

        <button
          type="button"
          onClick={handleAdd}
          className="flex w-full items-center justify-center gap-1.5 rounded-md border border-dashed border-gray-300 py-2 text-xs font-medium text-gray-600 hover:border-blue-400 hover:bg-blue-50/50 hover:text-blue-700 transition-colors"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>Add Option</span>
        </button>
      </div>

      <div className="flex items-center justify-end border-t border-gray-100 bg-gray-50/50 px-4 py-2.5">
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg bg-blue-600 px-4 py-1 text-xs font-semibold text-white shadow-xs hover:bg-blue-700"
        >
          Done
        </button>
      </div>
    </div>
  );
}

function TableConfigModal({
  title,
  options,
  minRows,
  maxRows,
  allowAddRows = true,
  allowDeleteRows = true,
  emptyStateText,
  showSerialNumber = false,
  anchorY,
  onSave,
  onClose,
}: {
  title: string;
  options: string[];
  minRows?: number | null;
  maxRows?: number | null;
  allowAddRows?: boolean;
  allowDeleteRows?: boolean;
  emptyStateText?: string | null;
  showSerialNumber?: boolean;
  anchorY?: number | null;
  onSave: (patch: {
    options?: string[];
    minRows?: number | null;
    maxRows?: number | null;
    allowAddRows?: boolean;
    allowDeleteRows?: boolean;
    emptyStateText?: string | null;
    showSerialNumber?: boolean;
  }) => void;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const { top, arrowTop } = computeAnchoredDialogStyle(anchorY, 520);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (dialogRef.current && !dialogRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    const timer = setTimeout(() => {
      document.addEventListener('mousedown', handleOutside);
    }, 10);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('mousedown', handleOutside);
    };
  }, [onClose]);

  const currentCols = options && options.length > 0 ? options : ['Column 1', 'Column 2', 'Column 3'];

  const handleUpdateCol = (idx: number, val: string) => {
    const next = [...currentCols];
    next[idx] = val;
    onSave({ options: next });
  };

  const handleRemoveCol = (idx: number) => {
    if (currentCols.length <= 1) return;
    const next = currentCols.filter((_, i) => i !== idx);
    onSave({ options: next });
  };

  const handleAddCol = () => {
    const n = currentCols.length + 1;
    const next = [...currentCols, `Column ${n}`];
    onSave({ options: next });
  };

  const handleMoveCol = (idx: number, dir: -1 | 1) => {
    const targetIdx = idx + dir;
    if (targetIdx < 0 || targetIdx >= currentCols.length) return;
    const next = [...currentCols];
    const temp = next[idx];
    next[idx] = next[targetIdx];
    next[targetIdx] = temp;
    onSave({ options: next });
  };

  return (
    <div
      ref={dialogRef}
      style={{ top: `${top}px` }}
      className="fixed right-[332px] z-40 flex max-h-[88vh] w-[400px] flex-col rounded-xl border border-gray-200 bg-white shadow-2xl origin-right animate-in fade-in zoom-in-95 duration-150"
    >
      {arrowTop !== null && (
        <div
          className="pointer-events-none absolute -right-[7px] z-10 h-3.5 w-3.5 rotate-45 border-r border-t border-gray-200 bg-white"
          style={{ top: `${arrowTop}px` }}
        />
      )}
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
        <div>
          <h3 className="text-sm font-bold text-gray-900">Table Configuration</h3>
          <p className="text-xs text-gray-500 truncate max-w-[280px]">
            {title} &bull; Columns &amp; row rules
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {/* Columns Management */}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
              Columns ({currentCols.length})
            </span>
            <span className="text-[10px] text-gray-400">Header names &amp; order</span>
          </div>

          <div className="space-y-1.5">
            {currentCols.map((col, idx) => (
              <div key={idx} className="flex items-center gap-1.5 rounded-lg border border-gray-200 bg-gray-50/50 p-1.5">
                <span className="w-5 text-center font-mono text-xs text-gray-400">
                  {idx + 1}.
                </span>
                <input
                  type="text"
                  value={col}
                  onChange={(e) => handleUpdateCol(idx, e.target.value)}
                  placeholder={`Column ${idx + 1}`}
                  className="flex-1 rounded border border-gray-300 bg-white px-2 py-1 text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
                />
                <button
                  type="button"
                  disabled={idx === 0}
                  onClick={() => handleMoveCol(idx, -1)}
                  title="Move left/up"
                  className="rounded p-1 text-gray-400 hover:bg-gray-200 hover:text-gray-700 disabled:opacity-30 disabled:hover:bg-transparent"
                >
                  <ChevronUp className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  disabled={idx === currentCols.length - 1}
                  onClick={() => handleMoveCol(idx, 1)}
                  title="Move right/down"
                  className="rounded p-1 text-gray-400 hover:bg-gray-200 hover:text-gray-700 disabled:opacity-30 disabled:hover:bg-transparent"
                >
                  <ChevronDown className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  disabled={currentCols.length <= 1}
                  onClick={() => handleRemoveCol(idx)}
                  title={currentCols.length <= 1 ? 'Table must have at least one column' : 'Remove column'}
                  className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600 disabled:opacity-30 disabled:hover:bg-transparent transition-colors"
                >
                  <Minus className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>

          <button
            type="button"
            onClick={handleAddCol}
            className="flex w-full items-center justify-center gap-1.5 rounded-md border border-dashed border-gray-300 py-2 text-xs font-medium text-gray-600 hover:border-blue-400 hover:bg-blue-50/50 hover:text-blue-700 transition-colors"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Add Column</span>
          </button>
        </div>

        {/* Divider */}
        <div className="border-t border-gray-100" />

        {/* Row Settings & Limits */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-500">
              Row Behavior &amp; Constraints
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-[10px] font-medium text-gray-600">Minimum Rows</label>
              <input
                type="number"
                min="0"
                value={minRows ?? ''}
                onChange={(e) => {
                  const val = e.target.value === '' ? null : Math.max(0, parseInt(e.target.value, 10));
                  onSave({ minRows: Number.isNaN(val) ? null : val });
                }}
                placeholder="0 (no minimum)"
                className={INPUT_CLS}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[10px] font-medium text-gray-600">Maximum Rows</label>
              <input
                type="number"
                min="1"
                value={maxRows ?? ''}
                onChange={(e) => {
                  const val = e.target.value === '' ? null : Math.max(1, parseInt(e.target.value, 10));
                  onSave({ maxRows: Number.isNaN(val) ? null : val });
                }}
                placeholder="Unlimited"
                className={INPUT_CLS}
              />
            </div>
          </div>

          <div className="space-y-1">
            <label className="text-[10px] font-medium text-gray-600">Empty State Prompt</label>
            <input
              type="text"
              value={emptyStateText ?? ''}
              onChange={(e) => onSave({ emptyStateText: e.target.value || null })}
              placeholder="e.g. No rows yet — click “Add row”."
              className={INPUT_CLS}
            />
          </div>

          <div className="space-y-2 pt-1">
            <label className="flex items-center gap-2 text-xs text-gray-700 cursor-pointer">
              <input
                type="checkbox"
                checked={allowAddRows}
                onChange={(e) => onSave({ allowAddRows: e.target.checked })}
                className="h-3.5 w-3.5 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
              />
              <span>Allow users to add dynamic rows at runtime</span>
            </label>

            <label className="flex items-center gap-2 text-xs text-gray-700 cursor-pointer">
              <input
                type="checkbox"
                checked={allowDeleteRows}
                onChange={(e) => onSave({ allowDeleteRows: e.target.checked })}
                className="h-3.5 w-3.5 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
              />
              <span>Allow users to remove rows at runtime</span>
            </label>

            <label className="flex items-center gap-2 text-xs text-gray-700 cursor-pointer">
              <input
                type="checkbox"
                checked={showSerialNumber}
                onChange={(e) => onSave({ showSerialNumber: e.target.checked })}
                className="h-3.5 w-3.5 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
              />
              <span>Show a serial number on each row</span>
            </label>
          </div>
        </div>
      </div>

      <div className="flex items-center justify-end border-t border-gray-100 bg-gray-50/50 px-4 py-2.5">
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg bg-blue-600 px-4 py-1 text-xs font-semibold text-white shadow-xs hover:bg-blue-700"
        >
          Done
        </button>
      </div>
    </div>
  );
}

function FileUploadRulesModal({
  title,
  accept,
  maxFileSizeMb,
  allowMultiple,
  maxFiles,
  allowDeviceUpload = true,
  allowDocModule = true,
  docFolderFilter = null,
  anchorY,
  onSave,
  onClose,
}: {
  title: string;
  accept?: string;
  maxFileSizeMb?: number;
  allowMultiple?: boolean;
  maxFiles?: number;
  allowDeviceUpload?: boolean;
  allowDocModule?: boolean;
  docFolderFilter?: string | null;
  anchorY?: number | null;
  onSave: (patch: {
    accept?: string;
    maxFileSizeMb?: number;
    allowMultiple?: boolean;
    maxFiles?: number;
    allowDeviceUpload?: boolean;
    allowDocModule?: boolean;
    docFolderFilter?: string | null;
  }) => void;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const { top, arrowTop } = computeAnchoredDialogStyle(anchorY, 520);
  const [folders, setFolders] = useState<DocFolder[]>([]);

  useEffect(() => {
    let active = true;
    listDocumentFolders()
      .then((data) => {
        if (active) setFolders(data);
      })
      .catch((e) => console.warn('Could not load folders for file upload rules:', e));
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (dialogRef.current && !dialogRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    const timer = setTimeout(() => {
      document.addEventListener('mousedown', handleOutside);
    }, 10);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('mousedown', handleOutside);
    };
  }, [onClose]);

  const presets = [
    { label: 'All files', val: '' },
    { label: 'PDF only', val: '.pdf' },
    { label: 'Images', val: 'image/*,.png,.jpg,.jpeg' },
    { label: 'Documents', val: '.pdf,.doc,.docx,.txt' },
    { label: 'Spreadsheets', val: '.xlsx,.xls,.csv' },
  ];

  return (
    <div
      ref={dialogRef}
      style={{ top: `${top}px` }}
      className="fixed right-[332px] z-40 flex max-h-[88vh] w-[380px] flex-col rounded-xl border border-gray-200 bg-white shadow-2xl origin-right animate-in fade-in zoom-in-95 duration-150"
    >
      {arrowTop !== null && (
        <div
          className="pointer-events-none absolute -right-[7px] z-10 h-3.5 w-3.5 rotate-45 border-r border-t border-gray-200 bg-white"
          style={{ top: `${arrowTop}px` }}
        />
      )}
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
        <div>
          <h3 className="text-sm font-bold text-gray-900">File Upload Rules</h3>
          <p className="text-xs text-gray-500 truncate max-w-[260px]">{title}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        <div className="space-y-1.5">
          <label className="text-xs font-semibold text-gray-700">Accepted File Formats</label>
          <input
            type="text"
            value={accept ?? ''}
            onChange={(e) => onSave({ accept: e.target.value })}
            placeholder="e.g. .pdf, .png, .jpg, image/*"
            className="w-full rounded-md border border-gray-300 bg-white px-2.5 py-1.5 font-mono text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
          />
          <div className="mt-1 flex flex-wrap gap-1">
            {presets.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => onSave({ accept: p.val })}
                className={`rounded border px-2 py-0.5 text-[11px] font-medium transition-colors ${
                  (accept ?? '') === p.val
                    ? 'border-blue-500 bg-blue-50 text-blue-700'
                    : 'border-gray-200 bg-white text-gray-600 hover:border-gray-300'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-1.5">
          <label className="text-xs font-semibold text-gray-700">Max File Size (MB)</label>
          <input
            type="number"
            min={1}
            max={100}
            value={maxFileSizeMb !== null && maxFileSizeMb !== undefined ? maxFileSizeMb : ''}
            placeholder="10"
            onChange={(e) => {
              const raw = e.target.value;
              if (raw === '') {
                onSave({ maxFileSizeMb: null as any });
              } else {
                const parsed = parseInt(raw, 10);
                if (!Number.isNaN(parsed)) {
                  onSave({ maxFileSizeMb: parsed });
                }
              }
            }}
            onBlur={() => {
              if (maxFileSizeMb === null || maxFileSizeMb === undefined || maxFileSizeMb < 1) {
                onSave({ maxFileSizeMb: 10 });
              } else if (maxFileSizeMb > 100) {
                onSave({ maxFileSizeMb: 100 });
              }
            }}
            className="w-full rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
          />
        </div>

        <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-gray-200 bg-gray-50/60 p-3">
          <input
            type="checkbox"
            checked={Boolean(allowMultiple)}
            onChange={(e) => onSave({ allowMultiple: e.target.checked })}
            className="h-4 w-4 rounded border-gray-300 accent-blue-600"
          />
          <div>
            <span className="block text-xs font-semibold text-gray-800">Allow Multiple Files</span>
            <span className="block text-[11px] text-gray-500">Users can upload more than one file</span>
          </div>
        </label>

        {allowMultiple && (
          <div className="space-y-1.5 pl-6">
            <label className="text-xs font-semibold text-gray-700">Max Number of Files</label>
            <input
              type="number"
              min={1}
              max={50}
              value={maxFiles !== null && maxFiles !== undefined ? maxFiles : ''}
              placeholder="5"
              onChange={(e) => {
                const raw = e.target.value;
                if (raw === '') {
                  onSave({ maxFiles: null as any });
                } else {
                  const parsed = parseInt(raw, 10);
                  if (!Number.isNaN(parsed)) {
                    onSave({ maxFiles: parsed });
                  }
                }
              }}
              onBlur={() => {
                if (maxFiles === null || maxFiles === undefined || maxFiles < 1) {
                  onSave({ maxFiles: 5 });
                } else if (maxFiles > 50) {
                  onSave({ maxFiles: 50 });
                }
              }}
              className="w-full rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
            />
          </div>
        )}

        {/* Attachment Sources: Device & Document Module */}
        <div className="space-y-2 border-t border-gray-100 pt-3">
          <label className="text-xs font-semibold text-gray-700">Allowed Attachment Sources</label>
          <div className="space-y-1.5">
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-gray-200 bg-gray-50/60 p-2.5 hover:bg-gray-100/60 transition-colors">
              <input
                type="checkbox"
                checked={allowDeviceUpload}
                onChange={(e) => {
                  const next = e.target.checked;
                  if (!next && !allowDocModule) return; // Must keep at least one source
                  onSave({ allowDeviceUpload: next });
                }}
                className="h-4 w-4 rounded border-gray-300 accent-blue-600"
              />
              <div className="min-w-0 flex-1">
                <span className="block text-xs font-semibold text-gray-800">Local Device Upload</span>
                <span className="block text-[11px] text-gray-500">Users can drag & drop or browse files from their local device</span>
              </div>
            </label>

            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-gray-200 bg-gray-50/60 p-2.5 hover:bg-gray-100/60 transition-colors">
              <input
                type="checkbox"
                checked={allowDocModule}
                onChange={(e) => {
                  const next = e.target.checked;
                  if (!next && !allowDeviceUpload) return; // Must keep at least one source
                  onSave({ allowDocModule: next });
                }}
                className="h-4 w-4 rounded border-gray-300 accent-blue-600"
              />
              <div className="min-w-0 flex-1">
                <span className="block text-xs font-semibold text-gray-800">Attach from Document Module</span>
                <span className="block text-[11px] text-gray-500">Users can select stored documents from CompassX storage</span>
              </div>
            </label>
          </div>
        </div>

        {allowDocModule && folders.length > 0 && (
          <div className="space-y-1.5 pl-6">
            <label className="text-xs font-semibold text-gray-700">Initial Document Folder (Optional)</label>
            <select
              value={docFolderFilter || ''}
              onChange={(e) => onSave({ docFolderFilter: e.target.value || null })}
              className="w-full rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
            >
              <option value="">All folders (unrestricted)</option>
              {folders.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.folder_name}
                </option>
              ))}
            </select>
            <p className="text-[10px] text-gray-400">Pre-selects this folder when opening the document picker modal.</p>
          </div>
        )}
      </div>

      <div className="flex items-center justify-end border-t border-gray-100 bg-gray-50/50 px-4 py-2.5">
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg bg-blue-600 px-4 py-1 text-xs font-semibold text-white shadow-xs hover:bg-blue-700"
        >
          Done
        </button>
      </div>
    </div>
  );
}

function GeneralSettingsModal({
  title,
  fieldName,
  placeholder,
  w,
  h,
  cols,
  required,
  showPlaceholder,
  showRequired = true,
  minRows = 1,
  anchorY,
  onSave,
  onClose,
}: {
  title: string;
  fieldName?: string;
  placeholder?: string;
  w: number;
  h: number;
  cols: number;
  required?: boolean;
  showPlaceholder?: boolean;
  showRequired?: boolean;
  minRows?: number;
  anchorY?: number | null;
  onSave: (patch: { fieldName?: string; placeholder?: string; w?: number; h?: number; required?: boolean }) => void;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const { top, arrowTop } = computeAnchoredDialogStyle(anchorY, 440);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (dialogRef.current && !dialogRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    const timer = setTimeout(() => {
      document.addEventListener('mousedown', handleOutside);
    }, 10);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('mousedown', handleOutside);
    };
  }, [onClose]);

  return (
    <div
      ref={dialogRef}
      style={{ top: `${top}px` }}
      className="fixed right-[332px] z-40 flex max-h-[88vh] w-[380px] flex-col rounded-xl border border-gray-200 bg-white shadow-2xl origin-right animate-in fade-in zoom-in-95 duration-150"
    >
      {arrowTop !== null && (
        <div
          className="pointer-events-none absolute -right-[7px] z-10 h-3.5 w-3.5 rotate-45 border-r border-t border-gray-200 bg-white"
          style={{ top: `${arrowTop}px` }}
        />
      )}
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
        <div>
          <h3 className="text-sm font-bold text-gray-900">General Settings</h3>
          <p className="text-xs text-gray-500 truncate max-w-[260px]">{title}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {/* Storage Key (if applicable) */}
        {fieldName !== undefined && (
          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-semibold text-gray-700">Storage Key (Field Name)</label>
              <InfoTooltip text="Key name used when saving payload to entity records." />
            </div>
            <input
              type="text"
              value={fieldName}
              onChange={(e) => onSave({ fieldName: e.target.value })}
              placeholder="e.g. equipment_type"
              className="w-full rounded-md border border-gray-300 bg-white px-2.5 py-1.5 font-mono text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
            />
          </div>
        )}

        {showPlaceholder && (
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-gray-700">Placeholder / Prompt Text</label>
            <input
              type="text"
              value={placeholder ?? ''}
              onChange={(e) => onSave({ placeholder: e.target.value })}
              placeholder="Optional placeholder hint"
              className="w-full rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
            />
          </div>
        )}

        {/* Grid Sizing */}
        <div className="space-y-1.5">
          <label className="text-xs font-semibold text-gray-700">Grid Sizing</label>
          <div className="grid grid-cols-2 gap-3">
            <div className="flex flex-col gap-1">
              <span className="text-[11px] text-gray-500">Width (Columns 1-{cols})</span>
              <input
                type="number"
                min={1}
                max={cols}
                value={w !== null && w !== undefined && w !== ('' as any) ? w : ''}
                placeholder="6"
                onChange={(e) => {
                  const raw = e.target.value;
                  if (raw === '') {
                    onSave({ w: '' as any });
                  } else {
                    const parsed = parseInt(raw, 10);
                    if (!Number.isNaN(parsed)) {
                      onSave({ w: parsed });
                    }
                  }
                }}
                onBlur={() => {
                  const num = Number(w) || 1;
                  onSave({ w: Math.max(1, Math.min(cols, num)) });
                }}
                className="rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
              />
            </div>
            <div className="flex flex-col gap-1">
              <span className="text-[11px] text-gray-500">Height (Rows)</span>
              <input
                type="number"
                min={minRows}
                max={20}
                value={h !== null && h !== undefined && h !== ('' as any) ? h : ''}
                placeholder={String(minRows)}
                onChange={(e) => {
                  const raw = e.target.value;
                  if (raw === '') {
                    onSave({ h: '' as any });
                  } else {
                    const parsed = parseInt(raw, 10);
                    if (!Number.isNaN(parsed)) {
                      onSave({ h: parsed });
                    }
                  }
                }}
                onBlur={() => {
                  const num = Number(h) || minRows;
                  onSave({ h: Math.max(minRows, Math.min(20, num)) });
                }}
                className="rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs text-gray-800 focus:border-blue-500 focus:outline-none"
              />
            </div>
          </div>
          <p className="text-[10px] text-gray-400">Drag the right edge for columns and the bottom edge for rows. These numbers follow the field.</p>
        </div>

        {/* Required Field Checkbox */}
        {showRequired && (
          <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-gray-200 bg-gray-50/60 p-3">
            <input
              type="checkbox"
              checked={Boolean(required)}
              onChange={(e) => onSave({ required: e.target.checked })}
              className="h-4 w-4 rounded border-gray-300 accent-blue-600"
            />
            <div>
              <span className="block text-xs font-semibold text-gray-800">Required Field</span>
              <span className="block text-[11px] text-gray-500">
                Prevents form submission if this field is left empty
              </span>
            </div>
          </label>
        )}
      </div>

      <div className="flex items-center justify-end border-t border-gray-100 bg-gray-50/50 px-4 py-2.5">
        <button
          type="button"
          onClick={onClose}
          className="rounded-lg bg-blue-600 px-4 py-1 text-xs font-semibold text-white shadow-xs hover:bg-blue-700"
        >
          Done
        </button>
      </div>
    </div>
  );
}

export function FormInspector({
  selectedItem,
  allItems,
  tabs = [],
  cols,
  publishedLists,
  resolvedLists,
  conditions,
  entityType,
  fields = [],
  onPatchItem,
  onRemoveItem,
  onEnsureResolved,
  onOpenConditionModal,
  onCreateGroup,
  onClose,
  showGrid = false,
  onShowGridChange,
  onOpenJson,
  onOpenHistory,
  onDeleteForm,
  deletingForm = false,
}: FormInspectorProps) {
  // Modal state tracker
  const [activeModal, setActiveModal] = useState<
    'visibility' | 'custom_options' | 'file_rules' | 'general_settings' | 'table_config' | 'fill_fields' | null
  >(null);
  const [modalAnchorY, setModalAnchorY] = useState<number | null>(null);
  const [optionsPickerOpen, setOptionsPickerOpen] = useState(false);
  const optionsPickerRef = useRef<HTMLDivElement>(null);
  const [entityTypes, setEntityTypes] = useState<EntityTypeDefinition[]>([]);
  const [affixOpenId, setAffixOpenId] = useState<string | null>(null);

  useEffect(() => {
    api.listEntityTypes().then(setEntityTypes).catch(() => setEntityTypes([]));
  }, []);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (optionsPickerRef.current && !optionsPickerRef.current.contains(e.target as Node)) {
        setOptionsPickerOpen(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  if (!selectedItem) {
    return (
      <aside className="flex h-full w-80 max-w-full shrink-0 flex-col border-l border-gray-200 bg-white">
        <div className="flex items-start justify-between gap-2 border-b border-gray-100 px-4 py-3">
          <div>
            <h3 className="text-sm font-bold text-gray-900">Configuration</h3>
            <p className="mt-0.5 text-[11px] text-gray-500">Options for this form builder</p>
          </div>
          {onClose && (
            <button type="button" onClick={onClose} title="Close configuration" className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700">
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
          <section className="flex flex-col gap-2">
            <h4 className="text-[11px] font-bold uppercase tracking-wider text-gray-500">Canvas</h4>
            <label className="flex items-start justify-between gap-3 rounded-md border border-gray-200 px-3 py-2.5">
              <span>
                <span className="block text-xs font-semibold text-gray-900">Show grid lines</span>
                <span className="mt-0.5 block text-[11px] leading-snug text-gray-500">
                  Dashed cells behind the form so you can see where a field sits.
                </span>
              </span>
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 shrink-0 accent-blue-600"
                checked={showGrid}
                onChange={(e) => onShowGridChange?.(e.target.checked)}
              />
            </label>
          </section>
          <section className="flex flex-col gap-2">
            <h4 className="text-[11px] font-bold uppercase tracking-wider text-gray-500">Form</h4>
            {onOpenHistory && (
              <button
                type="button"
                onClick={onOpenHistory}
                className="flex items-center gap-2 rounded-md border border-gray-200 px-3 py-2.5 text-left text-xs font-semibold text-gray-800 hover:bg-gray-50"
              >
                <History className="h-3.5 w-3.5 text-gray-500" />
                History
              </button>
            )}
            {onOpenJson && (
              <button
                type="button"
                onClick={onOpenJson}
                className="flex items-center gap-2 rounded-md border border-gray-200 px-3 py-2.5 text-left text-xs font-semibold text-gray-800 hover:bg-gray-50"
              >
                <Code2 className="h-3.5 w-3.5 text-gray-500" />
                JSON
              </button>
            )}
            {onDeleteForm && (
              <button
                type="button"
                onClick={onDeleteForm}
                disabled={deletingForm}
                className="flex items-center gap-2 rounded-md border border-red-200 px-3 py-2.5 text-left text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50"
              >
                {deletingForm ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                Delete form layout
              </button>
            )}
          </section>
        </div>
      </aside>
    );
  }

  const isGroup = Boolean(selectedItem.isGroup ?? selectedItem.is_group);
  const isHeader = Boolean(selectedItem.isHeader ?? selectedItem.is_header);

  const availableGroups = allItems
    .filter((it) => it.isGroup)
    .map((it) => ({
      id: it.groupId || it.i,
      title: it.groupTitle || it.label || it.i,
      item: it,
    }));

  const parentGroup = selectedItem.groupId
    ? availableGroups.find((g) => g.id === selectedItem.groupId)
    : null;

  // -------------------------------------------------------------------------
  // 1. Form Group Inspector
  // -------------------------------------------------------------------------
  if (isGroup) {
    const memberCount = allItems.filter(
      (it) => !it.isHeader && !it.isGroup && it.groupId === (selectedItem.groupId || selectedItem.i)
    ).length;
    const hasCondition = Boolean(
      selectedItem.visibilityCondition?.condition_id ||
      selectedItem.visibilityCondition?.rules?.length ||
      selectedItem.visibilityCondition?.field
    );

    return (
      <aside className="flex h-full w-80 max-w-full shrink-0 flex-col border-l border-gray-200 bg-white">
        {/* Title: Inline Editable Group Label */}
        <div className="flex items-start gap-1 px-4 pt-3.5 pb-1">
          <input
            type="text"
            value={selectedItem.label ?? selectedItem.groupTitle ?? ''}
            onChange={(e) =>
              onPatchItem(selectedItem.i, { label: e.target.value, groupTitle: e.target.value })
            }
            placeholder="Untitled Form Group"
            className="min-w-0 flex-1 rounded bg-transparent px-1.5 py-1 text-sm font-bold text-purple-900 placeholder:text-gray-400 hover:bg-gray-50 focus:bg-white focus:outline-none focus:ring-1 focus:ring-purple-500 transition-colors"
          />
          {onClose && (
            <button type="button" onClick={onClose} title="Close field settings" className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700">
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <div className="flex min-h-0 flex-1 flex-col gap-3.5 overflow-y-auto p-4">
          {/* Members Summary */}
          <div className="flex flex-col gap-1.5 pb-1 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-bold text-purple-900">Member Fields</span>
              <span className="rounded bg-purple-100 px-1.5 py-0.5 font-mono text-[10px] font-bold text-purple-800">
                {memberCount} field(s)
              </span>
            </div>
            <p className="text-[11px] text-purple-800 leading-snug">
              Fields assigned to this group will move together and inherit its visibility conditions.
            </p>
          </div>

          {/* Conditional Logic Section */}
          <div className="border-t border-gray-100 pt-3">
            <FormConditionSelector
              key={selectedItem.i}
              condition={selectedItem.visibilityCondition ?? selectedItem.visibility_condition}
              conditions={conditions}
              entityType={entityType}
              onChange={(cond) =>
                onPatchItem(selectedItem.i, {
                  visibilityCondition: cond,
                  visibility_condition: cond,
                })
              }
              onOpenConditionModal={onOpenConditionModal}
            />
          </div>

          {/* General Settings (Grid Sizing) Section */}
          <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Settings2 className="h-3.5 w-3.5 text-gray-500" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                  General Settings
                </span>
                <InfoTooltip text="Grid layout sizing for this container." />
              </div>

              <button
                type="button"
                onClick={(e) => {
                  const anchor = e.currentTarget.getBoundingClientRect().top + e.currentTarget.getBoundingClientRect().height / 2;
                  setModalAnchorY(anchor);
                  setActiveModal('general_settings');
                }}
                title="Configure container size"
                className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
              >
                <MoreVertical className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="flex items-center justify-between text-xs text-gray-600 px-1 py-0.5">
              <span className="text-gray-500">Container Size</span>
              <span className="font-mono text-[11px] font-medium text-gray-700">
                {selectedItem.w} cols &times; {selectedItem.h} rows
              </span>
            </div>
          </div>

          {/* Delete Button */}
          <div className="mt-auto border-t border-gray-100 pt-3">
            <button
              type="button"
              onClick={() => onRemoveItem(selectedItem.i)}
              className="flex w-full items-center justify-center gap-1.5 rounded-md border border-gray-200 py-1.5 text-xs font-medium text-gray-600 hover:border-red-200 hover:bg-red-50 hover:text-red-600 transition-colors"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Delete Group</span>
            </button>
          </div>
        </div>

        {/* Modal for Group General Settings */}
        {activeModal === 'general_settings' && (
          <GeneralSettingsModal
            title={selectedItem.label ?? 'Form Group'}
            w={selectedItem.w}
            h={selectedItem.h}
            cols={cols}
            showRequired={false}
            anchorY={modalAnchorY}
            onSave={(patch) => onPatchItem(selectedItem.i, patch)}
            onClose={() => setActiveModal(null)}
          />
        )}
      </aside>
    );
  }

  // -------------------------------------------------------------------------
  // 2. Section Heading Inspector
  // -------------------------------------------------------------------------
  if (isHeader) {
    const hasCondition = Boolean(
      selectedItem.visibilityCondition?.condition_id ||
      selectedItem.visibilityCondition?.rules?.length ||
      selectedItem.visibilityCondition?.field
    );

    return (
      <aside className="flex h-full w-80 max-w-full shrink-0 flex-col border-l border-gray-200 bg-white">
        {/* Title: Inline Editable Section Label */}
        <div className="flex items-start gap-1 px-4 pt-3.5 pb-1">
          <input
            type="text"
            value={selectedItem.label ?? ''}
            onChange={(e) => onPatchItem(selectedItem.i, { label: e.target.value })}
            placeholder="Section Heading"
            className="min-w-0 flex-1 rounded bg-transparent px-1.5 py-1 text-sm font-bold text-indigo-900 placeholder:text-gray-400 hover:bg-gray-50 focus:bg-white focus:outline-none focus:ring-1 focus:ring-indigo-500 transition-colors"
          />
          {onClose && (
            <button type="button" onClick={onClose} title="Close field settings" className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700">
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <div className="flex min-h-0 flex-1 flex-col gap-3.5 overflow-y-auto p-4">
          {/* Conditional Logic Section */}
          <div className="border-t border-gray-100 pt-3">
            <FormConditionSelector
              key={selectedItem.i}
              condition={selectedItem.visibilityCondition ?? selectedItem.visibility_condition}
              conditions={conditions}
              entityType={entityType}
              onChange={(cond) =>
                onPatchItem(selectedItem.i, {
                  visibilityCondition: cond,
                  visibility_condition: cond,
                })
              }
              onOpenConditionModal={onOpenConditionModal}
            />
          </div>

          {/* General Settings (Grid Sizing) Section */}
          <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Settings2 className="h-3.5 w-3.5 text-gray-500" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                  General Settings
                </span>
                <InfoTooltip text="Grid layout sizing for this section heading." />
              </div>

              <button
                type="button"
                onClick={(e) => {
                  const anchor = e.currentTarget.getBoundingClientRect().top + e.currentTarget.getBoundingClientRect().height / 2;
                  setModalAnchorY(anchor);
                  setActiveModal('general_settings');
                }}
                title="Configure section width"
                className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
              >
                <MoreVertical className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="flex items-center justify-between text-xs text-gray-600 px-1 py-0.5">
              <span className="text-gray-500">Section Width</span>
              <span className="font-mono text-[11px] font-medium text-gray-700">
                {selectedItem.w} cols &times; {selectedItem.h} rows
              </span>
            </div>
          </div>

          {/* Delete Button */}
          <div className="mt-auto border-t border-gray-100 pt-3">
            <button
              type="button"
              onClick={() => onRemoveItem(selectedItem.i)}
              className="flex w-full items-center justify-center gap-1.5 rounded-md border border-gray-200 py-1.5 text-xs font-medium text-gray-600 hover:border-red-200 hover:bg-red-50 hover:text-red-600 transition-colors"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Delete Section</span>
            </button>
          </div>
        </div>

        {/* Modal for Section General Settings */}
        {activeModal === 'general_settings' && (
          <GeneralSettingsModal
            title={selectedItem.label ?? 'Section Heading'}
            w={selectedItem.w}
            h={selectedItem.h}
            cols={cols}
            showRequired={false}
            anchorY={modalAnchorY}
            onSave={(patch) => onPatchItem(selectedItem.i, patch)}
            onClose={() => setActiveModal(null)}
          />
        )}
      </aside>
    );
  }

  // -------------------------------------------------------------------------
  // 3. Regular Form Field Inspector
  // -------------------------------------------------------------------------
  const fieldType = selectedItem.fieldType || 'text';
  const isOptionsType = ['selection', 'checkbox_group', 'dropdown', 'select', 'checklist'].includes(
    fieldType
  );
  const isTableType = fieldType === 'table';
  const isFileType = ['file', 'file_attachment', 'attachment'].includes(fieldType);

  const optionLists = publishedLists.filter((l) => l.kind === 'options');
  const checklistLists = publishedLists.filter((l) => l.kind === 'checklist');
  const relevantLists = fieldType === 'checklist' ? checklistLists : optionLists;

  const resolved = selectedItem.optionsList ? resolvedLists[selectedItem.optionsList] : null;

  // Extra columns of the list that a one-choice field shows, and the fields they fill
  const registeredField = fields.find((field) => field.field_name === selectedItem.fieldName);
  const shownList = bindFieldChoices(selectedItem, registeredField).optionsList;
  const listDetails = ['dropdown', 'selection'].includes(fieldType) && shownList ? resolvedLists[shownList]?.details : null;
  const fillPairs = Object.entries(fillFieldsOf(selectedItem)).map(([column, target]) => {
    const source = listDetails?.columns.find((entry) => entry.key === column);
    const field = fields.find((entry) => entry.field_name === target);
    return {
      column,
      text: `${source?.label ?? column} → ${(field?.label || '').trim() || target}`,
      works: Boolean(source) && canFill(source.type, field?.field_type),
    };
  });
  const openFillFields = (e: React.MouseEvent<HTMLButtonElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    setModalAnchorY(box.top + box.height / 2);
    setActiveModal('fill_fields');
  };

  // Configuration check states
  const hasOptions = Boolean(
    selectedItem.optionsList || (selectedItem.options && selectedItem.options.length > 0)
  );
  const hasCondition = Boolean(
    selectedItem.visibilityCondition?.condition_id ||
    selectedItem.visibilityCondition?.rules?.length ||
    selectedItem.visibilityCondition?.field
  );
  const hasGroup = Boolean(selectedItem.groupId);

  return (
    <aside className="flex h-full w-80 max-w-full shrink-0 flex-col border-l border-gray-200 bg-white">
      {/* Panel Title: Inline Editable Field Label */}
      <div className="flex items-start gap-1 px-4 pt-3.5 pb-1">
        <input
          type="text"
          value={registryFieldLabel(selectedItem, fields)}
          readOnly={Boolean((fields.find((field) => field.field_name === selectedItem.fieldName)?.label || '').trim())}
          title="This label comes from the entity field."
          onChange={(e) => {
            if ((fields.find((field) => field.field_name === selectedItem.fieldName)?.label || '').trim()) return;
            onPatchItem(selectedItem.i, { label: e.target.value });
          }}
          placeholder="Untitled Field"
          className="min-w-0 flex-1 rounded bg-transparent px-1.5 py-1 text-sm font-bold text-gray-900 placeholder:text-gray-400 read-only:cursor-default hover:bg-gray-50 focus:bg-white focus:outline-none focus:ring-1 focus:ring-blue-500 read-only:hover:bg-transparent read-only:focus:ring-0 transition-colors"
        />
        {onClose && (
          <button type="button" onClick={onClose} title="Close field settings" className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700">
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {/* Single Continuous Panel with 1-Level Progressive Sections */}
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
        {/* Field Type (registry-defined, read-only) */}
        <InspectorField label="Field Type">
          <div className="flex items-center gap-1.5">
            <span
              className="inline-flex items-center rounded-md border border-gray-200 bg-gray-100 px-2 py-0.5 font-mono text-[11px] font-medium text-gray-700"
              title="Type is defined in the Entity Designer and cannot be changed here."
            >
              {selectedItem.fieldType ?? 'text'}
            </span>
            <InfoTooltip text="Field type is defined in the Entity Designer and cannot be changed in the form builder." />
          </div>
        </InspectorField>

        {fieldType === 'entity_reference' && (
          <InspectorField label="Points at">
            {(() => {
              const registered = fields.find((field) => field.field_name === selectedItem.fieldName);
              const target = (registered?.reference_entity_type || '').trim();
              const entity = entityTypes.find((item) => item.name === target);
              const name = target ? (entity?.display_name || catalogLabel(target)) : 'Not chosen';
              const count = registered?.reference_multiple ? 'Many' : 'One';
              return (
                <div>
                  <div className="rounded-md border border-gray-200 bg-gray-100 px-2 py-1.5 text-xs text-gray-700">
                    {target ? `${name} · ${count}` : name}
                  </div>
                  <p className="mt-1 text-[10px] text-gray-400">Set on the entity field. This form uses that choice.</p>
                </div>
              );
            })()}
          </InspectorField>
        )}

        {/* Placeholder (if plain text / number input) */}
        {!isOptionsType && !isFileType && !isTableType && (
          <InspectorField label="Placeholder / Prompt">
            <input
              value={selectedItem.placeholder ?? ''}
              onChange={(e) => onPatchItem(selectedItem.i, { placeholder: e.target.value })}
              placeholder="Optional prompt text"
              className={INPUT_CLS}
            />
          </InspectorField>
        )}

        {supportsInputAffix(fieldType) && (() => {
          const prefix = (selectedItem.inputPrefix ?? selectedItem.input_prefix ?? '').trim();
          const suffix = (selectedItem.inputSuffix ?? selectedItem.input_suffix ?? '').trim();
          const showAffix = Boolean(prefix || suffix) || affixOpenId === selectedItem.i;
          return (
            <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                    Prefix &amp; Suffix
                  </span>
                  <InfoTooltip text="Fixed text beside the value, such as $ or KG. It is not saved with the record." />
                </div>
                {!showAffix ? (
                  <button
                    type="button"
                    onClick={() => setAffixOpenId(selectedItem.i)}
                    title="Add a prefix or suffix"
                    className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
                  >
                    <Plus className="h-3.5 w-3.5" />
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      onPatchItem(selectedItem.i, { inputPrefix: null, inputSuffix: null });
                      setAffixOpenId(null);
                    }}
                    title="Remove prefix and suffix"
                    className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600 transition-colors"
                  >
                    <Minus className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
              {showAffix && (
                <div className="flex flex-col gap-2">
                  <div className="grid grid-cols-2 gap-2">
                    <InspectorField label="Prefix">
                      <input
                        value={selectedItem.inputPrefix ?? selectedItem.input_prefix ?? ''}
                        onChange={(e) => onPatchItem(selectedItem.i, { inputPrefix: e.target.value })}
                        placeholder="e.g. $"
                        className={INPUT_CLS}
                      />
                    </InspectorField>
                    <InspectorField label="Suffix">
                      <input
                        value={selectedItem.inputSuffix ?? selectedItem.input_suffix ?? ''}
                        onChange={(e) => onPatchItem(selectedItem.i, { inputSuffix: e.target.value })}
                        placeholder="e.g. KG"
                        className={INPUT_CLS}
                      />
                    </InspectorField>
                  </div>
                  <p className="text-[10px] leading-snug text-gray-400">
                    Shown beside the box. The saved value is only what the person types.
                  </p>
                </div>
              )}
            </div>
          );
        })()}

        {/* -------------------------------------------------------------------
            High-Level Section 1A: Table Configuration (Progressive 1-Level)
        ------------------------------------------------------------------- */}
        {isTableType && (
          <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Table2 className="h-3.5 w-3.5 text-blue-700" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                  Table Configuration
                </span>
                <InfoTooltip text="Configure dynamic grid columns, headers, and row constraints." />
              </div>

              <button
                type="button"
                onClick={(e) => {
                  const anchor =
                    e.currentTarget.getBoundingClientRect().top +
                    e.currentTarget.getBoundingClientRect().height / 2;
                  setModalAnchorY(anchor);
                  setActiveModal('table_config');
                }}
                title="Configure table columns & row rules"
                className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
              >
                <MoreVertical className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="flex flex-col gap-1.5 rounded-lg border border-gray-200/80 bg-gray-50/60 p-2.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-gray-700">
                  {(selectedItem.options?.length ?? 0) === 0
                    ? '3 columns (default)'
                    : `${selectedItem.options?.length} column${(selectedItem.options?.length ?? 0) === 1 ? '' : 's'}`}
                </span>
                <button
                  type="button"
                  onClick={(e) => {
                    const anchor =
                      e.currentTarget.getBoundingClientRect().top +
                      e.currentTarget.getBoundingClientRect().height / 2;
                    setModalAnchorY(anchor);
                    setActiveModal('table_config');
                  }}
                  className="text-[11px] font-medium text-blue-600 hover:underline"
                >
                  Edit columns
                </button>
              </div>

              {/* Column pill preview */}
              <div className="flex flex-wrap gap-1">
                {(selectedItem.options && selectedItem.options.length > 0
                  ? selectedItem.options
                  : ['Column 1', 'Column 2', 'Column 3']
                ).map((col, idx) => (
                  <span
                    key={idx}
                    className="inline-flex items-center rounded border border-gray-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-gray-600"
                  >
                    {col}
                  </span>
                ))}
              </div>

              {/* Row rules subtext if configured */}
              {(selectedItem.minRows || selectedItem.maxRows || selectedItem.allowAddRows === false || selectedItem.allowDeleteRows === false || selectedItem.showSerialNumber || selectedItem.show_serial_number) && (
                <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 border-t border-gray-200/60 pt-1 text-[10px] text-gray-500">
                  {selectedItem.minRows ? <span>Min: {selectedItem.minRows}</span> : null}
                  {selectedItem.maxRows ? <span>Max: {selectedItem.maxRows}</span> : null}
                  {selectedItem.allowAddRows === false ? <span>Add: disabled</span> : null}
                  {selectedItem.allowDeleteRows === false ? <span>Delete: disabled</span> : null}
                  {(selectedItem.showSerialNumber || selectedItem.show_serial_number) ? <span>Serial numbers</span> : null}
                </div>
              )}
            </div>
          </div>
        )}

        {/* -------------------------------------------------------------------
            High-Level Section 1B: Options & Choices (Progressive 1-Level)
        ------------------------------------------------------------------- */}
        {isOptionsType && (
          <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <ListFilter className="h-3.5 w-3.5 text-gray-500" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                  Options & Choices
                </span>
                <InfoTooltip text="Source of selectable choices or checklist tasks for this field." />
              </div>

              {!hasOptions && (
                <div ref={optionsPickerRef} className="relative">
                  <button
                    type="button"
                    onClick={() => setOptionsPickerOpen((v) => !v)}
                    title="Add options or list"
                    className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
                  >
                    <Plus className="h-3.5 w-3.5" />
                  </button>

                  {optionsPickerOpen && (
                    <div className="absolute right-0 top-full z-40 mt-1 w-56 rounded-lg border border-gray-200 bg-white p-1.5 shadow-xl text-xs">
                      <div className="px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-gray-400">
                        {fieldType === 'checklist' ? 'Checklist Lists' : 'Central Shared Lists'}
                      </div>
                      {relevantLists.map((l) => (
                        <button
                          key={l.list_key}
                          type="button"
                          onClick={() => {
                            setOptionsPickerOpen(false);
                            onPatchItem(selectedItem.i, {
                              optionsList: l.list_key,
                              hiddenOptions: [],
                              fillFields: {},
                            });
                            onEnsureResolved([l.list_key]);
                          }}
                          className="flex w-full items-center justify-between rounded px-2 py-1.5 text-left text-gray-700 hover:bg-gray-50 hover:text-blue-600"
                        >
                          <span className="truncate">{l.list_key}</span>
                          <span className="font-mono text-[10px] text-gray-400">
                            v{l.published_version}
                          </span>
                        </button>
                      ))}
                      {relevantLists.length === 0 && (
                        <div className="px-2 py-1 text-[11px] text-gray-400 italic">
                          No central lists found.
                        </div>
                      )}
                      {fieldType !== 'checklist' && (
                        <>
                          <div className="my-1 border-t border-gray-100" />
                          <button
                            type="button"
                            onClick={() => {
                              setOptionsPickerOpen(false);
                              onPatchItem(selectedItem.i, {
                                optionsList: null,
                                options: selectedItem.options?.length
                                  ? selectedItem.options
                                  : ['Option 1', 'Option 2'],
                                hiddenOptions: [],
                                fillFields: {},
                              });
                            }}
                            className="flex w-full items-center gap-1.5 rounded px-2 py-1.5 text-left font-medium text-blue-600 hover:bg-blue-50"
                          >
                            <Plus className="h-3.5 w-3.5" />
                            <span>Custom Choices (Form-specific)</span>
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>

            {hasOptions && (
              <div className="flex items-center gap-1.5">
                <select
                  value={selectedItem.optionsList ? selectedItem.optionsList : '__custom__'}
                  onChange={(e) => {
                    const val = e.target.value;
                    if (val === '__custom__') {
                      onPatchItem(selectedItem.i, {
                        optionsList: null,
                        options: selectedItem.options?.length
                          ? selectedItem.options
                          : ['Option 1', 'Option 2'],
                        hiddenOptions: [],
                        fillFields: {},
                      });
                    } else {
                      onPatchItem(selectedItem.i, { optionsList: val, hiddenOptions: [], fillFields: {} });
                      onEnsureResolved([val]);
                    }
                  }}
                  className={`${INPUT_CLS} flex-1 text-xs`}
                >
                  <optgroup
                    label={fieldType === 'checklist' ? 'Checklists' : 'Central Shared Lists'}
                  >
                    {relevantLists.map((l) => (
                      <option key={l.list_key} value={l.list_key}>
                        List: {l.list_key} (v{l.published_version})
                      </option>
                    ))}
                  </optgroup>
                  {fieldType !== 'checklist' && (
                    <optgroup label="Form Specific">
                      <option value="__custom__">
                        Custom Choices ({selectedItem.options?.length || 0} items)
                      </option>
                    </optgroup>
                  )}
                </select>

                {/* ⋯ Deep Configuration Popover / Modal Button */}
                <button
                  type="button"
                  onClick={(e) => {
                    const anchor = e.currentTarget.getBoundingClientRect().top + e.currentTarget.getBoundingClientRect().height / 2;
                    setModalAnchorY(anchor);
                    if (selectedItem.optionsList) {
                      onEnsureResolved([selectedItem.optionsList]);
                      setActiveModal('visibility');
                    } else {
                      setActiveModal('custom_options');
                    }
                  }}
                  title={
                    selectedItem.optionsList
                      ? 'Configure item visibility on form'
                      : 'Edit custom choices'
                  }
                  className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
                >
                  <MoreVertical className="h-3.5 w-3.5" />
                </button>

                {/* Remove Options Button */}
                <button
                  type="button"
                  onClick={() =>
                    onPatchItem(selectedItem.i, {
                      options: [],
                      optionsList: null,
                      hiddenOptions: [],
                      fillFields: {},
                    })
                  }
                  title="Remove options configuration"
                  className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600 transition-colors"
                >
                  <Minus className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            {/* Subtle Summary Subtext if items are hidden */}
            {hasOptions && selectedItem.optionsList && selectedItem.hiddenOptions && selectedItem.hiddenOptions.length > 0 && (
              <div className="flex items-center justify-between text-[11px] text-gray-500">
                <span>{selectedItem.hiddenOptions.length} item(s) hidden</span>
                <button
                  type="button"
                  onClick={(e) => {
                    const anchor = e.currentTarget.getBoundingClientRect().top + e.currentTarget.getBoundingClientRect().height / 2;
                    setModalAnchorY(anchor);
                    onEnsureResolved([selectedItem.optionsList]);
                    setActiveModal('visibility');
                  }}
                  className="font-medium text-blue-600 hover:underline"
                >
                  Edit visibility
                </button>
              </div>
            )}
          </div>
        )}

        {/* -------------------------------------------------------------------
            High-Level Section 1C: Fields Filled From The List (Progressive 1-Level)
        ------------------------------------------------------------------- */}
        {(listDetails || fillPairs.length > 0) && (
          <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <CornerDownRight className="h-3.5 w-3.5 text-gray-500" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                  Fill Other Fields
                </span>
                <InfoTooltip text="Copies the other columns of the chosen row into fields of the record. People cannot change a filled value on the form." />
              </div>

              {fillPairs.length === 0 && (
                <button
                  type="button"
                  onClick={openFillFields}
                  title="Choose the fields to fill"
                  className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
                >
                  <Plus className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            {fillPairs.length > 0 && (
              <div className="flex items-start gap-1.5">
                <ul className="flex min-w-0 flex-1 flex-col gap-1 px-1 py-0.5 text-xs text-gray-600">
                  {fillPairs.map((pair) => (
                    <li
                      key={pair.column}
                      title={pair.works ? undefined : 'This column or field has changed, so nothing is filled. Choose it again or remove it.'}
                      className={`truncate ${pair.works ? '' : 'text-amber-700'}`}
                    >
                      {pair.text}
                    </li>
                  ))}
                </ul>
                {listDetails && (
                  <button
                    type="button"
                    onClick={openFillFields}
                    title="Choose the fields to fill"
                    className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
                  >
                    <MoreVertical className="h-3.5 w-3.5" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onPatchItem(selectedItem.i, { fillFields: {} })}
                  title="Stop filling other fields"
                  className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600 transition-colors"
                >
                  <Minus className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
          </div>
        )}

        {/* -------------------------------------------------------------------
            High-Level Section 2: Conditional Logic (Progressive 1-Level)
        ------------------------------------------------------------------- */}
        <div className="border-t border-gray-100 pt-3">
          <FormConditionSelector
            key={selectedItem.i}
            condition={selectedItem.visibilityCondition ?? selectedItem.visibility_condition}
            conditions={conditions}
            entityType={entityType}
            onChange={(cond) =>
              onPatchItem(selectedItem.i, {
                visibilityCondition: cond,
                visibility_condition: cond,
              })
            }
            onOpenConditionModal={onOpenConditionModal}
            inheritedGroupCondition={
              parentGroup
                ? parentGroup.item.visibilityCondition ?? parentGroup.item.visibility_condition
                : null
            }
            groupTitle={parentGroup?.title}
          />
        </div>

        {/* -------------------------------------------------------------------
            High-Level Section 3: Form Group (Progressive 1-Level)
        ------------------------------------------------------------------- */}
        <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5">
              <Layers className="h-3.5 w-3.5 text-gray-500" />
              <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                Form Group
              </span>
              <InfoTooltip text="Assign field to a container that cascades visibility rules and moves as a unit." />
            </div>

            {!hasGroup && (
              <button
                type="button"
                onClick={() => {
                  if (availableGroups.length > 0) {
                    onPatchItem(selectedItem.i, {
                      groupId: availableGroups[0].id,
                      groupTitle: availableGroups[0].title,
                    });
                  } else {
                    const newId = onCreateGroup();
                    onPatchItem(selectedItem.i, { groupId: newId });
                  }
                }}
                title="Assign to form group"
                className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          {hasGroup && (
            <div className="flex items-center gap-1.5">
              <select
                value={selectedItem.groupId ?? ''}
                onChange={(e) => {
                  const val = e.target.value;
                  if (val === '__new__') {
                    const newId = onCreateGroup();
                    onPatchItem(selectedItem.i, { groupId: newId });
                  } else {
                    const match = availableGroups.find((g) => g.id === val);
                    onPatchItem(selectedItem.i, {
                      groupId: val || null,
                      groupTitle: match ? match.title : null,
                    });
                  }
                }}
                className={`${INPUT_CLS} flex-1 text-xs`}
              >
                {availableGroups.map((g) => (
                  <option key={g.id} value={g.id}>
                    Group: {g.title}
                  </option>
                ))}
                <option value="__new__">+ Create new group…</option>
              </select>

              <button
                type="button"
                onClick={() => onPatchItem(selectedItem.i, { groupId: null, groupTitle: null })}
                title="Unassign Group"
                className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600 transition-colors"
              >
                <Minus className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </div>

        {/* -------------------------------------------------------------------
            High-Level Section: Assigned Tab (Multi-Tab Master Form)
        ------------------------------------------------------------------- */}
        {tabs && tabs.length > 1 && (
          <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Layers className="h-3.5 w-3.5 text-blue-600" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                  Assigned Tab
                </span>
                <InfoTooltip text="Assign this field or section to a specific tab on the master form." />
              </div>
            </div>
            <select
              value={selectedItem.tabId ?? selectedItem.tab_id ?? tabs[0]?.id ?? 'general'}
              onChange={(e) => onPatchItem(selectedItem.i, { tabId: e.target.value, tab_id: e.target.value })}
              className={INPUT_CLS}
            >
              {tabs.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label} ({t.id})
                </option>
              ))}
            </select>
          </div>
        )}

        {/* -------------------------------------------------------------------
            High-Level Section 4: File Upload Rules (if File Type)
        ------------------------------------------------------------------- */}
        {isFileType && (
          <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Paperclip className="h-3.5 w-3.5 text-gray-500" />
                <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                  File Upload Rules
                </span>
                <InfoTooltip text="File format constraints, size limits, and multi-file options." />
              </div>

              <button
                type="button"
                onClick={(e) => {
                  const anchor = e.currentTarget.getBoundingClientRect().top + e.currentTarget.getBoundingClientRect().height / 2;
                  setModalAnchorY(anchor);
                  setActiveModal('file_rules');
                }}
                title="Configure file upload rules"
                className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
              >
                <MoreVertical className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="flex flex-col gap-1 text-xs text-gray-600 px-1 py-0.5">
              <div className="flex items-center justify-between">
                <span className="truncate font-mono text-[11px]">
                  {selectedItem.accept ? selectedItem.accept : 'All file types'}
                </span>
                <span className="shrink-0 font-medium text-[10px] text-gray-400">
                  {selectedItem.maxFileSizeMb ?? 10}MB{' '}
                  {selectedItem.allowMultiple
                    ? `• up to ${selectedItem.maxFiles ?? 5}`
                    : '• single'}
                </span>
              </div>
              <div className="flex items-center gap-1.5 pt-0.5">
                <span className="text-[10px] text-gray-400">Sources:</span>
                {(selectedItem.allowDeviceUpload ?? selectedItem.allow_device_upload ?? true) && (
                  <span className="rounded bg-gray-100 px-1.5 py-0.5 font-medium text-[10px] text-gray-700">
                    Device
                  </span>
                )}
                {(selectedItem.allowDocModule ?? selectedItem.allow_doc_module ?? true) && (
                  <span className="rounded bg-gray-100 px-1.5 py-0.5 font-medium text-[10px] text-gray-700 flex items-center gap-1">
                    <Folder className="h-2.5 w-2.5 text-gray-500" />
                    Doc Library
                  </span>
                )}
              </div>
            </div>
          </div>
        )}

        {/* -------------------------------------------------------------------
            High-Level Section 5: General Settings (Key, Grid, Required)
        ------------------------------------------------------------------- */}
        <div className="flex flex-col gap-2 border-t border-gray-100 pt-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5">
              <Settings2 className="h-3.5 w-3.5 text-gray-500" />
              <span className="text-[11px] font-bold uppercase tracking-wider text-gray-700">
                General Settings
              </span>
              <InfoTooltip text="Storage key name, grid layout sizing, and validation rules." />
            </div>

            <button
              type="button"
              onClick={(e) => {
                const anchor = e.currentTarget.getBoundingClientRect().top + e.currentTarget.getBoundingClientRect().height / 2;
                setModalAnchorY(anchor);
                setActiveModal('general_settings');
              }}
              title="Configure general settings"
              className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
            >
              <MoreVertical className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="flex items-center justify-between text-xs text-gray-600 px-1 py-0.5">
            <div className="flex items-center gap-1.5 truncate">
              <span className="truncate font-mono text-[11px] text-gray-700">
                {selectedItem.fieldName ? selectedItem.fieldName : selectedItem.i}
              </span>
              {selectedItem.required && (
                <span className="rounded border border-amber-200 bg-amber-50 px-1 py-0.2 text-[9px] font-bold text-amber-700">
                  Required
                </span>
              )}
            </div>
            <span className="shrink-0 font-medium text-[10px] text-gray-400">
              {selectedItem.w}&times;{selectedItem.h} grid
            </span>
          </div>
        </div>

        {/* Remove Field Button */}
        <div className="mt-auto border-t border-gray-100 pt-3">
          <button
            type="button"
            onClick={() => onRemoveItem(selectedItem.i)}
            className="flex w-full items-center justify-center gap-1.5 rounded-md border border-gray-200 py-1.5 text-xs font-medium text-gray-600 hover:border-red-200 hover:bg-red-50 hover:text-red-600 transition-colors"
          >
            <Trash2 className="h-3.5 w-3.5" />
            <span>Remove Field from Form</span>
          </button>
        </div>
      </div>

      {/* ---------------------------------------------------------------------
          Modals for Deep Configuration
      --------------------------------------------------------------------- */}
      {activeModal === 'visibility' && selectedItem.optionsList && (
        <ItemVisibilityModal
          title={selectedItem.label ?? 'Field'}
          listKey={selectedItem.optionsList}
          items={resolved?.items ?? []}
          hiddenOptions={selectedItem.hiddenOptions ?? []}
          anchorY={modalAnchorY}
          onSave={(hidden) => onPatchItem(selectedItem.i, { hiddenOptions: hidden })}
          onClose={() => setActiveModal(null)}
        />
      )}

      {activeModal === 'fill_fields' && listDetails && (
        <FillFieldsDialog
          item={selectedItem}
          items={allItems}
          fields={fields}
          details={listDetails}
          anchorY={modalAnchorY}
          onChange={(fillFields) => onPatchItem(selectedItem.i, { fillFields })}
          onClose={() => setActiveModal(null)}
        />
      )}

      {activeModal === 'table_config' && isTableType && (
        <TableConfigModal
          title={selectedItem.label ?? 'Table Field'}
          options={selectedItem.options ?? []}
          minRows={selectedItem.minRows}
          maxRows={selectedItem.maxRows}
          allowAddRows={selectedItem.allowAddRows ?? true}
          allowDeleteRows={selectedItem.allowDeleteRows ?? true}
          emptyStateText={selectedItem.emptyStateText}
          showSerialNumber={Boolean(selectedItem.showSerialNumber ?? selectedItem.show_serial_number)}
          anchorY={modalAnchorY}
          onSave={(patch) => onPatchItem(selectedItem.i, patch)}
          onClose={() => setActiveModal(null)}
        />
      )}

      {activeModal === 'custom_options' && (
        <CustomOptionsModal
          title={selectedItem.label ?? 'Field'}
          options={selectedItem.options ?? []}
          anchorY={modalAnchorY}
          onSave={(opts) => onPatchItem(selectedItem.i, { options: opts })}
          onClose={() => setActiveModal(null)}
        />
      )}

      {activeModal === 'file_rules' && (
        <FileUploadRulesModal
          title={selectedItem.label ?? 'File Field'}
          accept={selectedItem.accept}
          maxFileSizeMb={selectedItem.maxFileSizeMb}
          allowMultiple={selectedItem.allowMultiple}
          maxFiles={selectedItem.maxFiles}
          allowDeviceUpload={selectedItem.allowDeviceUpload ?? selectedItem.allow_device_upload ?? true}
          allowDocModule={selectedItem.allowDocModule ?? selectedItem.allow_doc_module ?? true}
          docFolderFilter={selectedItem.docFolderFilter ?? selectedItem.doc_folder_filter ?? null}
          anchorY={modalAnchorY}
          onSave={(patch) => onPatchItem(selectedItem.i, patch)}
          onClose={() => setActiveModal(null)}
        />
      )}

      {activeModal === 'general_settings' && (
        <GeneralSettingsModal
          title={selectedItem.label ?? 'Field'}
          fieldName={selectedItem.fieldName}
          placeholder={selectedItem.placeholder}
          w={selectedItem.w}
          h={selectedItem.h}
          cols={cols}
          required={selectedItem.required}
          minRows={minRowsForItem(selectedItem)}
          showPlaceholder={!isOptionsType && !isFileType && !isTableType}
          anchorY={modalAnchorY}
          onSave={(patch) => onPatchItem(selectedItem.i, patch)}
          onClose={() => setActiveModal(null)}
        />
      )}
    </aside>
  );
}
