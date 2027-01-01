import type { ComponentType } from 'react';
import {
  Type,
  AlignLeft,
  Hash,
  Mail,
  Phone,
  Link,
  Calendar,
  CalendarClock,
  Clock,
  ListChecks,
  CheckSquare,
  ChevronDown,
  ToggleRight,
  Table2,
  Paperclip,
  Heading,
  Layers,
  FileText,
} from 'lucide-react';
import type { EntityFormItem } from '../../types';

export function getFieldTypeIcon(type?: string): ComponentType<{ className?: string }> {
  switch (type) {
    case 'text':
      return Type;
    case 'long_text':
      return AlignLeft;
    case 'number':
      return Hash;
    case 'email':
      return Mail;
    case 'phone':
      return Phone;
    case 'url':
      return Link;
    case 'date':
      return Calendar;
    case 'datetime':
      return CalendarClock;
    case 'time':
      return Clock;
    case 'selection':
      return ListChecks;
    case 'checkbox_group':
      return CheckSquare;
    case 'dropdown':
      return ChevronDown;
    case 'boolean':
      return ToggleRight;
    case 'table':
      return Table2;
    case 'checklist':
      return ListChecks;
    case 'file':
    case 'file_attachment':
    case 'attachment':
      return Paperclip;
    case 'header':
      return Heading;
    case 'group':
      return Layers;
    default:
      return FileText;
  }
}

/**
 * Format bytes to readable string (e.g. 5.2 MB)
 */
