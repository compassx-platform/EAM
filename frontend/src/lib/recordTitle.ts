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
