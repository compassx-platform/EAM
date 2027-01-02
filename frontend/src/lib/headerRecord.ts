import { api } from '../api/client';
import type { EntityField, EntityRecord, HeaderDesign } from '../types';
import { fieldDate, recordFieldsIn, type HeaderChoice, type HeaderValues } from './headerFields';
import { printPieces } from './printValue';
import { recordTitle, shortId } from './recordTitle';

/** A list is stored as a list, or as the text of one. */
function listOf(value: unknown): unknown[] {
  if (Array.isArray(value)) return value;
  if (typeof value === 'string' && value.trim().startsWith('[')) {
    try {
      const parsed: unknown = JSON.parse(value);
      if (Array.isArray(parsed)) return parsed;
    } catch {
      /* ordinary text */
    }
  }
  return value === null || value === undefined || value === '' ? [] : [value];
}

const words = (value: unknown) => printPieces(value).flatMap((piece) => (piece.type === 'text' && piece.text ? [piece.text] : []));

const partsOf = (text: string) => text.split(',').map((part) => part.trim()).filter(Boolean);
/** A choice may hold a comma itself, and the form does not keep the space after it. */
const keyOf = (parts: string[]) => parts.join(',').toLowerCase();

/**
 * The choices of a field, with the record's own ticked. A form can change after a record was
 * filled in, so a value that is no longer a choice is added at the end: a print never hides it.
 */
function tickChoices(field: EntityField, labels: string[], value: unknown): HeaderChoice[] {
  const known = new Map(labels.map((label) => [keyOf(partsOf(label)), label]));
  const ticked = new Set<string>();
  const others = new Set<string>();
  for (const text of listOf(value).flatMap(words)) {
    const parts = partsOf(text);
    const left: string[] = [];
    let at = 0;
    while (at < parts.length) {
      let end = parts.length;
      while (end > at && !known.has(keyOf(parts.slice(at, end)))) end -= 1;
      if (end > at) ticked.add(known.get(keyOf(parts.slice(at, end)))!);
      else left.push(parts[at]);
      at = Math.max(end, at + 1);
    }
    // Only a checkbox group holds several values in one text.
    const whole = field.field_type !== 'checkbox_group' && left.length === parts.length;
    for (const other of whole ? [text.trim()] : left) others.add(other);
  }
  const extra = field.field_type === 'boolean' ? [] : [...others].filter(Boolean);
  return [...labels.map((label) => ({ label, ticked: ticked.has(label) })), ...extra.map((label) => ({ label, ticked: true }))];
}

function fieldText(field: EntityField, value: unknown): string {
  if (field.field_type === 'date' || field.field_type === 'datetime') {
    const date = fieldDate(value, field.field_type === 'datetime');
    if (date) return date;
  }
  return words(value).join(', ');
}

/** The name behind a stored id, or the id itself when it cannot be found. */
async function linkedName(target: string, id: string): Promise<string> {
  try {
    if (target === 'person') return (await api.getPerson(id)).display_name || id;
    if (target === 'person_group') return (await api.getPersonGroup(id)).description || id;
    if (target === 'classification') return (await api.getClassification(id)).description || id;
    if (target === 'company') return (await api.listAllCompanies()).find((row) => row.company === id)?.name || id;
    const { entity } = await api.getEntity(target, id);
    return recordTitle(entity) || shortId(entity);
  } catch {
    return id;
  }
}

/** The names of the people, companies, and records that the header prints. */
export async function linkedNames(header: HeaderDesign, fields: EntityField[], record: EntityRecord): Promise<Record<string, string>> {
  const printed = recordFieldsIn(header);
  // An asset is stored with its name.
  const linked = fields.filter((field) => (
    field.field_type === 'entity_reference' && field.reference_entity_type && field.reference_entity_type !== 'asset' && printed.has(field.field_name)
  ));
  const names = await Promise.all(linked.map(async (field) => {
    const ids = listOf(record.custom_fields?.[field.field_name]).map(String);
    return [field.field_name, (await Promise.all(ids.map((id) => linkedName(field.reference_entity_type!, id)))).join(', ')];
  }));
  return Object.fromEntries(names);
}

/** What the header prints for each field of this record. */
export function recordHeaderValues(
  fields: EntityField[],
  record: EntityRecord | null,
  choices: Record<string, string[]>,
  names: Record<string, string>,
): Pick<HeaderValues, 'fields' | 'choices'> {
  const values: Pick<HeaderValues, 'fields' | 'choices'> = { fields: {}, choices: {} };
  for (const field of fields) {
    const value = record?.custom_fields?.[field.field_name];
    values.fields[field.field_name] = names[field.field_name] ?? fieldText(field, value);
    const labels = choices[field.field_name];
    if (labels) values.choices[field.field_name] = tickChoices(field, labels, value);
  }
  return values;
}
