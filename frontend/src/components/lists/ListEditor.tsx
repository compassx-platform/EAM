import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react';
import {
  ArrowLeft,
  CheckCircle2,
  GripVertical,
  Loader2,
  Plus,
  Rocket,
  Save,
  Trash2,
  X,
  ListChecks,
  CheckSquare,
  GitCommitHorizontal,
  Link2,
  History,
  Calendar,
} from 'lucide-react';
import { api } from '../../api/client';
import type { ChecklistItem, ListColumn, ListColumnType, ListDefinition, ListDetails, ListKind } from '../../types';

const INPUT_BASE =
  'rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-sm text-gray-800 placeholder:text-gray-300 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500';
const INPUT = `w-full ${INPUT_BASE}`;
const ADD_BUTTON =
  'flex items-center gap-1 whitespace-nowrap rounded-md border border-dashed border-gray-300 px-2 py-1 text-xs font-medium text-gray-500 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700';

const PLAIN_NUMBER = /^[+-]?(\d+(\.\d*)?|\.\d+)$/;

/** A column on screen. A new one has no key until the list is saved. */
interface EditorColumn extends ListColumn {
  id: string;
}

function freshKey() {
  return Math.random().toString(36).slice(2, 10);
}

function freshKeys(count: number) {
  return Array.from({ length: count }, freshKey);
}

/** A readable key for a new column, such as "weight". */
function columnKey(label: string, taken: Set<string>) {
  const base =
    label.trim().toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '_').replace(/^_+|_+$/g, '').slice(0, 40) || 'column';
  let key = base;
  for (let n = 2; taken.has(key); n += 1) key = `${base}_${n}`;
  return key;
}

function DragHandle({
  index,
  dragging,
  steady = false,
  onDragStart,
}: {
  index: number;
  dragging: boolean;
  /** Keeps its width while hidden, so the columns of a row stay under their names. */
  steady?: boolean;
  onDragStart: (index: number, event: DragEvent) => void;
}) {
  return (
    <span
      draggable
      onDragStart={(event) => onDragStart(index, event)}
      className={`shrink-0 cursor-grab overflow-hidden text-gray-400 transition-all active:cursor-grabbing ${
        dragging ? 'w-4 opacity-100' : `${steady ? 'w-4' : 'w-0 group-hover:w-4'} opacity-0 group-hover:opacity-100`
      }`}
      title="Drag to reorder"
      aria-label="Drag to reorder"
    >
      <GripVertical className="h-3.5 w-3.5" />
    </span>
  );
}

interface ListEditorProps {
  listKey: string; // 'new' for a fresh list
  onBack: () => void;
  onChanged: () => void;
}

