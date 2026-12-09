import { useEffect, useState, useRef, useCallback, useMemo } from 'react';
import {
  GridLayout,
  verticalCompactor,
  type Layout,
  type LayoutItem,
} from 'react-grid-layout';
import 'react-grid-layout/css/styles.css';
import 'react-resizable/css/styles.css';
import { Loader2, History, Calendar, X, Plus, Settings2, ShieldCheck, Lock, Eye, EyeOff, Pencil, ChevronLeft, ChevronRight, GripVertical } from 'lucide-react';
import { api } from '../../api/client';
import type {
  EntityField,
  EntityFormItem,
  GenericFieldType,
  EntityFieldType,
  FormVersion,
  FormTab,
  OptionListSummary,
  ResolvedList,
  ConditionDefinition,
} from '../../types';
import {
  applyRegistryLabels,
  bindFieldChoices,
  FORM_GRID_MARGIN,
  FORM_ROW_HEIGHT,
  minRowsForItem,
  nextItemId,
  nextY,
  normalizeFormLayout,
  registryFieldLabel,
  resolveFormGrid,
} from './formUtils';
import { FormToolbar } from './FormToolbar';
import { FormPalette } from './FormPalette';
import { FormCanvasItem } from './FormCanvasItem';
import { FormInspector } from './FormInspector';
import { FormPreviewModal } from './FormPreviewModal';
import { FormJsonModal } from './FormJsonModal';
import { TabSettingsModal } from './TabSettingsModal';
import { ConditionModal } from '../workflow-ui/ConditionModal';
import { ConditionList } from '../conditions/ConditionList';

interface FormBuilderProps {
  entityType: string;
  onBack: () => void;
  onChanged: () => void;
}

const GRID_MARGIN: [number, number] = FORM_GRID_MARGIN;

function FormGridLines({
  width,
  cols,
  rowHeight,
  rows,
}: {
  width: number;
  cols: number;
  rowHeight: number;
  rows: number;
}) {
  if (width <= 0 || cols <= 0 || rows <= 0) return null;
  const [marginX, marginY] = GRID_MARGIN;
  const colWidth = (width - marginX * (cols - 1)) / cols;
  const cells = [];
  for (let row = 0; row < rows; row += 1) {
    for (let col = 0; col < cols; col += 1) {
      cells.push(
        <div
          key={`${col}-${row}`}
          className="absolute rounded-sm border border-dashed border-blue-300/80"
          style={{
            left: col * (colWidth + marginX),
            top: row * (rowHeight + marginY),
            width: colWidth,
            height: rowHeight,
          }}
        />
      );
    }
  }
  return <div className="pointer-events-none absolute inset-0 z-0">{cells}</div>;
}

/** Maps a registry field type to its default form widget + grid size. */
function widgetForField(fieldType: EntityFieldType): { fieldType: GenericFieldType; w: number; h: number } {
  switch (fieldType) {
    case 'select':
      return { fieldType: 'dropdown', w: 6, h: 1 };
    case 'selection':
      return { fieldType: 'selection', w: 6, h: 2 };
    case 'checkbox_group':
      return { fieldType: 'checkbox_group', w: 6, h: 2 };
    case 'boolean':
      return { fieldType: 'boolean', w: 6, h: 1 };
    case 'long_text':
      return { fieldType: 'long_text', w: 12, h: 2 };
    case 'date':
    case 'datetime':
    case 'time':
    case 'number':
    case 'email':
    case 'phone':
    case 'url':
      return { fieldType, w: 6, h: 1 };
    case 'table':
      return { fieldType: 'table', w: 12, h: 3 };
    case 'checklist':
      return { fieldType: 'checklist', w: 12, h: 3 };
    case 'file':
      return { fieldType: 'file', w: 12, h: 2 };
    case 'asset':
      return { fieldType: 'asset', w: 12, h: 2 };
    case 'asset_table':
      return { fieldType: 'asset_table', w: 12, h: 3 };
    case 'safety_plan':
      return { fieldType: 'safety_plan', w: 12, h: 3 };
    case 'entity_reference':
      return { fieldType: 'entity_reference', w: 6, h: 1 };
    default:
      return { fieldType: 'text', w: 6, h: 1 };
  }
}

