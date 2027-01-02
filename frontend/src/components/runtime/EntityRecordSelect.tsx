import { useEffect, useState } from 'react';
import { ChevronDown, Database } from 'lucide-react';
import { api } from '../../api/client';
import { recordLabel } from '../../lib/recordTitle';
import type { EntityRecord } from '../../types';

/** Dropdown of records for one entity type. The stored value is the record id. */
export function EntityRecordSelect({
  entityType,
  value,
  onChange,
  readOnly = false,
  placeholder,
  id,
  className,
}: {
  entityType: string;
  value: string;
  onChange: (value: string) => void;
  readOnly?: boolean;
  placeholder?: string;
  id?: string;
  className?: string;
}) {
  const [records, setRecords] = useState<EntityRecord[]>([]);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoaded(false);
    api.listEntities(entityType, { limit: 200 })
      .then((page) => {
        if (!cancelled) setRecords(page.items || []);
      })
      .catch(() => {
        if (!cancelled) setRecords([]);
      })
      .finally(() => {
        if (!cancelled) setLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, [entityType]);

  const known = records.some((record) => record.id === value);

  // The list holds the newest records, so an older one that is already linked is loaded by itself
  useEffect(() => {
    if (!loaded || !value || known) return;
    let cancelled = false;
    api.getEntity(entityType, value)
      .then(({ entity }) => {
        if (!cancelled) setRecords((rows) => [entity, ...rows.filter((row) => row.id !== entity.id)]);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [entityType, value, loaded, known]);

  return (
    <div className="relative w-full" onMouseDown={(e) => e.stopPropagation()} onClick={(e) => e.stopPropagation()}>
      <select
        id={id}
        value={value}
        disabled={readOnly}
        onChange={(e) => !readOnly && onChange(e.target.value)}
        className={className || 'w-full appearance-none rounded-md border border-gray-300 bg-white pl-8 pr-8 py-2 text-xs text-gray-900 focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600 shadow-2xs'}
      >
        <option value="">{placeholder || 'Select record…'}</option>
        {value && !known && <option value={value}>{value}</option>}
        {records.map((record) => (
          <option key={record.id} value={record.id}>
            {recordLabel(record)}
          </option>
        ))}
      </select>
      <Database className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-gray-400" />
      <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-gray-400" />
    </div>
  );
}