export function ListEditor({ listKey, onBack, onChanged }: ListEditorProps) {
  const isNew = listKey === 'new';
  const [loading, setLoading] = useState(!isNew);
  const [loaded, setLoaded] = useState(isNew);
  const [key, setKey] = useState(isNew ? '' : listKey);
  const [kind, setKind] = useState<ListKind>('options');
  const [description, setDescription] = useState('');
  const [items, setItems] = useState<Array<string | ChecklistItem>>([]);
  const [rowKeys, setRowKeys] = useState<string[]>([]);
  const [columns, setColumns] = useState<EditorColumn[]>([]);
  /** Values of the extra columns as they were typed, by row key and column id. */
  const [cells, setCells] = useState<Record<string, Record<string, string>>>({});
  /** Rows of the kind that is not on screen, so changing the kind and back loses nothing. */
  const otherRows = useRef<Partial<Record<ListKind, { items: typeof items; rowKeys: string[] }>>>({});
  /** The list this screen has saved. A new list may not replace another one that exists. */
  const savedKey = useRef(isNew ? null : listKey);
  const itemsRef = useRef(items);
  const keysRef = useRef(rowKeys);
  const draggingKey = useRef<string | null>(null);
  itemsRef.current = items;
  keysRef.current = rowKeys;
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [versions, setVersions] = useState<ListDefinition[]>([]);
  const [usage, setUsage] = useState<{ field_count: number; form_item_count: number } | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [dragIndex, setDragIndex] = useState<number | null>(null);

  const showRows = (list: ListDefinition) => {
    const keys = freshKeys(list.items.length);
    setKind(list.kind);
    setItems(list.items);
    setRowKeys(keys);
    setColumns((list.details?.columns ?? []).map((column) => ({ ...column, id: column.key })));
    setCells(Object.fromEntries(list.items.map((item, idx) => {
      const row = typeof item === 'string' ? list.details?.rows[item] ?? {} : {};
      return [keys[idx], Object.fromEntries(Object.entries(row).map(([id, value]) => [id, String(value)]))];
    })));
    otherRows.current = {};
  };

  useEffect(() => {
    if (isNew) return;
    let cancelled = false;
    (async () => {
      try {
        const list = await api.getList(listKey);
        if (cancelled) return;
        showRows(list);
        setDescription(list.description ?? '');
        const [vers, use] = await Promise.all([
          api.listListVersions(listKey).catch(() => []),
          api.getListUsage(listKey).catch(() => null),
        ]);
        if (cancelled) return;
        setVersions(vers);
        setUsage(use);
      } catch (e: any) {
        if (cancelled) return;
        setErr(e.message);
      } finally {
        if (!cancelled) setLoaded(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [isNew, listKey]);

  const flash = (kind2: 'ok' | 'err', text: string) => {
    setNotice({ kind: kind2, text });
    window.setTimeout(() => setNotice(null), 4000);
  };

  const optionItems = useMemo(
    () => items.filter((i): i is string => typeof i === 'string'),
    [items]
  );
  const checklistItems = useMemo(
    () => items.filter((i): i is ChecklistItem => typeof i !== 'string'),
    [items]
  );

  const latestVersion = useMemo(() => {
    const pub = versions.find((v) => v.status === 'published');
    if (pub) return pub.version_label;
    if (versions.length > 0) return versions[0].version_label;
    return 'v1 (draft)';
  }, [versions]);

  const handleRestoreVersionItems = (snap: ListDefinition) => {
    showRows(snap);
    if (snap.description) setDescription(snap.description);
    setHistoryOpen(false);
    setErr(null);
    flash('ok', `Restored items from ${snap.version_label} into draft.`);
  };

  const setOption = (idx: number, value: string) => {
    setItems((prev) => prev.map((it, i) => (i === idx ? value : it)));
  };

  const addOption = () => {
    let n = optionItems.length + 1;
    while (optionItems.includes(`Option ${n}`)) n += 1;
    setItems((prev) => [...prev, `Option ${n}`]);
    setRowKeys((prev) => [...prev, freshKey()]);
  };

  const changeKind = (next: ListKind) => {
    otherRows.current[kind] = { items, rowKeys };
    setItems(otherRows.current[next]?.items ?? []);
    setRowKeys(otherRows.current[next]?.rowKeys ?? []);
    setKind(next);
  };

  const addColumn = () => {
    setColumns((prev) => [...prev, { id: freshKey(), key: '', label: '', type: 'number' }]);
  };

  const setColumn = (id: string, patch: Partial<EditorColumn>) => {
    setColumns((prev) => prev.map((column) => (column.id === id ? { ...column, ...patch } : column)));
  };

  const cellText = (idx: number, column: EditorColumn) => cells[rowKeys[idx]]?.[column.id] ?? '';

  const setCell = (idx: number, column: EditorColumn, value: string) => {
    const rowKey = rowKeys[idx];
    setCells((prev) => ({ ...prev, [rowKey]: { ...prev[rowKey], [column.id]: value } }));
  };

  const removeColumn = (column: EditorColumn) => {
    const used = rowKeys.some((_, idx) => cellText(idx, column).trim());
    if (used && !window.confirm(`Remove the column "${column.label}" and its values?`)) return;
    setColumns((prev) => prev.filter((other) => other.id !== column.id));
  };

  const removeAt = (idx: number) => {
    setItems((prev) => prev.filter((_, i) => i !== idx));
    setRowKeys((prev) => prev.filter((_, i) => i !== idx));
  };

  const startDrag = (index: number, event: DragEvent) => {
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', keysRef.current[index] ?? '');
    draggingKey.current = keysRef.current[index] ?? null;
    setDragIndex(index);
  };

  const placeDragged = (index: number, event: DragEvent) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    const key = draggingKey.current;
    if (!key) return;
    const keys = keysRef.current;
    const from = keys.indexOf(key);
    if (from < 0 || from === index) return;
    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
    const before = event.clientY < rect.top + rect.height / 2;
    const dest = from < index ? (before ? index - 1 : index) : before ? index : index + 1;
    if (dest === from || dest < 0 || dest >= keys.length) return;
    const nextKeys = [...keys];
    const [movedKey] = nextKeys.splice(from, 1);
    nextKeys.splice(dest, 0, movedKey);
    const nextItems = [...itemsRef.current];
    const [movedItem] = nextItems.splice(from, 1);
    nextItems.splice(dest, 0, movedItem);
    keysRef.current = nextKeys;
    itemsRef.current = nextItems;
    setRowKeys(nextKeys);
    setItems(nextItems);
    setDragIndex(dest);
  };

  const endDrag = () => {
    draggingKey.current = null;
    setDragIndex(null);
  };

  const setChecklistItem = (idx: number, patch: Partial<ChecklistItem>) => {
    setItems((prev) => prev.map((it, i) => {
      if (i !== idx || typeof it === 'string') return it;
      return { ...it, ...patch };
    }));
  };

  const addChecklistItem = () => {
    setItems((prev) => [...prev, { label: '', required: false, assigned_role: null }]);
    setRowKeys((prev) => [...prev, freshKey()]);
  };

  /** Problems the server cannot see, because values are sent by option name. */
  const rowProblem = (): string | null => {
    if (kind !== 'options' || columns.length === 0) return null;
    const names = optionItems.map((name) => name.trim());
    const repeated = names.find((name, idx) => name && names.indexOf(name) !== idx);
    if (repeated) return `Two options are named "${repeated}". Give each one its own name.`;
    const unnamed = names.some((name, idx) => !name && columns.some((column) => cellText(idx, column).trim()));
    return unnamed ? 'A row has values but no option name.' : null;
  };

  const detailsToSave = (keyed: EditorColumn[]): ListDetails => {
    const rows: ListDetails['rows'] = {};
    optionItems.forEach((name, idx) => {
      const row = keyed
        .map((column) => [column.key, cellText(idx, column).trim()])
        .filter(([, value]) => value);
      if (name.trim() && row.length > 0) rows[name.trim()] = Object.fromEntries(row);
    });
    return { columns: keyed.map(({ key: id, label, type }) => ({ key: id, label, type })), rows };
  };

  const listExists = (listName: string) =>
    api.getList(listName).then(
      () => true,
      (e) => {
        if (e.status === 404) return false;
        throw e;
      },
    );

  /** Saves what is on screen as the draft. Returns the list key, or null when something must be fixed first. */
  const saveList = async (): Promise<string | null> => {
    const finalKey = key.trim().toLowerCase();
    const problem = finalKey ? rowProblem() : 'list_key is required.';
    if (problem) {
      setErr(problem);
      return null;
    }
    if (isNew && finalKey !== savedKey.current && (await listExists(finalKey))) {
      setErr(`The list "${finalKey}" already exists. Open it from Lists to change it.`);
      return null;
    }
    const submitted = items
      .map((it) => (typeof it === 'string' ? it.trim() : { ...it, label: it.label.trim() }))
      .filter((it) => (typeof it === 'string' ? it : it.label));
    const taken = new Set(columns.map((column) => column.key));
    const keyed = columns.map((column) => {
      if (column.key) return column;
      const fresh = { ...column, key: columnKey(column.label, taken) };
      taken.add(fresh.key);
      return fresh;
    });
    await api.saveListDraft({
      list_key: finalKey,
      kind,
      description,
      items: submitted,
      details: kind === 'options' ? detailsToSave(keyed) : undefined,
    });
    savedKey.current = finalKey;
    const keyById = new Map(keyed.map((column) => [column.id, column.key]));
    setColumns((prev) => prev.map((column) => ({ ...column, key: keyById.get(column.id) ?? column.key })));
    return finalKey;
  };

  const saveDraft = async () => {
    setSaving(true);
    setErr(null);
    setNotice(null);
    try {
      const finalKey = await saveList();
      if (!finalKey) return;
      if (isNew) {
        onBack();
        return;
      }
      onChanged();
      flash('ok', `Draft for "${finalKey}" saved.`);
      setKey(finalKey);
      void api.listListVersions(finalKey).then(setVersions).catch(() => {});
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setSaving(false);
    }
  };

  const doPublish = async () => {
    setPublishing(true);
    setErr(null);
    setNotice(null);
    try {
      const finalKey = await saveList();
      if (!finalKey) return;
      const res = await api.publishList(finalKey).catch((e: Error) => {
        throw new Error(`The draft is saved, but it was not published. ${e.message}`);
      });
      onChanged();
      if (isNew) {
        onBack();
        return;
      }
      const before = versions.find((v) => v.status === 'published')?.version_label;
      const now = res.list.version_label;
      setNotice({
        kind: 'ok',
        text: now === before ? `Nothing changed, so "${finalKey}" stays at ${now}.` : `Published "${finalKey}" as ${now}.`,
      });
      void api.listListVersions(finalKey).then(setVersions).catch(() => {});
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setPublishing(false);
    }
  };

  const doDelete = async () => {
    if (!window.confirm(`Permanently delete list "${key}"?`)) return;
    setDeleting(true);
    setErr(null);
    try {
      await api.deleteList(key);
      onBack();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setDeleting(false);
    }
  };

  // The names of the columns and the rows share one grid, so they line up. Many columns scroll sideways.
  const rowWidth = columns.length > 0 ? { minWidth: `${14 + columns.length * 8}rem` } : undefined;
  const rowGrid = { gridTemplateColumns: `minmax(0, 2fr) ${'minmax(0, 1fr) '.repeat(columns.length)}` };

  const itemValid =
    kind === 'options'
      ? optionItems.length > 0
      : checklistItems.length > 0 && checklistItems.every((c) => c.label.trim() !== '');

  return (
    <div className="h-full min-h-0 overflow-y-auto">
    <div className="mx-auto w-full max-w-4xl px-6 py-8">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <button
            onClick={onBack}
            className="flex items-center gap-1.5 rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-sm text-gray-600 hover:bg-gray-50"
          >
            <ArrowLeft className="h-4 w-4" /> Lists
          </button>
          <div>
            <h1 className="text-2xl font-bold text-gray-900">{isNew ? 'New list' : `Edit ${key}`}</h1>
            <p className="mt-1 text-sm text-gray-500">
              Edit the draft freely; publishing creates an immutable snapshot that runtime forms resolve.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {!isNew && (
            <span
              title="Auto-assigned list version"
              className="rounded-md bg-gray-100 px-2 py-1 font-mono text-xs font-semibold text-gray-700 border border-gray-200"
            >
              {latestVersion}
            </span>
          )}
          <span className="flex items-center gap-1.5 rounded-md bg-blue-50 px-2 py-1 font-mono text-xs font-semibold text-blue-700">
            <ListChecks className="h-3.5 w-3.5" /> list · {kind}
          </span>
          {!isNew && (
            <button
              type="button"
              onClick={() => setHistoryOpen(true)}
              className="flex items-center gap-1.5 rounded-md border border-gray-200 bg-white px-2.5 py-1 text-xs font-medium text-gray-700 hover:border-gray-300 hover:bg-gray-50 transition-colors"
            >
              <History className="h-3.5 w-3.5 text-gray-500" />
              <span>History</span>
              {versions.length > 0 && (
                <span className="rounded bg-gray-100 px-1 font-mono text-[10px] text-gray-600">
                  {versions.length}
                </span>
              )}
            </button>
          )}
        </div>
      </div>

      {!loaded && (
        <div className="flex items-center justify-center rounded-lg border border-gray-200 bg-white py-20 text-gray-400">
          <Loader2 className="h-5 w-5 animate-spin" /> Loading list…
        </div>
      )}

      {loaded && (
        <div className="rounded-lg border border-gray-200 bg-white shadow-sm">
          <div className="flex flex-col gap-4 p-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div className="flex flex-col gap-1">
                <label className="text-[10px] font-bold uppercase tracking-wider text-gray-400">List key</label>
                <input
                  value={key}
                  disabled={!isNew}
                  onChange={(e) => setKey(e.target.value)}
                  placeholder="e.g. wo_priority"
                  className={`${INPUT} font-mono disabled:bg-gray-50 disabled:text-gray-500`}
                />
              </div>
              <div className="flex flex-col gap-1">
                <label className="text-[10px] font-bold uppercase tracking-wider text-gray-400">Kind</label>
                <select value={kind} onChange={(e) => changeKind(e.target.value as ListKind)} className={INPUT}>
                  <option value="options">Options (select / dropdown)</option>
                  <option value="checklist">Checklist (pre-work tasks)</option>
                </select>
              </div>
              <div className="flex flex-col gap-1">
                <label className="text-[10px] font-bold uppercase tracking-wider text-gray-400">Description</label>
                <input
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="What this list is for"
                  className={INPUT}
                />
              </div>
            </div>

            <div className="rounded-md border border-gray-200 bg-gray-50 p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-1.5">
                <span className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-gray-400">
                  {kind === 'options' ? <ListChecks className="h-3.5 w-3.5" /> : <CheckSquare className="h-3.5 w-3.5" />}
                  {kind === 'options' ? 'Options' : 'Checklist items'}
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {kind === 'options' && (
                    <button
                      onClick={addColumn}
                      title="Keep another value with every option. Forms show it and can copy it to other fields."
                      className={ADD_BUTTON}
                    >
                      <Plus className="h-3.5 w-3.5" /> Add column
                    </button>
                  )}
                  <button onClick={kind === 'options' ? addOption : addChecklistItem} className={ADD_BUTTON}>
                    <Plus className="h-3.5 w-3.5" /> Add
                  </button>
                </div>
              </div>

              {kind === 'options' ? (
                <div className={`flex flex-col gap-1.5 ${columns.length > 0 ? 'overflow-x-auto pb-0.5' : ''}`}>
                  {columns.length > 0 && (
                    <div className="flex items-start gap-1.5" style={rowWidth}>
                      <span className="w-4 shrink-0" />
                      <div className="grid min-w-0 flex-1 gap-1.5" style={rowGrid}>
                        <span className="border border-transparent px-2.5 text-[11px] font-semibold text-gray-700">Option</span>
                        {columns.map((column) => (
                          <div key={column.id}>
                            <input
                              value={column.label}
                              autoFocus={!column.key}
                              onChange={(e) => setColumn(column.id, { label: e.target.value })}
                              placeholder="Column name"
                              aria-label="Column name"
                              className="block w-full rounded border border-transparent bg-transparent px-2.5 text-[11px] font-semibold text-gray-700 placeholder:text-gray-400 hover:border-gray-300 focus:border-blue-500 focus:bg-white focus:outline-none"
                            />
                            <div className="flex items-center justify-between pl-1.5">
                              <select
                                value={column.type}
                                onChange={(e) => setColumn(column.id, { type: e.target.value as ListColumnType })}
                                aria-label={`Type of ${column.label || 'the column'}`}
                                className="rounded bg-transparent text-[11px] text-gray-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
                              >
                                <option value="number">Number</option>
                                <option value="text">Text</option>
                              </select>
                              <button
                                onClick={() => removeColumn(column)}
                                className="rounded p-0.5 text-gray-400 hover:bg-red-50 hover:text-red-600"
                                title="Remove column"
                              >
                                <X className="h-3 w-3" />
                              </button>
                            </div>
                          </div>
                        ))}
                      </div>
                      <span className="w-[26px] shrink-0" />
                    </div>
                  )}
                  {optionItems.length === 0 && (
                    <p className="rounded-md border border-dashed border-gray-200 px-3 py-2 text-xs text-gray-400">
                      No options yet — click <strong>Add</strong> to create the first one.
                    </p>
                  )}
                  {optionItems.map((o, idx) => (
                    <div
                      key={rowKeys[idx] ?? idx}
                      style={rowWidth}
                      className={`group flex items-center gap-1.5 rounded-md ${dragIndex === idx ? 'relative z-10 bg-white shadow-md ring-1 ring-blue-300' : ''}`}
                      onDragOver={(event) => placeDragged(idx, event)}
                      onDrop={(event) => {
                        event.preventDefault();
                        endDrag();
                      }}
                      onDragEnd={endDrag}
                    >
                      <DragHandle
                        index={idx}
                        dragging={dragIndex === idx}
                        steady={columns.length > 0}
                        onDragStart={startDrag}
                      />
                      <div className="grid min-w-0 flex-1 gap-1.5" style={rowGrid}>
                        <input
                          value={o}
                          onChange={(e) => setOption(idx, e.target.value)}
                          aria-label="Option name"
                          className={INPUT}
                        />
                        {columns.map((column) => {
                          const value = cellText(idx, column);
                          const wrong = column.type === 'number' && value.trim() !== '' && !PLAIN_NUMBER.test(value.trim());
                          return (
                            <input
                              key={column.id}
                              value={value}
                              onChange={(e) => setCell(idx, column, e.target.value)}
                              inputMode={column.type === 'number' ? 'decimal' : undefined}
                              aria-label={`${column.label || 'Value'} of ${o}`}
                              aria-invalid={wrong}
                              title={wrong ? 'Use a plain number, such as 12 or 7.5' : undefined}
                              className={`${INPUT} ${wrong ? 'border-red-400!' : ''}`}
                            />
                          );
                        })}
                      </div>
                      <button
                        onClick={() => removeAt(idx)}
                        className="shrink-0 rounded-md p-1.5 text-gray-400 hover:bg-red-50 hover:text-red-600"
                        title="Remove option"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="flex flex-col gap-1.5">
                  {checklistItems.length === 0 && (
                    <p className="rounded-md border border-dashed border-gray-200 px-3 py-2 text-xs text-gray-400">
                      No checklist items yet — click <strong>Add</strong> to create the first task.
                    </p>
                  )}
                  {checklistItems.map((c, idx) => (
                    <div
                      key={rowKeys[idx] ?? idx}
                      className={`group flex items-center gap-1.5 rounded-md border p-1.5 ${dragIndex === idx ? 'relative z-10 border-blue-300 bg-white shadow-md ring-1 ring-blue-300' : 'border-gray-200 bg-white'}`}
                      onDragOver={(event) => placeDragged(idx, event)}
                      onDrop={(event) => {
                        event.preventDefault();
                        endDrag();
                      }}
                      onDragEnd={endDrag}
                    >
                      <DragHandle index={idx} dragging={dragIndex === idx} onDragStart={startDrag} />
                      <input
                        value={c.label}
                        onChange={(e) => setChecklistItem(idx, { label: e.target.value })}
                        placeholder="Task description"
                        className={`${INPUT_BASE} min-w-0 flex-1 border-0 focus:ring-0`}
                      />
                      <label className="flex shrink-0 cursor-pointer items-center gap-1 text-[11px] text-gray-500">
                        <input
                          type="checkbox"
                          checked={Boolean(c.required)}
                          onChange={(e) => setChecklistItem(idx, { required: e.target.checked })}
                          className="h-3.5 w-3.5 accent-blue-600"
                        />
                        required
                      </label>
                      <input
                        value={c.assigned_role ?? ''}
                        onChange={(e) => setChecklistItem(idx, { assigned_role: e.target.value || null })}
                        placeholder="role (optional)"
                        className={`${INPUT_BASE} w-32 shrink-0 border-0 focus:ring-0`}
                      />
                      <button
                        onClick={() => removeAt(idx)}
                        className="shrink-0 rounded-md p-1.5 text-gray-400 hover:bg-red-50 hover:text-red-600"
                        title="Remove item"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {err && (
              <p className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{err}</p>
            )}
            {notice && (
              <p
                className={`flex items-center gap-1.5 rounded-md border px-3 py-2 text-xs ${
                  notice.kind === 'ok'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                    : 'border-red-200 bg-red-50 text-red-700'
                }`}
              >
                {notice.kind === 'ok' && <CheckCircle2 className="h-3.5 w-3.5" />}
                {notice.text}
              </p>
            )}

            <div className="flex flex-wrap items-center gap-2 border-t border-gray-100 pt-3">
              <button
                onClick={saveDraft}
                disabled={saving || publishing || !itemValid}
                title={itemValid ? 'Save the editable draft' : 'Add at least one valid item first'}
                className="flex items-center gap-1.5 rounded-md bg-blue-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-50"
              >
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                {isNew ? 'Create draft' : 'Save draft'}
              </button>
              <button
                onClick={doPublish}
                disabled={publishing || saving || !itemValid}
                title="Save and publish what is on screen as a new immutable version"
                className="flex items-center gap-1.5 rounded-md border border-emerald-300 px-3 py-1.5 text-sm font-medium text-emerald-700 hover:bg-emerald-50 disabled:opacity-50"
              >
                {publishing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Rocket className="h-4 w-4" />}
                Publish
              </button>
              {!isNew && (
                <button
                  onClick={doDelete}
                  disabled={deleting || saving}
                  className="ml-auto flex items-center gap-1.5 rounded-md border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-600 hover:border-red-200 hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
                >
                  {deleting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />} Delete
                </button>
              )}
            </div>
          </div>

          {usage && (usage.field_count > 0 || usage.form_item_count > 0) && (
            <div className="border-t border-gray-100 bg-amber-50/50 px-4 py-2.5 text-xs text-amber-800">
              <span className="flex items-center gap-1.5 font-semibold">
                <Link2 className="h-3.5 w-3.5" /> Referenced by {usage.field_count} field(s) and {usage.form_item_count}{' '}
                form item(s) — deleting is blocked until these are detached.
              </span>
            </div>
          )}

          {versions.length > 0 && (
            <div className="border-t border-gray-100">
              <div className="flex items-center gap-1.5 px-4 py-2.5 text-[10px] font-bold uppercase tracking-wider text-gray-400">
                <GitCommitHorizontal className="h-3.5 w-3.5" /> Published versions
              </div>
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-gray-200 text-xs uppercase tracking-wider text-gray-500">
                    <th className="px-4 py-2 font-semibold">Version</th>
                    <th className="px-4 py-2 font-semibold">Status</th>
                    <th className="px-4 py-2 font-semibold">Items</th>
                    <th className="px-4 py-2 font-semibold">Published</th>
                  </tr>
                </thead>
                <tbody>
                  {versions.map((v) => (
                    <tr key={v.id} className="border-b border-gray-100 last:border-0">
                      <td className="px-4 py-2 font-mono text-xs text-gray-700">{v.version_label}</td>
                      <td className="px-4 py-2">
                        <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${v.status === 'published' ? 'bg-emerald-100 text-emerald-700 border-emerald-200' : 'bg-gray-100 text-gray-500 border-gray-200'}`}>
                          {v.status}
                        </span>
                      </td>
                      <td className="px-4 py-2 text-xs text-gray-600">{v.items.length}</td>
                      <td className="px-4 py-2 text-xs text-gray-500">
                        {v.published_at ? new Date(v.published_at).toLocaleString() : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* List Version History Modal */}
      {historyOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
          onMouseDown={() => setHistoryOpen(false)}
        >
          <div
            className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-2xl animate-in fade-in zoom-in-95 duration-150"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-gray-200 px-5 py-3.5">
              <div className="flex items-center gap-2">
                <History className="h-4 w-4 text-gray-500" />
                <h3 className="text-sm font-bold text-gray-900">
                  List History · <span className="font-mono text-gray-600">{key}</span>
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setHistoryOpen(false)}
                className="rounded-md p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-600 transition-colors"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto p-4">
              {versions.length === 0 ? (
                <p className="py-8 text-center text-xs text-gray-400">No published version snapshots found.</p>
              ) : (
                <div className="divide-y divide-gray-100 rounded-lg border border-gray-200 bg-white">
                  {versions.map((snap) => {
                    return (
                      <div
                        key={snap.id}
                        className="flex items-center justify-between p-3.5 hover:bg-gray-50 transition-colors"
                      >
                        <div className="flex flex-col gap-1">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-bold text-gray-900">{snap.version_label}</span>
                            <span
                              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                                snap.status === 'published'
                                  ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                                  : 'border-gray-200 bg-gray-50 text-gray-600'
                              }`}
                            >
                              {snap.status}
                            </span>
                          </div>
                          <div className="flex items-center gap-3 text-[11px] text-gray-500">
                            <span>{snap.items.length} item{snap.items.length === 1 ? '' : 's'}</span>
                            <span>·</span>
                            <span>{snap.kind}</span>
                            {snap.published_at && (
                              <>
                                <span>·</span>
                                <span className="flex items-center gap-1">
                                  <Calendar className="h-3 w-3 text-gray-400" />
                                  Published {new Date(snap.published_at).toLocaleDateString()}
                                </span>
                              </>
                            )}
                          </div>
                        </div>

                        <button
                          type="button"
                          onClick={() => handleRestoreVersionItems(snap)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 py-1 text-xs font-semibold text-gray-700 shadow-2xs hover:border-gray-300 hover:bg-gray-50 hover:text-gray-900 transition-colors"
                        >
                          <span>Restore items</span>
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="flex items-center justify-end border-t border-gray-200 px-4 py-3">
              <button
                type="button"
                onClick={() => setHistoryOpen(false)}
                className="rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-xs font-semibold text-gray-700 hover:bg-gray-50 transition-colors"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
    </div>
  );
}