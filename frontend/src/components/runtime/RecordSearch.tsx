import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Loader2, Search, X } from 'lucide-react';
import { api } from '../../api/client';
import { navigate, useHashRoute } from '../../lib/router';
import { recordTitle } from '../../lib/recordTitle';
import type { RecordMatch } from '../../types';

type Result = { typed: string; matches: RecordMatch[] } | { error: string };

/** Opens a record from the ID people read out, such as WO-1001, whatever its type. */
export function RecordSearch() {
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const box = useRef<HTMLFormElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const latest = useRef(0);
  const route = useHashRoute();
  const place = `${route.path}?${route.query}`;

  useEffect(() => {
    if (!result) return;
    const close = (event: MouseEvent) => {
      if (!box.current?.contains(event.target as Node)) setResult(null);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [result]);

  // An answer that arrives after the person typed on, or cleared the box, must not open anything
  const reset = (text: string) => {
    latest.current += 1;
    setTyped(text);
    setBusy(false);
    setResult(null);
  };

  // Text left behind on another list or record would look like a filter
  useEffect(() => reset(''), [place]);

  const open = (match: RecordMatch) => {
    reset('');
    navigate('/records', { type: match.entity_type, record: match.id });
  };

  const search = async (event: FormEvent) => {
    event.preventDefault();
    const text = typed.trim();
    if (!text) {
      input.current?.focus();
      return;
    }
    const request = (latest.current += 1);
    setBusy(true);
    setResult(null);
    try {
      const { matches } = await api.searchRecords(text);
      if (request !== latest.current) return;
      if (matches.length === 1) open(matches[0]);
      else setResult({ typed: text, matches });
    } catch (e) {
      if (request === latest.current) setResult({ error: e instanceof Error ? e.message : 'Please try again.' });
    } finally {
      if (request === latest.current) setBusy(false);
    }
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Escape') {
      setResult(null);
      input.current?.focus();
      return;
    }
    const step = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0;
    const rows = [...(box.current?.querySelectorAll<HTMLElement>('[data-match]') || [])];
    if (!step || rows.length === 0) return;
    event.preventDefault();
    const next = rows.indexOf(document.activeElement as HTMLElement) + step;
    if (next < 0) input.current?.focus();
    else rows[Math.min(next, rows.length - 1)].focus();
  };

  return (
    <form ref={box} role="search" onSubmit={(e) => void search(e)} onKeyDown={onKeyDown} className="relative w-full max-w-sm">
      <button
        type="submit"
        aria-label="Search"
        title="Search"
        className="absolute left-1 top-1/2 -translate-y-1/2 rounded p-1.5 text-gray-400 transition-colors hover:text-gray-700"
      >
        {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
      </button>
      <input
        ref={input}
        value={typed}
        onChange={(e) => reset(e.target.value)}
        maxLength={100}
        autoComplete="off"
        spellCheck={false}
        aria-label="Find a record by its ID"
        placeholder="Find by record ID, such as WO-1001"
        className="w-full rounded-lg border border-gray-200 bg-white py-1.5 pl-8 pr-8 text-xs text-gray-900 shadow-2xs placeholder:text-gray-400 focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
      />
      {typed && (
        <button
          type="button"
          aria-label="Clear search"
          onClick={() => {
            reset('');
            input.current?.focus();
          }}
          className="absolute right-1 top-1/2 -translate-y-1/2 rounded p-1.5 text-gray-400 transition-colors hover:text-gray-700"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      )}

      {result && (
        <div className="absolute left-0 right-0 top-full z-40 mt-1 overflow-hidden rounded-lg border border-gray-200 bg-white shadow-lg">
          {'error' in result ? (
            <p role="alert" className="px-3 py-2.5 text-xs text-red-600">The search did not work. {result.error}</p>
          ) : result.matches.length === 0 ? (
            <p role="status" className="px-3 py-2.5 text-xs text-gray-500">
              No record found for <span className="break-all font-medium text-gray-700">{result.typed}</span>.
            </p>
          ) : (
            <>
              <p role="status" className="border-b border-gray-100 px-3 py-2 text-[11px] text-gray-500">
                {result.matches.length} records have this number. Choose one.
              </p>
              <ul className="max-h-72 overflow-y-auto py-1">
                {result.matches.map((match) => (
                  <li key={match.id}>
                    <button
                      type="button"
                      data-match
                      onClick={() => open(match)}
                      className="flex w-full items-baseline gap-2.5 px-3 py-2 text-left text-xs transition-colors hover:bg-gray-50 focus:bg-gray-50 focus:outline-none"
                    >
                      <span className="shrink-0 font-mono font-semibold text-gray-900">{match.record_number}</span>
                      <span className="min-w-0 flex-1 truncate text-gray-700">{recordTitle(match) || 'Untitled'}</span>
                      <span className="shrink-0 text-[11px] text-gray-500">{match.type_name}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </form>
  );
}