export function FormBuilder({ entityType, onBack, onChanged }: FormBuilderProps) {
  const [items, setItems] = useState<EntityFormItem[]>([]);
  const [tabs, setTabs] = useState<FormTab[]>([
    { id: 'general', label: 'General Details', is_default: true },
  ]);
  const [activeTabId, setActiveTabId] = useState<string>('general');
  const [fields, setFields] = useState<EntityField[]>([]);
  const [workflowStates, setWorkflowStates] = useState<string[]>([]);
  const [cols, setCols] = useState(12);
  const [rowHeight, setRowHeight] = useState(FORM_ROW_HEIGHT);
  const [showGrid, setShowGrid] = useState(() => {
    try {
      return localStorage.getItem('eam-form-builder-grid') !== 'off';
    } catch {
      return true;
    }
  });
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [versionLabel, setVersionLabel] = useState('v1');
  const [selected, setSelected] = useState<string | null>(null);
  const [formValues, setFormValues] = useState<Record<string, any>>({});

  // Central conditions & shared lists
  const [conditions, setConditions] = useState<ConditionDefinition[]>([]);
  const [conditionTypes, setConditionTypes] = useState<any>(null);
  const [publishedLists, setPublishedLists] = useState<OptionListSummary[]>([]);
  const [resolvedLists, setResolvedLists] = useState<Record<string, ResolvedList>>({});

  // Status flags
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [notice, setNotice] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  // Modal states
  const [jsonOpen, setJsonOpen] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [tabModalOpen, setTabModalOpen] = useState(false);
  const [editingTab, setEditingTab] = useState<FormTab | null>(null);
  const [conditionModalOpen, setConditionModalOpen] = useState(false);
  const [conditionToEdit, setConditionToEdit] = useState<ConditionDefinition | null>(null);
  const [conditionAnchorY, setConditionAnchorY] = useState<number | null>(null);
  const [centralConditionsListOpen, setCentralConditionsListOpen] = useState(false);
  const [formHistoryOpen, setFormHistoryOpen] = useState(false);
  const [formHistory, setFormHistory] = useState<FormVersion[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [draggedTabIndex, setDraggedTabIndex] = useState<number | null>(null);
  const [dragOverTabIndex, setDragOverTabIndex] = useState<number | null>(null);

  // Canvas container measurement
  const canvasRef = useRef<HTMLDivElement>(null);
  const [canvasWidth, setCanvasWidth] = useState(900);
  const [mounted, setMounted] = useState(false);

  const flash = useCallback((kind: 'ok' | 'err', text: string) => {
    setNotice({ kind, text });
    setTimeout(() => setNotice(null), 3500);
  }, []);

  const handleOpenHistory = async () => {
    setFormHistoryOpen(true);
    setLoadingHistory(true);
    try {
      const history = await api.getFormHistory(entityType);
      setFormHistory(history);
    } catch {
      setFormHistory([]);
    } finally {
      setLoadingHistory(false);
    }
  };

  const handleLoadFormSnapshot = (snap: FormVersion) => {
    const normalized = normalizeFormLayout(snap.layout || [], snap.cols || cols);
    const tuned = resolveFormGrid(snap.row_height, normalized);
    setItems(tuned.items);
    if (snap.tabs && snap.tabs.length > 0) {
      setTabs(snap.tabs);
      setActiveTabId(snap.tabs[0].id);
    }
    setCols(snap.cols || cols);
    setRowHeight(tuned.rowHeight);
    setVersionLabel(snap.version_label);
    setDirty(false);
    setFormHistoryOpen(false);
    flash('ok', `Loaded layout snapshot ${snap.version_label}`);
  };

  const refreshConditions = useCallback(async () => {
    try {
      const list = await api.listConditions(entityType);
      setConditions(list);
    } catch {
      /* ignore */
    }
  }, [entityType]);

  const ensureResolved = useCallback(
    async (keys: (string | null | undefined)[]) => {
      const needed = keys.filter(
        (k): k is string => Boolean(k) && !resolvedLists[k]
      );
      if (needed.length === 0) return;
      try {
        const res = await api.resolveLists(needed);
        setResolvedLists((prev) => ({ ...prev, ...res.resolved }));
      } catch {
        /* ignore */
      }
    },
    [resolvedLists]
  );

  // Initial data loading
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [formData, allFields, condList, condTypes, lists] = await Promise.all([
          api.getForm(entityType),
          api.listFields(entityType),
          api.listConditions(entityType).catch(() => []),
          api.listConditionTypes().catch(() => null),
          api.listLists().catch(() => []),
        ]);

        if (cancelled) return;

        const normalized = normalizeFormLayout(formData.layout || [], formData.cols || 12);
        const tuned = resolveFormGrid(formData.row_height, normalized);
        const fieldList = formData.fields || allFields || [];
        const withChoices = tuned.items.map((it) =>
          bindFieldChoices(it, fieldList.find((field) => field.field_name === it.fieldName)),
        );
        setItems(applyRegistryLabels(withChoices, fieldList));
        const loadedTabs: FormTab[] =
          formData.tabs && formData.tabs.length > 0
            ? formData.tabs
            : [{ id: 'general', label: 'General Details', is_default: true }];
        setTabs(loadedTabs);
        const defaultTab = loadedTabs.find((t) => t.is_default) || loadedTabs[0];
        setActiveTabId(defaultTab ? defaultTab.id : 'general');

        setFields(fieldList);
        setWorkflowStates(formData.workflow_states || []);
        setCols(formData.cols || 12);
        setRowHeight(tuned.rowHeight);
        setVersionLabel(formData.version_label || (formData.version_number ? `v${formData.version_number}` : 'v1'));
        setConditions(condList);
        setConditionTypes(condTypes);
        setPublishedLists(lists.filter((l) => l.status === 'published'));

        // Resolve any lists referenced in layout
        const listKeys = [...new Set([
          ...withChoices.map((it) => it.optionsList).filter((k): k is string => Boolean(k)),
          ...fieldList.map((field) => field.option_list_key).filter((k): k is string => Boolean(k)),
        ])];
        if (listKeys.length > 0) {
          api
            .resolveLists(listKeys)
            .then((r) => {
              if (!cancelled) setResolvedLists(r.resolved);
            })
            .catch(() => {});
        }
      } catch (e: any) {
        if (!cancelled) flash('err', `Failed loading form: ${e.message}`);
      } finally {
        if (!cancelled) {
          setLoaded(true);
          setMounted(true);
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [entityType, flash]);

  // Resize measurement for react-grid-layout
  useEffect(() => {
    const updateSize = () => {
      if (canvasRef.current) {
        const w = Math.round(canvasRef.current.clientWidth);
        if (w > 0) setCanvasWidth(w);
      }
    };
    updateSize();

    if (typeof ResizeObserver !== 'undefined' && canvasRef.current) {
      const ro = new ResizeObserver(updateSize);
      ro.observe(canvasRef.current);
      return () => ro.disconnect();
    }
    window.addEventListener('resize', updateSize);
    return () => window.removeEventListener('resize', updateSize);
  }, [loaded]);

  // Layout mutation handlers
  useEffect(() => {
    if (!loaded) return;
    setItems((prev) => {
      const groups = new Map<string, EntityFormItem[]>();
      prev.forEach((it) => {
        const tab = it.tabId || (it as { tab_id?: string }).tab_id || 'general';
        const list = groups.get(tab) || [];
        list.push(it);
        groups.set(tab, list);
      });
      const fitted = new Map<string, EntityFormItem>();
      let changed = false;
      groups.forEach((group) => {
        const raised = group.map((it) => {
          const minH = minRowsForItem(it);
          if ((it.h || 1) < minH) {
            changed = true;
            return { ...it, h: minH };
          }
          return it;
        });
        const compacted = verticalCompactor.compact(
          raised.map((it) => ({ i: it.i, x: it.x, y: it.y, w: it.w, h: it.h })),
          cols
        );
        raised.forEach((it) => {
          const place = compacted.find((entry) => entry.i === it.i);
          const original = group.find((entry) => entry.i === it.i);
          if (place && original && (place.y !== original.y || place.h !== original.h)) {
            changed = true;
            fitted.set(it.i, { ...it, y: place.y, h: place.h });
          } else {
            fitted.set(it.i, it);
          }
        });
      });
      if (!changed) return prev;
      return prev.map((it) => fitted.get(it.i) || it);
    });
  }, [loaded, cols]);

  const handleLayoutChange = (newLayout: Layout) => {
    const layoutMap = new Map<string, LayoutItem>();
    newLayout.forEach((li) => layoutMap.set(li.i, li));

    setItems((prev) => {
      let anyGrew = false;
      let anyUser = false;
      let mutated = false;
      const next = prev.map((it) => {
        const updated = layoutMap.get(it.i);
        if (!updated) return it;
        const minH = minRowsForItem(it);
        const grewToMin = it.h < minH && updated.h === minH;
        if (grewToMin) anyGrew = true;
        const userSized =
          updated.x !== it.x ||
          updated.w !== it.w ||
          (updated.h !== it.h && !grewToMin);
        if (userSized) anyUser = true;
        if (
          updated.x === it.x &&
          updated.y === it.y &&
          updated.w === it.w &&
          updated.h === it.h
        ) {
          return it;
        }
        mutated = true;
        return { ...it, x: updated.x, y: updated.y, w: updated.w, h: updated.h };
      });
      if (mutated && (anyUser || !anyGrew)) {
        queueMicrotask(() => setDirty(true));
      }
      return mutated ? next : prev;
    });
  };

  const setGridVisible = (show: boolean) => {
    setShowGrid(show);
    try {
      localStorage.setItem('eam-form-builder-grid', show ? 'on' : 'off');
    } catch {
      /* the canvas still toggles for this visit */
    }
  };

  const openBuilderSettings = () => {
    if (settingsOpen && !selected) {
      setSettingsOpen(false);
      return;
    }
    setSelected(null);
    setSettingsOpen(true);
  };

  const selectItem = (id: string | null) => {
    setSelected(id);
    if (id) setSettingsOpen(false);
  };

  const patchItem = (id: string, patch: Partial<EntityFormItem>) => {
    setItems((prev) => prev.map((it) => (it.i === id ? { ...it, ...patch } : it)));
    setDirty(true);
  };

  const removeItem = (id: string) => {
    setItems((prev) => prev.filter((it) => it.i !== id));
    setSelected((s) => (s === id ? null : s));
    setDirty(true);
  };

  // Tab management handlers
  const handleAddTab = () => {
    const count = tabs.length + 1;
    const newId = `tab_${count}`;
    const newLabel = `Tab ${count}`;
    const newTab: FormTab = {
      id: newId,
      label: newLabel,
    };
    setTabs((prev) => [...prev, newTab]);
    setActiveTabId(newId);
    setDirty(true);
    setEditingTab(newTab);
    setTabModalOpen(true);
  };

  const handleSaveTab = (updatedTab: FormTab, oldId: string) => {
    setTabs((prev) => {
      let updated = prev.map((t) => (t.id === oldId ? updatedTab : t));
      if (updatedTab.is_default) {
        updated = updated.map((t) => (t.id === updatedTab.id ? t : { ...t, is_default: false }));
      }
      return updated;
    });

    if (oldId !== updatedTab.id) {
      setItems((prev) =>
        prev.map((it) => {
          const itTab = it.tabId ?? (it as any).tab_id ?? (tabs[0]?.id || 'general');
          if (itTab === oldId) {
            return { ...it, tabId: updatedTab.id, tab_id: updatedTab.id };
          }
          return it;
        })
      );
      if (activeTabId === oldId) {
        setActiveTabId(updatedTab.id);
      }
    }
    setTabModalOpen(false);
    setEditingTab(null);
    setDirty(true);
    flash('ok', `Tab "${updatedTab.label}" updated.`);
  };

  const handleDeleteTab = (tabId: string) => {
    if (tabs.length <= 1) return;
    const remaining = tabs.filter((t) => t.id !== tabId);
    const targetFallbackId = remaining.find((t) => t.is_default)?.id || remaining[0].id;
    setItems((prev) =>
      prev.map((it) => {
        const itTab = it.tabId ?? (it as any).tab_id ?? (tabs[0]?.id || 'general');
        if (itTab === tabId) {
          return { ...it, tabId: targetFallbackId, tab_id: targetFallbackId };
        }
        return it;
      })
    );
    setTabs(remaining);
    if (activeTabId === tabId) {
      setActiveTabId(targetFallbackId);
    }
    setTabModalOpen(false);
    setEditingTab(null);
    setDirty(true);
    flash('ok', 'Tab deleted and fields reassigned.');
  };

  const handleMoveTab = (index: number, direction: 'left' | 'right') => {
    const targetIndex = direction === 'left' ? index - 1 : index + 1;
    if (targetIndex < 0 || targetIndex >= tabs.length) return;
    const newTabs = [...tabs];
    const [movedTab] = newTabs.splice(index, 1);
    newTabs.splice(targetIndex, 0, movedTab);
    setTabs(newTabs);
    setDirty(true);
    flash('ok', `Moved tab "${movedTab.label}" ${direction}.`);
  };

  const handleMoveTabById = (tabId: string, direction: 'left' | 'right') => {
    const index = tabs.findIndex((t) => t.id === tabId);
    if (index !== -1) {
      handleMoveTab(index, direction);
    }
  };

  const handleReorderTabs = (fromIndex: number, toIndex: number) => {
    if (
      fromIndex === toIndex ||
      fromIndex < 0 ||
      toIndex < 0 ||
      fromIndex >= tabs.length ||
      toIndex >= tabs.length
    )
      return;
    const newTabs = [...tabs];
    const [draggedTab] = newTabs.splice(fromIndex, 1);
    newTabs.splice(toIndex, 0, draggedTab);
    setTabs(newTabs);
    setDirty(true);
    flash('ok', `Reordered tabs: "${draggedTab.label}" is now #${toIndex + 1}.`);
  };

  const addHeading = () => {
    const id = nextItemId('header');
    const fallbackTab = tabs[0]?.id || 'general';
    const currentTabId = activeTabId || fallbackTab;
    const currentTabItems = items.filter(
      (it) => (it.tabId ?? (it as any).tab_id ?? fallbackTab) === currentTabId
    );
    const y = nextY(currentTabItems, cols);
    const headingCount = items.filter((it) => it.isHeader).length + 1;
    const item: EntityFormItem = {
      i: id,
      x: 0,
      y,
      w: cols,
      h: 1,
      isHeader: true,
      label: `Section ${headingCount}`,
      tabId: currentTabId,
      tab_id: currentTabId,
    };
    setItems((prev) => [...prev, item]);
    selectItem(id);
    setDirty(true);
  };

  const addGroup = (): string => {
    const id = nextItemId('group');
    const fallbackTab = tabs[0]?.id || 'general';
    const currentTabId = activeTabId || fallbackTab;
    const currentTabItems = items.filter(
      (it) => (it.tabId ?? (it as any).tab_id ?? fallbackTab) === currentTabId
    );
    const y = nextY(currentTabItems, cols);
    const groupCount = items.filter((it) => it.isGroup).length + 1;
    const title = `Group ${groupCount}`;
    const item: EntityFormItem = {
      i: id,
      x: 0,
      y,
      w: cols,
      h: 1,
      isGroup: true,
      groupId: id,
      label: title,
      groupTitle: title,
      tabId: currentTabId,
      tab_id: currentTabId,
    };
    setItems((prev) => [...prev, item]);
    selectItem(id);
    setDirty(true);
    return id;
  };

  /** Maps a registry field to its default form widget + grid size + options source. */
  const addRegisteredField = (field: EntityField) => {
    const alreadyPlaced = new Set(
      items.map((it) => it.fieldName).filter((n): n is string => Boolean(n))
    );
    if (alreadyPlaced.has(field.field_name)) return;
    const id = nextItemId('field');
    const fallbackTab = tabs[0]?.id || 'general';
    const currentTabId = activeTabId || fallbackTab;
    const currentTabItems = items.filter(
      (it) => (it.tabId ?? (it as any).tab_id ?? fallbackTab) === currentTabId
    );
    const y = nextY(currentTabItems, cols);
    const sized = widgetForField(field.field_type);
    let { fieldType, w, h } = sized;
    if (field.field_type === 'entity_reference' && (field.reference_entity_type === 'asset' || field.reference_multiple)) {
      w = 12;
      h = 2;
    }

    const item: EntityFormItem = {
      i: id,
      x: 0,
      y,
      w,
      h,
      label:
        field.label ||
        field.field_name
          .split('_')
          .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
          .join(' '),
      fieldName: field.field_name,
      fieldType,
      required: Boolean(field.required),
      tabId: currentTabId,
      tab_id: currentTabId,
      options:
        field.select_options && field.select_options.length > 0
          ? [...field.select_options]
          : fieldType === 'table'
          ? ['Column 1', 'Column 2', 'Column 3']
          : [],
      optionsList: field.option_list_key || null,
      minRows: fieldType === 'table' ? null : undefined,
      maxRows: fieldType === 'table' ? null : undefined,
      allowAddRows: fieldType === 'table' ? true : undefined,
      allowDeleteRows: fieldType === 'table' ? true : undefined,
      emptyStateText: fieldType === 'table' ? null : undefined,
      referenceEntityType: field.reference_entity_type || null,
    };
    setItems((prev) => [...prev, item]);
    selectItem(id);
    setDirty(true);
    if (field.option_list_key) {
      ensureResolved([field.option_list_key]);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const res = await api.saveForm({
        entity_type: entityType,
        layout: items,
        tabs,
        cols,
        row_height: rowHeight,
      });
      if (res && Array.isArray(res.layout)) {
        setItems(normalizeFormLayout(res.layout, cols));
      }
      if (res && res.tabs && res.tabs.length > 0) {
        setTabs(res.tabs);
      }
      if (res && res.version_label) {
        setVersionLabel(res.version_label);
      } else if (res && res.version_number) {
        setVersionLabel(`v${res.version_number}`);
      }
      setDirty(false);
      onChanged();
      flash('ok', 'Form layout saved successfully.');
    } catch (e: any) {
      flash('err', `Save failed: ${e.message}`);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm(`Delete the custom form layout for "${entityType}"?`)) return;
    setDeleting(true);
    try {
      await api.deleteForm(entityType);
      setItems([]);
      setDirty(false);
      onChanged();
      flash('ok', 'Form layout reset.');
    } catch (e: any) {
      flash('err', `Delete failed: ${e.message}`);
    } finally {
      setDeleting(false);
    }
  };

  const handleOpenConditionModal = (condition?: ConditionDefinition | null, anchorY?: number | null) => {
    setConditionToEdit(condition || null);
    setConditionAnchorY(anchorY || null);
    setConditionModalOpen(true);
  };

  const handleConditionSaved = (saved: ConditionDefinition) => {
    setConditionModalOpen(false);
    setConditionToEdit(null);
    setConditionAnchorY(null);
    refreshConditions();

    // If an item is currently selected, link this saved condition to it!
    if (selected) {
      const current = items.find((it) => it.i === selected);
      const action = current?.visibilityCondition?.action || 'show';
      patchItem(selected, {
        visibilityCondition: {
          action,
          condition_id: saved.id,
        },
        visibility_condition: {
          action,
          condition_id: saved.id,
        },
      });
    }
    flash('ok', `Condition "${saved.label}" saved and linked.`);
  };

  const placedFieldNames = useMemo(
    () => new Set(items.map((it) => it.fieldName).filter((n): n is string => Boolean(n))),
    [items]
  );

  const activeTabItems = useMemo(() => {
    const fallbackTab = tabs[0]?.id || 'general';
    return items.filter((it) => (it.tabId ?? (it as any).tab_id ?? fallbackTab) === activeTabId);
  }, [items, tabs, activeTabId]);

  const selectedItem = selected ? items.find((it) => it.i === selected) || null : null;

  const canvasLayout = useMemo(
    () =>
      activeTabItems.map((it) => {
        const minH = minRowsForItem(it);
        return { ...it, minH, h: Math.max(it.h || 1, minH) };
      }),
    [activeTabItems]
  );

  const gridRows = useMemo(() => {
    const used = canvasLayout.reduce((max, it) => Math.max(max, (it.y || 0) + it.h), 0);
    return Math.max(used + 3, 8);
  }, [canvasLayout]);

  const gridMinHeight =
    gridRows * rowHeight + Math.max(0, gridRows - 1) * GRID_MARGIN[1];

  return (
    <div className="flex h-full w-full flex-row min-h-0 overflow-hidden bg-white">
      {/* Left Field Palette taking full height */}
      <FormPalette
        registeredFields={fields}
        placedFieldNames={placedFieldNames}
        onAddHeading={addHeading}
        onAddGroup={addGroup}
        onAddRegisteredField={addRegisteredField}
      />

      {/* Main Studio Area */}
      <div className="flex h-full min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top Toolbar */}
        <FormToolbar
          entityType={entityType}
          versionLabel={versionLabel}
          itemCount={items.length}
          conditions={conditions}
          dirty={dirty}
          saving={saving}
          notice={notice}
          onBack={onBack}
          onSave={handleSave}
          onOpenPreview={() => setPreviewOpen(true)}
          onOpenConditionsList={() => setCentralConditionsListOpen(true)}
          settingsOpen={settingsOpen && !selected}
          onOpenSettings={openBuilderSettings}
        />

        <div className="flex min-h-0 flex-1 overflow-hidden relative">
          {/* Center Grid Canvas */}
          <main
            onClick={(e) => {
              if (e.target === e.currentTarget) setSelected(null);
            }}
            className="relative min-h-0 flex-1 overflow-y-auto bg-gray-50/60 p-6 sm:p-10"
          >
            <div
              className="mx-auto max-w-4xl rounded-xl border border-gray-200 bg-white p-8 sm:p-10 shadow-xs min-h-full flex flex-col"
              onClick={(e) => {
                if (e.target === e.currentTarget) setSelected(null);
              }}
            >
              {/* Form Title & Description matching reference design */}
              <div className="mb-4 shrink-0">
                <h1 className="text-base sm:text-lg font-semibold text-gray-900">
                  {entityType.charAt(0).toUpperCase() + entityType.slice(1)} setup
                </h1>
                <p className="mt-0.5 text-xs text-gray-500">
                  Configure fields, master form tabs, and conditional logic rules for {entityType}.
                </p>
              </div>

              {/* Master Form Tab Strip */}
              <div className="mb-6 flex items-center justify-between border-b border-gray-200">
                <div className="flex items-center gap-1 overflow-x-auto no-scrollbar">
                  {tabs.map((tab, idx) => {
                    const isActive = tab.id === activeTabId;
                    const tabItemCount = items.filter(
                      (it) => (it.tabId ?? (it as any).tab_id ?? (tabs[0]?.id || 'general')) === tab.id
                    ).length;
                    const condId = tab.visibility_condition?.condition_id || tab.condition_id;
                    const cond = condId
                      ? conditions.find((c) => c.id === condId)
                      : null;
                    const action = tab.visibility_condition?.action || 'show';
                    const isDragging = draggedTabIndex === idx;
                    const isOver = dragOverTabIndex === idx;

                    return (
                      <div
                        key={tab.id}
                        draggable
                        onDragStart={(e) => {
                          e.dataTransfer.setData('text/plain', String(idx));
                          e.dataTransfer.effectAllowed = 'move';
                          setDraggedTabIndex(idx);
                        }}
                        onDragOver={(e) => {
                          e.preventDefault();
                          e.dataTransfer.dropEffect = 'move';
                          if (dragOverTabIndex !== idx) {
                            setDragOverTabIndex(idx);
                          }
                        }}
                        onDragLeave={() => {
                          if (dragOverTabIndex === idx) {
                            setDragOverTabIndex(null);
                          }
                        }}
                        onDrop={(e) => {
                          e.preventDefault();
                          if (draggedTabIndex !== null && draggedTabIndex !== idx) {
                            handleReorderTabs(draggedTabIndex, idx);
                          }
                          setDraggedTabIndex(null);
                          setDragOverTabIndex(null);
                        }}
                        onDragEnd={() => {
                          setDraggedTabIndex(null);
                          setDragOverTabIndex(null);
                        }}
                        className={`group relative flex items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-semibold transition-all cursor-pointer select-none ${
                          isActive
                            ? 'border-blue-600 text-blue-700 bg-blue-50/20'
                            : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-800'
                        } ${isDragging ? 'opacity-40 bg-gray-100' : ''} ${
                          isOver ? 'ring-2 ring-blue-500 ring-inset bg-blue-50/40 rounded-t' : ''
                        }`}
                        onClick={() => {
                          setActiveTabId(tab.id);
                          setSelected(null);
                        }}
                      >
                        {/* Drag grip handle */}
                        <span
                          className="cursor-grab active:cursor-grabbing text-gray-400 hover:text-gray-600 opacity-0 group-hover:opacity-100 transition-opacity"
                          title="Drag to reorder tab"
                          onMouseDown={(e) => e.stopPropagation()}
                        >
                          <GripVertical className="h-3 w-3" />
                        </span>

                        <span>{tab.label}</span>

                        <span
                          className={`rounded-full px-1.5 py-0.2 text-[10px] font-mono ${
                            isActive ? 'bg-blue-100 text-blue-800' : 'bg-gray-100 text-gray-600'
                          }`}
                        >
                          {tabItemCount}
                        </span>

                        {condId && (
                          <span
                            title={`Tab Rule (${action}): ${cond?.label || condId}`}
                            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[9px] font-mono font-medium ${
                              action === 'readonly'
                                ? 'bg-amber-50 text-amber-800 border border-amber-200'
                                : action === 'editable'
                                ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                                : action === 'hide'
                                ? 'bg-gray-100 text-gray-700 border border-gray-200'
                                : 'bg-blue-50 text-blue-700 border border-blue-200'
                            }`}
                          >
                            {action === 'readonly' ? (
                              <Lock className="h-2.5 w-2.5" />
                            ) : action === 'editable' ? (
                              <Pencil className="h-2.5 w-2.5" />
                            ) : action === 'hide' ? (
                              <EyeOff className="h-2.5 w-2.5" />
                            ) : (
                              <Eye className="h-2.5 w-2.5" />
                            )}
                            <span className="max-w-[80px] truncate">
                              {action === 'readonly'
                                ? 'Disable'
                                : action === 'editable'
                                ? 'Enable'
                                : action === 'hide'
                                ? 'Hide'
                                : 'Show'}
                            </span>
                          </span>
                        )}

                        {/* Quick reorder buttons (Move Left / Move Right) on hover */}
                        {tabs.length > 1 && (
                          <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity ml-0.5">
                            <button
                              type="button"
                              disabled={idx === 0}
                              onClick={(e) => {
                                e.stopPropagation();
                                handleMoveTab(idx, 'left');
                              }}
                              title="Move tab left"
                              className="rounded p-0.5 text-gray-400 hover:bg-gray-200 hover:text-gray-700 disabled:opacity-20 disabled:hover:bg-transparent transition-colors"
                            >
                              <ChevronLeft className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              disabled={idx === tabs.length - 1}
                              onClick={(e) => {
                                e.stopPropagation();
                                handleMoveTab(idx, 'right');
                              }}
                              title="Move tab right"
                              className="rounded p-0.5 text-gray-400 hover:bg-gray-200 hover:text-gray-700 disabled:opacity-20 disabled:hover:bg-transparent transition-colors"
                            >
                              <ChevronRight className="h-3 w-3" />
                            </button>
                          </div>
                        )}

                        <button
                          type="button"
                          title="Configure tab settings"
                          onClick={(e) => {
                            e.stopPropagation();
                            setEditingTab(tab);
                            setTabModalOpen(true);
                          }}
                          className={`rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors ${
                            isActive ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'
                          }`}
                        >
                          <Settings2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    );
                  })}

                  <button
                    type="button"
                    onClick={handleAddTab}
                    className="flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium text-gray-500 hover:bg-gray-100 hover:text-gray-900 transition-colors ml-1"
                    title="Add new tab to master form"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Add Tab</span>
                  </button>
                </div>
              </div>

              {!loaded ? (
                <div className="flex flex-1 items-center justify-center gap-2 text-gray-400 py-20">
                  <Loader2 className="h-5 w-5 animate-spin" />
                  <span>Loading form layout…</span>
                </div>
              ) : activeTabItems.length === 0 ? (
                <div className="flex flex-1 flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-gray-300 bg-gray-50/50 p-12 text-center my-4">
                  <span className="text-sm font-semibold text-gray-800">
                    No Fields in "{tabs.find((t) => t.id === activeTabId)?.label || 'this tab'}"
                  </span>
                  <p className="max-w-sm text-xs text-gray-500">
                    Click any widget or registered entity field on the left palette to add it to this tab.
                  </p>
                  <div className="flex items-center gap-2 mt-2">
                    <button
                      type="button"
                      onClick={addHeading}
                      className="rounded-md border border-gray-300 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-50 shadow-2xs transition-colors"
                    >
                      + Add Section
                    </button>
                  </div>
                </div>
              ) : (
                <div
                  ref={canvasRef}
                  className="form-canvas relative w-full flex-1 min-h-0"
                  style={showGrid ? { minHeight: gridMinHeight } : undefined}
                >
                  {mounted && showGrid && (
                    <FormGridLines
                      width={canvasWidth > 0 ? canvasWidth : 800}
                      cols={cols}
                      rowHeight={rowHeight}
                      rows={gridRows}
                    />
                  )}
                  {mounted && (
                    <GridLayout
                      width={canvasWidth > 0 ? canvasWidth : 800}
                      layout={canvasLayout}
                      compactor={verticalCompactor}
                      gridConfig={{
                        cols,
                        rowHeight,
                        margin: GRID_MARGIN,
                        containerPadding: [0, 0],
                      }}
                      dragConfig={{
                        enabled: true,
                        handle: '.drag-handle',
                      }}
                      resizeConfig={{
                        enabled: true,
                        handles: ['e', 's', 'se'],
                      }}
                      onLayoutChange={handleLayoutChange}
                      className="relative z-10 transition-all"
                    >
                      {activeTabItems.map((it) => {
                        const isSelected = selected === it.i;
                        const groupTitle = it.groupId
                          ? items.find((g) => g.isGroup && (g.groupId === it.groupId || g.i === it.groupId))?.label
                          : null;
                        const resolved = it.optionsList ? resolvedLists[it.optionsList] : null;
                        const itVal = formValues[it.i] ?? (it.fieldName ? formValues[it.fieldName] : '');

                        return (
                          <FormCanvasItem
                            key={it.i}
                            item={it}
                            displayLabel={it.fieldName ? registryFieldLabel(it, fields) : undefined}
                            referenceTarget={fields.find((field) => field.field_name === it.fieldName)?.reference_entity_type || undefined}
                            referenceMultiple={Boolean(fields.find((field) => field.field_name === it.fieldName)?.reference_multiple)}
                            isSelected={isSelected}
                            value={itVal}
                            onChange={(val) =>
                              setFormValues((prev) => ({
                                ...prev,
                                [it.i]: val,
                                ...(it.fieldName ? { [it.fieldName]: val } : {}),
                              }))
                            }
                            resolvedList={resolved}
                            conditions={conditions}
                            groupTitle={groupTitle}
                            onSelect={selectItem}
                            onRemove={removeItem}
                          />
                        );
                      })}
                    </GridLayout>
                  )}
                </div>
              )}
            </div>
          </main>

        {(selectedItem || settingsOpen) && (
          <div className="absolute inset-y-0 right-0 z-30 flex h-full shadow-xl">
            <FormInspector
              selectedItem={selectedItem}
              allItems={items}
              tabs={tabs}
              cols={cols}
              publishedLists={publishedLists}
              resolvedLists={resolvedLists}
              conditions={conditions}
              entityType={entityType}
              fields={fields}
              onPatchItem={patchItem}
              onRemoveItem={removeItem}
              onEnsureResolved={ensureResolved}
              onOpenConditionModal={handleOpenConditionModal}
              onCreateGroup={addGroup}
              showGrid={showGrid}
              onShowGridChange={setGridVisible}
              onOpenJson={() => setJsonOpen(true)}
              onOpenHistory={handleOpenHistory}
              onDeleteForm={handleDelete}
              deletingForm={deleting}
              onClose={() => {
                setSelected(null);
                setSettingsOpen(false);
              }}
            />
          </div>
        )}
      </div>
    </div>

      {/* Interactive Preview Modal */}
      {previewOpen && (
        <FormPreviewModal
          entityType={entityType}
          items={items}
          tabs={tabs}
          cols={cols}
          rowHeight={rowHeight}
          workflowStates={workflowStates}
          resolvedLists={resolvedLists}
          conditions={conditions}
          fields={fields}
          onClose={() => setPreviewOpen(false)}
        />
      )}

      {/* JSON Schema Modal */}
      {jsonOpen && (
        <FormJsonModal
          entityType={entityType}
          items={items}
          tabs={tabs}
          cols={cols}
          rowHeight={rowHeight}
          onClose={() => setJsonOpen(false)}
          onImport={(imported, importedTabs, newCols, newRowHeight) => {
            setItems(imported);
            setCols(newCols);
            setRowHeight(newRowHeight);
            if (importedTabs && importedTabs.length > 0) {
              setTabs(importedTabs);
              setActiveTabId(importedTabs[0].id);
            }
            setDirty(true);
            flash('ok', `Imported ${imported.length} items from schema JSON.`);
          }}
        />
      )}

      {/* Tab Settings Modal */}
      {tabModalOpen && editingTab && (
        <TabSettingsModal
          tab={editingTab}
          allTabs={tabs}
          conditions={conditions}
          onSave={handleSaveTab}
          onDelete={handleDeleteTab}
          onMoveTab={handleMoveTabById}
          onReorderTabs={handleReorderTabs}
          onClose={() => {
            setTabModalOpen(false);
            setEditingTab(null);
          }}
          onOpenConditionModal={() => handleOpenConditionModal()}
        />
      )}

      {/* Central Condition Modal (Create/Edit condition definition) */}
      {conditionModalOpen && (
        <ConditionModal
          variant="dialog"
          anchorY={conditionAnchorY}
          entityType={entityType}
          conditionTypes={conditionTypes}
          fields={fields}
          initial={conditionToEdit}
          onClose={() => {
            setConditionModalOpen(false);
            setConditionToEdit(null);
            setConditionAnchorY(null);
          }}
          onSaved={handleConditionSaved}
        />
      )}

      {/* Central Conditions Overview Slideout/Modal */}
      {centralConditionsListOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs" onMouseDown={() => setCentralConditionsListOpen(false)}>
          <div
            className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-2xl"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-gray-200 px-5 py-3">
              <h2 className="text-sm font-bold text-gray-900">
                Central Conditions for <span className="font-mono text-blue-700">{entityType}</span>
              </h2>
              <button
                type="button"
                onClick={() => setCentralConditionsListOpen(false)}
                className="rounded-md p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-600"
              >
                ✕
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-4">
              <ConditionList />
            </div>
          </div>
        </div>
      )}

      {/* Form Version History Modal */}
      {formHistoryOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
          onMouseDown={() => setFormHistoryOpen(false)}
        >
          <div
            className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-2xl animate-in fade-in zoom-in-95 duration-150"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-gray-200 px-5 py-3.5">
              <div className="flex items-center gap-2">
                <History className="h-4 w-4 text-gray-500" />
                <h3 className="text-sm font-bold text-gray-900">
                  Form History · <span className="font-mono text-gray-600">{entityType}</span>
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setFormHistoryOpen(false)}
                className="rounded-md p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-600 transition-colors"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto p-4">
              {loadingHistory ? (
                <div className="flex items-center justify-center py-12 text-gray-400">
                  <Loader2 className="h-5 w-5 animate-spin" />
                  <span className="ml-2 text-xs">Loading form history…</span>
                </div>
              ) : formHistory.length === 0 ? (
                <p className="py-8 text-center text-xs text-gray-400">No previous form layout versions found.</p>
              ) : (
                <div className="divide-y divide-gray-100 rounded-lg border border-gray-200 bg-white">
                  {formHistory.map((snap) => {
                    const isCurrent = snap.version_label === versionLabel;
                    const itemCount = snap.layout?.length ?? 0;

                    return (
                      <div
                        key={snap.id}
                        className={`flex items-center justify-between p-3.5 transition-colors ${
                          isCurrent ? 'bg-blue-50/40' : 'hover:bg-gray-50'
                        }`}
                      >
                        <div className="flex flex-col gap-1">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-bold text-gray-900">{snap.version_label}</span>
                            {isCurrent && (
                              <span className="rounded-md bg-blue-100 px-1.5 py-0.5 text-[10px] font-semibold text-blue-800">
                                Active in Editor
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-3 text-[11px] text-gray-500">
                            <span>{itemCount} item{itemCount === 1 ? '' : 's'}</span>
                            <span>·</span>
                            <span>{snap.cols} columns</span>
                            {snap.created_at && (
                              <>
                                <span>·</span>
                                <span className="flex items-center gap-1">
                                  <Calendar className="h-3 w-3 text-gray-400" />
                                  Saved {new Date(snap.created_at).toLocaleDateString()}
                                </span>
                              </>
                            )}
                          </div>
                        </div>

                        {!isCurrent && (
                          <button
                            type="button"
                            onClick={() => handleLoadFormSnapshot(snap)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 py-1 text-xs font-semibold text-gray-700 shadow-2xs hover:border-gray-300 hover:bg-gray-50 hover:text-gray-900 transition-colors"
                          >
                            <span>Restore</span>
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="flex items-center justify-end border-t border-gray-200 px-4 py-3">
              <button
                type="button"
                onClick={() => setFormHistoryOpen(false)}
                className="rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-xs font-semibold text-gray-700 hover:bg-gray-50 transition-colors"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}