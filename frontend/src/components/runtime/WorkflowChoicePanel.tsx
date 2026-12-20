import { useMemo, useState } from 'react';
import { Loader2 } from 'lucide-react';
import type { ValidTransition } from '../../types';

interface WorkflowChoicePanelProps {
  kind: 'task' | 'manual';
  title: string;
  instructions?: string | null;
  options: ValidTransition[];
  canAct: boolean;
  alreadyDecided?: boolean;
  firingEvent: string | null;
  earlierMemos?: string[];
  onChoose: (transition: ValidTransition, memo: string) => void;
}

export function WorkflowChoicePanel({
  kind,
  title,
  instructions,
  options,
  canAct,
  alreadyDecided = false,
  firingEvent,
  earlierMemos = [],
  onChoose,
}: WorkflowChoicePanelProps) {
  const [memo, setMemo] = useState('');
  const visible = useMemo(
    () => options.filter((option) => option.permitted !== false),
    [options]
  );

  return (
    <div className="w-full rounded-xl border border-gray-200 bg-white p-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-gray-700">
          {kind === 'task' ? 'Complete Workflow Assignment' : 'Manual Input'}
        </h3>
        <span className="text-[10px] font-medium text-gray-400">{title}</span>
      </div>
      {instructions && (
        <p className="mt-2 text-xs text-gray-600">{instructions}</p>
      )}
      {alreadyDecided ? (
        <p className="mt-3 text-xs text-gray-500">
          Your decision is recorded. Waiting for the other assignees to complete this task.
        </p>
      ) : !canAct ? (
        <p className="mt-3 text-xs text-gray-500">
          {kind === 'task'
            ? 'This task is waiting for the assigned person to complete it.'
            : 'No permitted options are available from this step.'}
        </p>
      ) : visible.length === 0 ? (
        <p className="mt-3 text-xs text-gray-500">No permitted options are available from this step.</p>
      ) : (
        <div className="mt-3 flex flex-col gap-2">
          {visible.map((option) => {
            const label = option.button_label || option.label || option.event_type;
            const hint = option.instructions || option.description;
            const busy = firingEvent === option.event_type;
            return (
              <button
                key={option.event_type}
                type="button"
                disabled={Boolean(firingEvent)}
                onClick={() => onChoose(option, memo)}
                className="flex items-center justify-between gap-3 rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-left text-xs font-semibold text-gray-800 hover:border-gray-300 hover:bg-white disabled:opacity-50"
              >
                <span className="min-w-0">
                  <span className="block truncate">{label}</span>
                  {hint && <span className="mt-0.5 block truncate text-[11px] font-medium text-gray-500">{hint}</span>}
                </span>
                {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin text-gray-500" /> : (
                  <span className="font-mono text-[10px] font-medium text-gray-400">{option.event_type}</span>
                )}
              </button>
            );
          })}
          <label className="mt-1 flex flex-col gap-1">
            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400">Memo</span>
            <textarea
              value={memo}
              onChange={(e) => setMemo(e.target.value)}
              rows={2}
              placeholder="Optional memo for the workflow history"
              className="w-full resize-none rounded-md border border-gray-300 bg-white px-2 py-1 text-xs text-gray-800 placeholder:text-gray-400 focus:border-blue-500 focus:outline-none"
            />
          </label>
        </div>
      )}
      {earlierMemos.length > 0 && (
        <div className="mt-3 border-t border-gray-100 pt-2">
          <p className="text-[10px] font-bold uppercase tracking-wider text-gray-400">Earlier memos</p>
          <ul className="mt-1 flex flex-col gap-1">
            {earlierMemos.map((item, index) => (
              <li key={`${item}-${index}`} className="text-xs text-gray-600">{item}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
