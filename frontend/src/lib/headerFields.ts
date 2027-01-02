import type { EntityField, HeaderDesign, RecordNumberSetting } from '../types';

/** The server keeps the same list, in backend/services/report_header.py. */
export const HEADER_FIELDS = [
  'report_name', 'record_number', 'record_title', 'record_status',
  'print_date', 'printed_by', 'page', 'pages',
] as const;

export type HeaderField = typeof HEADER_FIELDS[number];

export interface HeaderChoice {
  label: string;
  ticked: boolean;
}

export type HeaderValues = Record<HeaderField, string> & {
  /** What each field of the record prints, by field name. In a text it is written {field:location}. */
  fields: Record<string, string>;
  /** The choices of each field that has some, by field name. */
  choices: Record<string, HeaderChoice[]>;
};

export interface FieldChoice {
  label: string;
  /** What the choice adds to the text. */
  insert: string;
}

export interface FieldGroup {
  group: string;
  choices: FieldChoice[];
}

/** These hold rows or files, which do not fit in a line of text. */
const NOT_TEXT = new Set(['table', 'checklist', 'file', 'asset_table', 'safety_plan']);
/** The server checks the same types. */
const TICK_TYPES = new Set(['select', 'selection', 'checkbox_group', 'boolean']);

export const fieldLabel = (field: EntityField) => field.label || field.field_name;

/** What a text in the header can print besides its own words. */
export function textFieldGroups(fields: EntityField[]): FieldGroup[] {
  return [
    {
      group: 'Record',
      choices: [
        { label: 'Record title', insert: '{record_title}' },
        { label: 'Status', insert: '{record_status}' },
        { label: 'Record id', insert: '{record_number}' },
      ],
    },
    {
      group: 'Fields',
      choices: fields
        .filter((field) => !NOT_TEXT.has(field.field_type))
        .map((field) => ({ label: fieldLabel(field), insert: `{field:${field.field_name}}` })),
    },
    {
      group: 'Print',
      choices: [
        { label: 'Print view name', insert: '{report_name}' },
        { label: 'Print date', insert: '{print_date}' },
        { label: 'Printed by', insert: '{printed_by}' },
        { label: 'Page X of Y', insert: 'Page {page} of {pages}' },
      ],
    },
  ];
}

/** The fields whose choices can be printed as tick boxes. */
export function tickFields(fields: EntityField[]): EntityField[] {
  return fields.filter((field) => TICK_TYPES.has(field.field_type));
}

function shortDate(date: Date): string {
  return date.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

export function printDate(): string {
  return shortDate(new Date());
}

/** A date reads like the print date. A day without a time stays that day in every time zone. */
export function fieldDate(value: unknown, withTime: boolean): string | null {
  const text = String(value ?? '').trim();
  if (!text) return null;
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(text) ? `${text}T00:00` : text);
  if (Number.isNaN(date.getTime())) return null;
  return withTime ? `${shortDate(date)}, ${date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}` : shortDate(date);
}

/** What the ID of a record looks like: short when its type is numbered, and long when it is not. */
export function exampleRecordId(numbers: RecordNumberSetting | undefined): string {
  return numbers?.enabled ? `${numbers.prefix}1001` : '7f3a2b10-5c4d-4e8f-9a61-2d0b8c7e1f35';
}

/** Shown while a header is designed, when there is no record to read from. */
export function exampleValues(fields: EntityField[], choices: Record<string, string[]>, recordId: string): HeaderValues {
  const values: HeaderValues = {
    report_name: 'Print view',
    record_number: recordId,
    record_title: 'Record title',
    record_status: 'Status',
    print_date: printDate(),
    printed_by: 'Your name',
    page: '1',
    pages: '3',
    fields: {},
    choices: {},
  };
  for (const field of fields) {
    values.fields[field.field_name] = fieldLabel(field);
    const labels = choices[field.field_name] ?? [];
    // Nothing is ticked: a tick here would look like the choice of a record.
    if (labels.length > 0) values.choices[field.field_name] = labels.map((label) => ({ label, ticked: false }));
  }
  return values;
}

const RECORD_FIELD = /\{field:([a-z][a-z0-9_]*)\}/g;

/** A field this record does not have prints nothing. */
export function fillFields(text: string, values: HeaderValues): string {
  return text
    .replace(/\{([a-z_]+)\}|\{field:([a-z][a-z0-9_]*)\}/g, (whole, name: string | undefined, own: string | undefined) => {
      if (own) return values.fields[own] ?? '';
      return (HEADER_FIELDS as readonly string[]).includes(name ?? '') ? values[name as HeaderField] : whole;
    });
}

/** The fields of the record that the header prints as text. */
export function recordFieldsIn(header: HeaderDesign): Set<string> {
  const texts = header.items.flatMap((box) => (box.kind === 'text' && box.text ? [box.text] : []));
  return new Set(texts.flatMap((words) => [...words.matchAll(RECORD_FIELD)].map((match) => match[1])));
}