export function formatFileSize(bytes: number): string {
  if (!bytes) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * Generate a unique ID for new layout items.
 */
/** The label shown for a placed field. The entity field label wins over the copy stored on the form. */
export function registryFieldLabel(
  item: { label?: string | null; fieldName?: string | null; field_name?: string | null },
  fields?: Array<{ field_name: string; label?: string | null }>,
): string {
  const name = item.fieldName || item.field_name || '';
  const registered = name ? fields?.find((field) => field.field_name === name) : undefined;
  const fromRegistry = (registered?.label || '').trim();
  if (fromRegistry) return fromRegistry;
  return (item.label || '').trim() || name || 'Field';
}

type ChoiceField = {
  field_name: string;
  field_type?: string | null;
  select_options?: string[] | null;
  option_list_key?: string | null;
};

/**
 * A form item saved as `select` with an empty option list still has to show the
 * field's published list. Many choices on the field render as a checkbox group.
 */
export function bindFieldChoices<T extends {
  fieldType?: string | null;
  fieldName?: string | null;
  options?: string[] | null;
  optionsList?: string | null;
  isHeader?: boolean | null;
  isGroup?: boolean | null;
}>(item: T, field?: ChoiceField | null): T {
  if (!field || item.isHeader || item.isGroup) return item;
  const layoutType = item.fieldType || '';
  let fieldType = layoutType;
  if (field.field_type === 'checkbox_group' && ['', 'select', 'dropdown', 'selection'].includes(layoutType)) {
    fieldType = 'checkbox_group';
  } else if (layoutType === 'select') {
    fieldType = field.field_type === 'selection' ? 'selection' : 'dropdown';
  }
  const optionsList = item.optionsList || field.option_list_key || null;
  const own = item.options || [];
  const options = own.length > 0
    ? own
    : (!optionsList && field.select_options && field.select_options.length > 0
      ? [...field.select_options]
      : own);
  if (
    fieldType === (item.fieldType || '') &&
    optionsList === (item.optionsList || null) &&
    options === own
  ) {
    return item;
  }
  return {
    ...item,
    fieldType: (fieldType || item.fieldType) as T['fieldType'],
    optionsList,
    options,
  };
}

/** Copy current entity labels onto placed fields so a later form save keeps them. */
export function applyRegistryLabels<T extends {
  label?: string | null;
  fieldName?: string | null;
  isHeader?: boolean | null;
  isGroup?: boolean | null;
  is_header?: boolean | null;
  is_group?: boolean | null;
}>(items: T[], fields: Array<{ field_name: string; label?: string | null }>): T[] {
  const byName = new Map(fields.map((field) => [field.field_name, (field.label || '').trim()]));
  return items.map((item) => {
    if (item.isHeader || item.isGroup || item.is_header || item.is_group || !item.fieldName) return item;
    const label = byName.get(item.fieldName);
    if (!label || label === item.label) return item;
    return { ...item, label };
  });
}

/** One row is a label plus its control. The vertical margin is the gap before the next field. */
export const FORM_ROW_HEIGHT = 68;
export const FORM_GRID_MARGIN: [number, number] = [16, 8];
const LEGACY_ROW_HEIGHT = 40;
const LEGACY_ROW_MARGIN = 16;

/** Rows a canvas item needs so its label and control stay inside the resize box. */
export function minRowsForItem(item: {
  isHeader?: boolean | null;
  is_header?: boolean | null;
  isGroup?: boolean | null;
  is_group?: boolean | null;
  fieldType?: string | null;
}): number {
  if (item.isHeader || item.is_header || item.isGroup || item.is_group) return 1;
  switch (item.fieldType) {
    case 'long_text':
    case 'selection':
    case 'checkbox_group':
    case 'file':
    case 'asset':
      return 2;
    case 'table':
    case 'asset_table':
    case 'safety_plan':
    case 'checklist':
      return 3;
    default:
      return 1;
  }
}

/**
 * Older forms used 40px rows, so a normal field needed two rows and looked sparse.
 * Map those heights onto the tighter row without flattening a field that was made taller.
 */
export function resolveFormGrid(
  storedRowHeight: number | null | undefined,
  items: EntityFormItem[]
): { rowHeight: number; items: EntityFormItem[] } {
  const stored = storedRowHeight || LEGACY_ROW_HEIGHT;
  if (stored !== LEGACY_ROW_HEIGHT) {
    return { rowHeight: stored, items };
  }
  const pitch = FORM_ROW_HEIGHT + FORM_GRID_MARGIN[1];
  return {
    rowHeight: FORM_ROW_HEIGHT,
    items: items.map((it) => {
      const oldH = it.h || 1;
      const oldPx = oldH * LEGACY_ROW_HEIGHT + Math.max(0, oldH - 1) * LEGACY_ROW_MARGIN;
      const fitted = Math.max(minRowsForItem(it), Math.round(oldPx / pitch));
      return fitted === oldH ? it : { ...it, h: fitted };
    }),
  };
}

export function nextItemId(prefix: 'field' | 'header' | 'group' = 'field'): string {
  const ts = Date.now().toString(36);
  const rand = Math.random().toString(36).substring(2, 6);
  return `${prefix}:${ts}_${rand}`;
}

/**
 * Calculate the next vertical y-coordinate for placing a new item at the bottom.
 */
export function nextY(items: EntityFormItem[], cols: number = 12): number {
  if (items.length === 0) return 0;
  return Math.max(...items.map((it) => (it.y ?? 0) + (it.h ?? 1)), 0);
}

/**
 * Clean and normalize form layout items.
 */
export function normalizeFormLayout(rawItems: any[], cols: number = 12): EntityFormItem[] {
  if (!Array.isArray(rawItems)) return [];
  return rawItems.map((it) => {
    const isGroup = Boolean(it.isGroup ?? it.is_group ?? it.i?.startsWith('group:'));
    const isHeader = Boolean(it.isHeader ?? it.is_header ?? it.i?.startsWith('header:'));
    return {
      ...it,
      i: String(it.i || nextItemId(isGroup ? 'group' : isHeader ? 'header' : 'field')),
      x: Number.isFinite(Number(it.x)) ? Math.max(0, Math.round(Number(it.x))) : 0,
      y: Number.isFinite(Number(it.y)) ? Math.max(0, Math.round(Number(it.y))) : 0,
      w: Number.isFinite(Number(it.w)) ? Math.max(1, Math.min(cols, Math.round(Number(it.w)))) : (isHeader || isGroup ? cols : 6),
      h: Number.isFinite(Number(it.h)) ? Math.max(1, Math.round(Number(it.h))) : 1,
      isHeader,
      isGroup,
      is_header: undefined,
      is_group: undefined,
      tabId: it.tabId ?? it.tab_id ?? null,
      tab_id: it.tabId ?? it.tab_id ?? null,
      label: it.label ?? (isHeader ? 'Section Header' : isGroup ? 'Form Group' : 'Field'),
      fieldName: it.fieldName ?? it.field_name ?? (isHeader || isGroup ? null : it.i),
      field_name: undefined,
      fieldType: it.fieldType ?? it.field_type ?? null,
      field_type: undefined,
      options: Array.isArray(it.options) && it.options.length > 0
        ? it.options
        : (it.fieldType === 'table' || it.field_type === 'table')
        ? ['Column 1', 'Column 2', 'Column 3']
        : Array.isArray(it.options)
        ? it.options
        : [],
      optionsList: it.optionsList ?? it.options_list ?? null,
      options_list: undefined,
      hiddenOptions: it.hiddenOptions ?? it.hidden_options ?? [],
      hidden_options: undefined,
      fillFields: it.fillFields ?? it.fill_fields ?? undefined,
      fill_fields: undefined,
      groupId: it.groupId ?? it.group_id ?? (isGroup ? it.i : null),
      group_id: undefined,
      groupTitle: it.groupTitle ?? it.group_title ?? (isGroup ? (it.label || 'Group') : null),
      group_title: undefined,
      visibilityCondition: it.visibilityCondition ?? it.visibility_condition ?? null,
      visibility_condition: undefined,
      placeholder: it.placeholder ?? null,
      inputPrefix: (it.inputPrefix ?? it.input_prefix ?? '').trim() || null,
      input_prefix: undefined,
      inputSuffix: (it.inputSuffix ?? it.input_suffix ?? '').trim() || null,
      input_suffix: undefined,
      referenceEntityType: it.referenceEntityType ?? it.reference_entity_type ?? null,
      reference_entity_type: undefined,
      accept: it.accept ?? null,
      maxFileSizeMb: it.maxFileSizeMb ?? it.max_file_size_mb ?? 10,
      max_file_size_mb: undefined,
      allowMultiple: Boolean(it.allowMultiple ?? it.allow_multiple),
      allow_multiple: undefined,
      maxFiles: it.maxFiles ?? it.max_files ?? 5,
      max_files: undefined,
      minRows: it.minRows ?? it.min_rows ?? null,
      min_rows: undefined,
      maxRows: it.maxRows ?? it.max_rows ?? null,
      max_rows: undefined,
      allowAddRows: it.allowAddRows ?? it.allow_add_rows ?? true,
      allow_add_rows: undefined,
      allowDeleteRows: it.allowDeleteRows ?? it.allow_delete_rows ?? true,
      allow_delete_rows: undefined,
      emptyStateText: it.emptyStateText ?? it.empty_state_text ?? null,
      empty_state_text: undefined,
      showSerialNumber: Boolean(it.showSerialNumber ?? it.show_serial_number) || null,
      show_serial_number: undefined,
    };
  });
}

/** Single-value inputs that can show a prefix or suffix beside the box. */
export function supportsInputAffix(fieldType: string | null | undefined): boolean {
  return ['text', 'number', 'email', 'phone', 'url', 'date', 'datetime', 'time', 'long_text', 'dropdown', 'select'].includes(
    fieldType || 'text',
  );
}
