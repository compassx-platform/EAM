import {
  ArrowLeft,
  CheckCircle2,
  Eye,
  Loader2,
  Settings2,
  Save,
  ShieldCheck,
  X,
} from 'lucide-react';
import type { ConditionDefinition } from '../../types';

interface FormToolbarProps {
  entityType: string;
  versionLabel?: string;
  itemCount: number;
  conditions: ConditionDefinition[];
  dirty: boolean;
  saving: boolean;
  notice: { kind: 'ok' | 'err'; text: string } | null;
  onBack: () => void;
  onSave: () => void;
  onOpenPreview: () => void;
  onOpenConditionsList?: () => void;
  settingsOpen?: boolean;
  onOpenSettings?: () => void;
}

export function FormToolbar({
  entityType,
  versionLabel,
  itemCount,
  conditions,
  dirty,
  saving,
  notice,
  onBack,
  onSave,
  onOpenPreview,
  onOpenConditionsList,
  settingsOpen = false,
  onOpenSettings,
}: FormToolbarProps) {
  return (
    <header className="flex min-h-14 shrink-0 flex-wrap items-center justify-between gap-3 border-b border-gray-200 bg-white px-4 py-2">
      {/* Left side: Back & Title */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onBack}
          className="flex items-center gap-1.5 rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-50 transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5 text-gray-500" />
          <span>Forms</span>
        </button>

        <div className="h-4 w-px bg-gray-200" />

        <div className="flex items-center gap-2">
          <h1 className="text-sm font-bold text-gray-900">Form Builder</h1>
          <span className="rounded-md bg-gray-100 px-2 py-0.5 font-mono text-xs font-semibold text-gray-700 border border-gray-200">
            {entityType}
          </span>
          <span className="rounded-md bg-gray-100 px-2 py-0.5 font-mono text-xs font-semibold text-gray-700 border border-gray-200" title="Auto-assigned form layout version">
            {versionLabel || 'v1'}
          </span>
          <span className="hidden text-xs text-gray-400 sm:inline">
            · {itemCount} item{itemCount === 1 ? '' : 's'}
          </span>
        </div>
      </div>

      {/* Right side: Actions & Status */}
      <div className="flex items-center gap-2">
        {/* Status / Notice */}
        {dirty && !notice && (
          <span className="hidden items-center gap-1.5 text-xs font-medium text-amber-600 sm:inline-flex">
            <span className="h-1.5 w-1.5 rounded-full bg-amber-500" /> Unsaved changes
          </span>
        )}
        {notice && (
          <span
            className={`hidden items-center gap-1 text-xs font-medium sm:inline-flex ${
              notice.kind === 'ok' ? 'text-emerald-600' : 'text-red-600'
            }`}
          >
            {notice.kind === 'ok' ? <CheckCircle2 className="h-3.5 w-3.5" /> : <X className="h-3.5 w-3.5" />}
            {notice.text}
          </span>
        )}

        {onOpenSettings && (
          <button
            type="button"
            onClick={onOpenSettings}
            aria-pressed={settingsOpen}
            title="Form builder configuration"
            className={`flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors ${
              settingsOpen
                ? 'border-blue-300 bg-blue-50 text-blue-700'
                : 'border-gray-200 bg-white text-gray-700 hover:border-gray-300 hover:bg-gray-50'
            }`}
          >
            <Settings2 className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Configuration</span>
          </button>
        )}

        {/* Central Conditions shortcut */}
        {onOpenConditionsList && (
          <button
            type="button"
            onClick={onOpenConditionsList}
            title="View Central Conditions for this entity type"
            className="flex items-center gap-1.5 rounded-md border border-gray-200 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-700 hover:border-gray-300 hover:bg-gray-50 transition-colors"
          >
            <ShieldCheck className="h-3.5 w-3.5 text-blue-700" />
            <span className="hidden md:inline">Conditions</span>
            <span className="rounded bg-gray-100 px-1 font-mono text-[10px] text-gray-600">
              {conditions.length}
            </span>
          </button>
        )}

        {/* Live Test & Preview Button */}
        <button
          type="button"
          onClick={onOpenPreview}
          title="Interactive form fill preview with live condition testing"
          className="flex items-center gap-1.5 rounded-md border border-gray-200 bg-white px-2.5 py-1.5 text-xs font-medium text-gray-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 transition-colors"
        >
          <Eye className="h-3.5 w-3.5 text-gray-500" />
          <span className="hidden sm:inline">Preview &amp; Test</span>
        </button>

        {/* Save Primary Button */}
        <button
          type="button"
          onClick={onSave}
          disabled={saving}
          className="flex items-center gap-1.5 rounded-md bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white shadow-xs hover:bg-blue-800 disabled:opacity-50 transition-colors"
        >
          {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
          <span>Save Form</span>
        </button>
      </div>
    </header>
  );
}
