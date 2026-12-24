import { useRef, useState } from 'react';
import { Download, FileSpreadsheet, Upload } from 'lucide-react';
import { api } from '../../api/client';

interface CsvActionsProps {
  dataset: string;
  entityType?: string;
  onImported?: () => void;
}

export function CsvActions({ dataset, entityType, onImported }: CsvActionsProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<'export' | 'template' | 'import' | null>(null);

  const run = async (kind: 'export' | 'template' | 'import', file?: File) => {
    setBusy(kind);
    try {
      if (kind === 'export') {
        await api.downloadBulkCsv(dataset, 'export', entityType);
      } else if (kind === 'template') {
        await api.downloadBulkCsv(dataset, 'template', entityType);
      } else if (file) {
        const result = await api.importBulkCsv(dataset, file, entityType);
        const errors = result.errors?.length
          ? `\n${result.errors.slice(0, 8).join('\n')}${result.errors.length > 8 ? '\n…' : ''}`
          : '';
        window.alert(
          `Import finished. Created ${result.created}, updated ${result.updated}, skipped ${result.skipped}.${errors}`,
        );
        onImported?.();
      }
    } catch (err) {
      window.alert(err instanceof Error ? err.message : 'The CSV action failed.');
    } finally {
      setBusy(null);
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  return (
    <div className="flex items-center gap-1.5">
      <button
        type="button"
        onClick={() => run('export')}
        disabled={busy !== null}
        title="Export CSV"
        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-2.5 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
      >
        <Download className="h-3.5 w-3.5 text-gray-500" />
        <span>Export</span>
      </button>
      <button
        type="button"
        onClick={() => run('template')}
        disabled={busy !== null}
        title="Download import template"
        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-2.5 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
      >
        <FileSpreadsheet className="h-3.5 w-3.5 text-gray-500" />
        <span>Template</span>
      </button>
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        disabled={busy !== null}
        title="Import CSV"
        className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-2.5 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"
      >
        <Upload className="h-3.5 w-3.5 text-gray-500" />
        <span>Import</span>
      </button>
      <input
        ref={inputRef}
        type="file"
        accept=".csv,text/csv"
        className="hidden"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) void run('import', file);
        }}
      />
    </div>
  );
}
