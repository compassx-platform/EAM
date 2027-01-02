import { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { InfoTooltip } from '../people/InfoTooltip';
import type { RecordNumberSetting } from '../../types';

export interface RecordNumberDraft {
  prefix: string;
  next: string;
}

export function draftOf(setting: RecordNumberSetting): RecordNumberDraft {
  return { prefix: setting.prefix, next: String(setting.next_number) };
}

/** What a person can fix before saving. The server checks the rest, such as a prefix already in use. */
export function draftError(draft: RecordNumberDraft): string | null {
  if (!/^[A-Z]+(-[A-Z]+)*-?$/.test(draft.prefix.trim())) return 'Use letters and dashes in the prefix. For example, WO-.';
  if (!/^[1-9]\d{0,8}$/.test(draft.next.trim())) return 'Enter a whole number, 1 or more.';
  return null;
}

const inputClass = 'mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 font-mono text-xs text-gray-900 placeholder:font-sans placeholder:text-gray-400 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500';

/** The Record number part of the Details tab. `setting` is null while a new record type is being made. */
export function RecordNumberSettings({ setting, draft, onDraft, onTurnOn }: {
  setting: RecordNumberSetting | null;
  draft: RecordNumberDraft;
  onDraft: (draft: RecordNumberDraft) => void;
  onTurnOn: () => Promise<void>;
}) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);

  const off = setting !== null && !setting.enabled;
  const waiting = setting?.records_without_number ?? 0;
  const prefix = draft.prefix.trim();
  const suggested = setting === null && !prefix;
  const invalid = suggested && /^[1-9]\d{0,8}$/.test(draft.next.trim()) ? null : draftError(draft);
  const error = invalid || refused;
  const first = Number(draft.next);
  const label = (count: number) => (count === 1 ? '1 existing record' : `${count} existing records`);

  const change = (next: RecordNumberDraft) => {
    setRefused(null);
    onDraft(next);
  };

  const turnOn = async () => {
    setBusy(true);
    try {
      await onTurnOn();
    } catch (e) {
      setRefused(e instanceof Error ? e.message : 'Record numbers could not be turned on.');
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  };

  let summary = suggested ? 'The prefix is suggested from the name when you save.' : `The next new record will be ${prefix}${first}.`;
  if (waiting > 0) {
    const range = waiting === 1 ? `${prefix}${first}` : `${prefix}${first} to ${prefix}${first + waiting - 1}`;
    summary = `${label(waiting)} will become ${range}. The next new record will be ${prefix}${first + waiting}.`;
  }

  return (
    <div className="border-t border-gray-100 pt-4">
      <div className="flex items-center gap-1.5">
        <span className="text-[11px] font-semibold text-gray-700">Record number</span>
        <InfoTooltip text="A short ID that people can read out and search for, such as WO-1001. Once a record has its number, it never changes." />
        {setting && <span className="ml-auto text-[11px] text-gray-500">{setting.enabled ? 'On' : 'Off'}</span>}
      </div>

      <div className="mt-2 grid grid-cols-2 gap-3">
        <label className="text-[11px] text-gray-500">
          Prefix
          <input
            type="text"
            value={draft.prefix}
            maxLength={20}
            placeholder={setting ? 'WO-' : 'Suggested from the name'}
            onChange={(e) => change({ ...draft, prefix: e.target.value.toUpperCase() })}
            className={inputClass}
          />
        </label>
        <label className="text-[11px] text-gray-500">
          Next number
          <input
            type="text"
            inputMode="numeric"
            value={draft.next}
            onChange={(e) => change({ ...draft, next: e.target.value.replace(/\D/g, '') })}
            className={inputClass}
          />
        </label>
      </div>

      <p className={`mt-2 text-[11px] ${error ? 'text-red-600' : 'text-gray-500'}`} role={error ? 'alert' : undefined}>
        {error || summary}
      </p>

      {off && !confirming && (
        <button
          type="button"
          disabled={Boolean(error)}
          onClick={() => setConfirming(true)}
          className="mt-3 rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-xs font-semibold text-gray-700 shadow-2xs transition-colors hover:border-gray-300 hover:bg-gray-50 hover:text-gray-900 disabled:opacity-50"
        >
          Turn on record numbers
        </button>
      )}
      {off && confirming && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-xs text-gray-700">Numbers can&rsquo;t be changed or removed later.</span>
          <button
            type="button"
            disabled={busy || Boolean(error)}
            onClick={() => void turnOn()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white shadow-2xs transition-colors hover:bg-blue-700 disabled:opacity-50"
          >
            {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Turn on
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => setConfirming(false)}
            className="rounded-lg px-3 py-1.5 text-xs font-semibold text-gray-600 transition-colors hover:bg-gray-100"
          >
            Cancel
          </button>
        </div>
      )}
    </div>
  );
}
