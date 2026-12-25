const TITLE_KEYS = ['title', 'name', 'subject', 'summary', 'label'];

/** What a person calls the record: the first of its title-like fields that has a value. */
export function recordTitle(record: { custom_fields?: Record<string, unknown> } | null | undefined): string | null {
  const values = record?.custom_fields || {};
  for (const key of TITLE_KEYS) {
    const value = values[key];
    if (value !== undefined && value !== null && String(value).trim() !== '') return String(value);
  }
  return null;
}

interface NumberedRecord {
  id: string;
  record_number?: string | null;
  custom_fields?: Record<string, unknown>;
}

/** The ID people use, such as WO-1001. A record type that is not numbered still has only the long one. */
export function shortId(record: NumberedRecord): string {
  return record.record_number || record.id;
}

/** One line that names a record in a list of choices, such as "WO-1001 · Replace pump seal". */
export function recordLabel(record: NumberedRecord): string {
  const title = recordTitle(record);
  if (!title) return shortId(record);
  return record.record_number ? `${record.record_number} · ${title}` : title;
}

const LONG_ID = /[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/g;

/** A link to a record is stored as its long ID. This gives the value with the short IDs in their place. */
export function withShortIds(value: unknown, numbers: Record<string, string>): unknown {
  if (Object.keys(numbers).length === 0) return value;
  if (typeof value === 'string') return value.replace(LONG_ID, (id) => numbers[id] || id);
  if (Array.isArray(value)) return value.map((item) => withShortIds(item, numbers));
  return value;
}
