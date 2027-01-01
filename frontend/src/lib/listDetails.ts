import { bindFieldChoices } from '../components/forms/formUtils';
import type { EntityField, EntityFormItem, ListColumnType, ListDetails, ResolvedList } from '../types';

/** What a list says about an option, such as "Width 40 · Weight 20". Empty for a list without extra columns. */
export function choiceNote(details: ListDetails | null | undefined, option: string): string {
  const row = details?.rows[option];
  if (!row) return '';
  return details.columns
    .filter((column) => row[column.key] !== undefined)
    .map((column) => `${column.label} ${row[column.key]}`)
    .join(' · ');
}

/** Whether a column can fill a field of this type. The server applies the same rule. */
export function canFill(columnType: ListColumnType, fieldType: string | null | undefined): boolean {
  if (fieldType === 'text' || fieldType === 'long_text') return true;
  return columnType === 'number' && fieldType === 'number';
}

/** The column keys of a form item and the field each one fills. */
export function fillFieldsOf(item: EntityFormItem): Record<string, string> {
  return item.fillFields ?? item.fill_fields ?? {};
}

/** A choice field that fills others. Each pair is a column key and the field it fills. */
export interface ListFill {
  item: EntityFormItem;
  details: ListDetails;
  pairs: Array<[string, string]>;
}

/** The choice fields of a form that fill others, with the pairs that can work. */
export function listFills(
  items: EntityFormItem[],
  fields: EntityField[],
  lists: Record<string, ResolvedList>,
): ListFill[] {
  const byName = new Map(fields.map((field) => [field.field_name, field]));
  return items.flatMap((item) => {
    const wanted = Object.entries(fillFieldsOf(item));
    if (wanted.length === 0) return [];
    const { optionsList } = bindFieldChoices(item, byName.get(item.fieldName || ''));
    const details = optionsList ? lists[optionsList]?.details : null;
    if (!details) return [];
    const types = new Map(details.columns.map((column) => [column.key, column.type]));
    const pairs = wanted.filter(([column, target]) => {
      const type = types.get(column);
      return type !== undefined && canFill(type, byName.get(target)?.field_type);
    });
    return pairs.length > 0 ? [{ item, details, pairs }] : [];
  });
}

/**
 * The values a new choice puts in other fields, by field name. A row without a value empties
 * its field. Forms that also keep values by layout item pass their items to get both keys.
 */
export function filledBy(
  fills: ListFill[],
  item: EntityFormItem,
  choice: string,
  items: EntityFormItem[] = [],
): Record<string, string> {
  const values: Record<string, string> = {};
  const fill = fills.find((entry) => entry.item.i === item.i);
  for (const [column, target] of fill?.pairs ?? []) {
    const value = String(fill.details.rows[choice]?.[column] ?? '');
    values[target] = value;
    for (const other of items) {
      if (other.fieldName === target) values[other.i] = value;
    }
  }
  return values;
}

/** The fields whose value comes from the chosen row, each with the choice field that fills it. */
export function filledFields(fills: ListFill[], values: Record<string, unknown>): Map<string, EntityFormItem> {
  const filled = new Map<string, EntityFormItem>();
  for (const { item, details, pairs } of fills) {
    const row = details.rows[String(values[item.i] ?? values[item.fieldName || ''] ?? '')];
    for (const [column, target] of pairs) {
      if (row?.[column] !== undefined) filled.set(target, item);
    }
  }
  return filled;
}
