import { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { api } from '../../api/client';
import { AssetPicker } from './AssetPicker';
import { EntityRecordSelect } from './EntityRecordSelect';

interface Choice {
  id: string;
  label: string;
}

function parseIdList(value: string): string[] {
  if (!value) return [];
  try {
    const parsed = JSON.parse(value);
    if (Array.isArray(parsed)) {
      return parsed.map((item) => String(item).trim()).filter(Boolean);
    }
  } catch {
    /* a single id */
  }
  const one = value.trim();
  return one ? [one] : [];
}

/** Picks one or many records from the catalog chosen on the entity field. */
export function CatalogPicker({
  target,
  multiple = false,
  value,
  onChange,
  readOnly = false,
  siteId,
  placeholder,
  id,
}: {
  target: string;
  multiple?: boolean;
  value: string;
  onChange: (value: string) => void;
  readOnly?: boolean;
  siteId?: string;
  placeholder?: string;
  id?: string;
}) {
  const catalog = (target || '').trim().toLowerCase();
  const [choices, setChoices] = useState<Choice[]>([]);

  useEffect(() => {
    if (!catalog || catalog === 'asset') return;
    let cancelled = false;
    const apply = (rows: Choice[]) => {
      if (!cancelled) setChoices(rows);
    };
    if (catalog === 'classification') {
      api.listClassifications({ status: 'ACTIVE' })
        .then((rows) => apply(rows.map((row) => ({
          id: row.classstructure_id,
          label: row.description ? `${row.description} (${row.classification_id})` : row.classification_id,
        }))))
        .catch(() => apply([]));
    } else if (catalog === 'company') {
      api.listAllCompanies()
        .then((rows) => apply(rows.filter((row) => !row.disabled).map((row) => ({
          id: row.company,
          label: row.name ? `${row.name} (${row.company})` : row.company,
        }))))
        .catch(() => apply([]));
    } else if (catalog === 'person') {
      api.listPersons({ status: 'ACTIVE', limit: 200 })
        .then((page) => apply((page.items || []).map((person) => ({
          id: person.person_id,
          label: `${person.display_name} (${person.person_id})`,
        }))))
        .catch(() => apply([]));
    } else if (catalog === 'person_group') {
      api.listPersonGroups()
        .then((page) => apply((page.items || []).map((group) => ({
          id: group.group_name,
          label: group.description ? `${group.group_name} — ${group.description}` : group.group_name,
        }))))
        .catch(() => apply([]));
    } else if (multiple) {
      api.listEntities(catalog, { limit: 200 })
        .then((page) => apply((page.items || []).map((record) => {
          const title = record.custom_fields?.title;
          const label = typeof title === 'string' && title.trim() ? title.trim() : record.id;
          return { id: record.id, label };
        })))
        .catch(() => apply([]));
    }
    return () => {
      cancelled = true;
    };
  }, [catalog, multiple]);

  if (!catalog) {
    return (
      <input
        id={id}
        disabled
        readOnly
        value=""
        placeholder="Choose what this field points at on the entity"
        className="w-full rounded-md border border-dashed border-gray-300 bg-gray-50 px-3 py-2 text-xs text-gray-400"
      />
    );
  }

  if (catalog === 'asset') {
    return (
      <AssetPicker
        value={value}
        multiple={multiple}
        siteId={siteId}
        readOnly={readOnly}
        onChange={onChange}
      />
    );
  }

  if (!multiple && catalog !== 'classification' && catalog !== 'company' && catalog !== 'person' && catalog !== 'person_group') {
    return (
      <EntityRecordSelect
        id={id}
        entityType={catalog}
        value={value}
        readOnly={readOnly}
        placeholder={placeholder || 'Select record…'}
        onChange={onChange}
      />
    );
  }

  if (!multiple) {
    return (
      <select
        id={id}
        value={value}
        disabled={readOnly}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-md border border-gray-300 bg-white px-2 py-2 text-xs text-gray-900 focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600 disabled:bg-gray-50"
      >
        <option value="">{placeholder || 'Select…'}</option>
        {value && !choices.some((choice) => choice.id === value) && (
          <option value={value}>{value}</option>
        )}
        {choices.map((choice) => (
          <option key={choice.id} value={choice.id}>{choice.label}</option>
        ))}
      </select>
    );
  }

  const selected = parseIdList(value);
  const add = (nextId: string) => {
    if (!nextId || selected.includes(nextId)) return;
    onChange(JSON.stringify([...selected, nextId]));
  };
  return (
    <div className="flex flex-col gap-1.5">
      {selected.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {selected.map((itemId) => {
            const choice = choices.find((row) => row.id === itemId);
            return (
              <span key={itemId} className="inline-flex items-center gap-1 rounded-md border border-gray-200 bg-gray-50 px-1.5 py-0.5 text-[11px] text-gray-700">
                {choice?.label || itemId}
                {!readOnly && (
                  <button
                    type="button"
                    onClick={() => onChange(JSON.stringify(selected.filter((id) => id !== itemId)))}
                    className="text-gray-400 hover:text-gray-700"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </span>
            );
          })}
        </div>
      )}
      {!readOnly && (
        <select
          id={id}
          value=""
          onChange={(e) => add(e.target.value)}
          className="w-full rounded-md border border-gray-300 bg-white px-2 py-2 text-xs text-gray-900 focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600"
        >
          <option value="">{placeholder || 'Add…'}</option>
          {choices.filter((choice) => !selected.includes(choice.id)).map((choice) => (
            <option key={choice.id} value={choice.id}>{choice.label}</option>
          ))}
        </select>
      )}
    </div>
  );
}
