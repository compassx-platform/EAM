import { ArrowRight } from 'lucide-react';
import type { EntityField, EntityFormItem, ListDetails } from '../../types';
import { canFill, fillFieldsOf } from '../../lib/listDetails';
import { AnchoredDialog } from '../people/AnchoredDialog';

interface FillFieldsDialogProps {
  /** The choice field whose list has the extra columns. */
  item: EntityFormItem;
  items: EntityFormItem[];
  fields: EntityField[];
  details: ListDetails;
  anchorY?: number | null;
  onChange: (fillFields: Record<string, string>) => void;
  onClose: () => void;
}

/** Chooses which field each column of the list fills. */
export function FillFieldsDialog({ item, items, fields, details, anchorY, onChange, onClose }: FillFieldsDialogProps) {
  const fills = fillFieldsOf(item);
  const placed = new Set(items.map((other) => other.fieldName));
  const filledByOthers = new Set(
    items.filter((other) => other.i !== item.i).flatMap((other) => Object.values(fillFieldsOf(other))),
  );

  const choose = (columnKey: string, target: string) => {
    const next: Record<string, string> = {};
    for (const { key } of details.columns) {
      const value = key === columnKey ? target : fills[key];
      if (value) next[key] = value;
    }
    onChange(next);
  };

  return (
    <AnchoredDialog isOpen onClose={onClose} title="Fill other fields" anchorY={anchorY ?? undefined}>
      <div className="flex flex-col gap-2.5">
        {details.columns.map((column) => {
          const current = fills[column.key] ?? '';
          const choices = fields.filter((field) => (
            canFill(column.type, field.field_type)
            && !filledByOthers.has(field.field_name)
            && (field.field_name === current || !Object.values(fills).includes(field.field_name))
          ));
          return (
            <label key={column.key} className="flex items-center gap-2 text-xs text-gray-700">
              <span className="w-24 shrink-0 truncate font-medium" title={column.label}>{column.label}</span>
              <ArrowRight className="h-3.5 w-3.5 shrink-0 text-gray-400" />
              <select
                value={current}
                onChange={(e) => choose(column.key, e.target.value)}
                className="min-w-0 flex-1 rounded-md border border-gray-300 bg-white px-2 py-1.5 text-xs text-gray-800 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
              >
                <option value="">Not used</option>
                {current && !choices.some((field) => field.field_name === current) && (
                  <option value={current}>{current} (can no longer be filled)</option>
                )}
                {choices.map((field) => (
                  <option key={field.field_name} value={field.field_name}>
                    {(field.label || '').trim() || field.field_name}
                    {placed.has(field.field_name) ? '' : ' (not on this form)'}
                  </option>
                ))}
              </select>
            </label>
          );
        })}
        <p className="text-[11px] text-gray-400">
          A number column fills number and text fields. A text column fills text fields.
        </p>
      </div>
    </AnchoredDialog>
  );
}
