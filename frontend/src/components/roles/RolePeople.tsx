import React, { useEffect, useState } from 'react';
import { History, Loader2, Minus, MoreVertical, Plus, Search, Users2 } from 'lucide-react';
import { api } from '../../api/client';
import type { RoleHistoryEntry, RolePerson } from '../../types';
import { navigate } from '../../lib/router';
import { AnchoredDialog } from '../people/AnchoredDialog';
import { InfoTooltip } from '../people/InfoTooltip';
import { ChangeRolesDialog } from './ChangeRolesDialog';

const SHOW_SEARCH_FROM = 6;
const PICKER_PAGE = 100;
const ICON_BUTTON = 'rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors';

export const countPeople = (count: number) => `${count} ${count === 1 ? 'person' : 'people'}`;

const byName = (a: RolePerson, b: RolePerson) =>
  a.display_name.localeCompare(b.display_name) || a.person_id.localeCompare(b.person_id);

/** One line for a person: name, id, and email, with room for icons at the end. */
export const PersonLine: React.FC<{ person: RolePerson; onOpen?: () => void; children?: React.ReactNode }> = ({
  person,
  onOpen,
  children,
}) => (
  <li className="flex items-center gap-3 py-2.5" data-person={person.person_id}>
    <div className="min-w-0 flex-1">
      <div className="flex items-center gap-1.5">
        {onOpen && person.status !== 'MISSING' ? (
          <button
            type="button"
            onClick={onOpen}
            title="Open this person"
            className="truncate text-xs font-semibold text-gray-900 hover:text-blue-700"
          >
            {person.display_name}
          </button>
        ) : (
          <span className="truncate text-xs font-semibold text-gray-900">{person.display_name}</span>
        )}
        {person.status !== 'ACTIVE' && (
          <span className="shrink-0 rounded border border-gray-200 bg-gray-50 px-1.5 text-[10px] font-medium text-gray-500">
            {person.status === 'INACTIVE' ? 'Inactive' : 'Not in People'}
          </span>
        )}
      </div>
      <div className="truncate text-[11px] text-gray-400">
        <span className="font-mono">{person.person_id}</span>
        {person.primary_email ? ` · ${person.primary_email}` : ''}
      </div>
    </div>
    {children && <div className="flex shrink-0 items-center gap-1">{children}</div>}
  </li>
);

interface RolePeopleProps {
  /** Empty until the role is saved as a People role. Until then, changes wait on the page. */
  roleId?: string;
  roleName: string;
  people: RolePerson[];
  onChange: (people: RolePerson[]) => void;
}

type OpenDialog =
  | { kind: 'add' | 'history'; beside: DOMRect }
  | { kind: 'remove' | 'roles'; beside: DOMRect; person: RolePerson };

/** Everyone in a People role. On a saved role each change is saved at once. */
export const RolePeople: React.FC<RolePeopleProps> = ({ roleId, roleName, people, onChange }) => {
  const [search, setSearch] = useState('');
  const [dialog, setDialog] = useState<OpenDialog | null>(null);
  const [error, setError] = useState<string | null>(null);
  const close = () => setDialog(null);

  const term = search.trim().toLowerCase();
  const shown = people.filter((person) =>
    `${person.display_name} ${person.person_id} ${person.primary_email || ''}`.toLowerCase().includes(term)
  );

  const addPeople = async (picked: RolePerson[]) => {
    if (roleId) onChange((await api.addRolePeople(roleId, picked.map((person) => person.person_id))).items);
    else onChange([...people, ...picked].sort(byName));
  };

  const removePerson = async (person: RolePerson) => {
    if (roleId) onChange((await api.removeRolePerson(roleId, person.person_id)).items);
    else onChange(people.filter((row) => row.person_id !== person.person_id));
  };

  const refresh = async () => {
    if (!roleId) return;
    try {
      onChange((await api.getRolePeople(roleId)).items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The people in this role could not be loaded.');
    }
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5">
          <Users2 className="h-4 w-4 text-gray-700" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-gray-700">
            People in this role ({people.length})
          </h2>
          <InfoTooltip text="Each active person here gets the role's tasks, and the first to finish completes them. Someone who is away is replaced by their delegate." />
        </div>
        <div className="flex items-center gap-1">
          {roleId && (
            <button
              type="button"
              title="History"
              onClick={(e) => setDialog({ kind: 'history', beside: e.currentTarget.getBoundingClientRect() })}
              className={ICON_BUTTON}
            >
              <History className="h-3.5 w-3.5" />
            </button>
          )}
          <button
            type="button"
            title="Add people"
            onClick={(e) => setDialog({ kind: 'add', beside: e.currentTarget.getBoundingClientRect() })}
            className={ICON_BUTTON}
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {people.length >= SHOW_SEARCH_FROM && (
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-gray-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Find someone in this role"
            className="w-full rounded-lg border border-gray-200 bg-white py-1.5 pl-8 pr-3 text-xs text-gray-900 placeholder:text-gray-400 focus:border-gray-500 focus:outline-none"
          />
        </div>
      )}

      {error && <p className="text-xs text-red-600">{error}</p>}

      {people.length === 0 ? (
        <p className="rounded-lg border border-dashed border-gray-200 p-5 text-center text-xs text-gray-400">
          Nobody is in this role yet. Until someone is, anyone can complete its tasks.
        </p>
      ) : (
        <ul className="divide-y divide-gray-100">
          {shown.map((person) => (
            <PersonLine
              key={person.person_id}
              person={person}
              onOpen={
                roleId
                  ? () => navigate(`/people/${encodeURIComponent(person.person_id)}`, { from: `/people/roles/${encodeURIComponent(roleId)}` })
                  : undefined
              }
            >
              {roleId && person.status !== 'MISSING' && (
                <button
                  type="button"
                  title="Change roles"
                  onClick={(e) => setDialog({ kind: 'roles', person, beside: e.currentTarget.getBoundingClientRect() })}
                  className={ICON_BUTTON}
                >
                  <MoreVertical className="h-3.5 w-3.5" />
                </button>
              )}
              <button
                type="button"
                title="Remove from role"
                onClick={(e) =>
                  roleId
                    ? setDialog({ kind: 'remove', person, beside: e.currentTarget.getBoundingClientRect() })
                    : removePerson(person)
                }
                className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600 transition-colors"
              >
                <Minus className="h-3.5 w-3.5" />
              </button>
            </PersonLine>
          ))}
          {shown.length === 0 && <li className="py-4 text-center text-xs text-gray-400">Nobody in this role matches.</li>}
        </ul>
      )}

      {dialog?.kind === 'add' && (
        <AnchoredDialog
          isOpen
          onClose={close}
          title="Add people"
          info='When a workflow step moves on "When all assignments are accepted", every person in this role must accept it.'
          beside={dialog.beside}
        >
          <PeoplePicker
            inRole={new Set(people.map((person) => person.person_id))}
            onAdd={async (picked) => {
              await addPeople(picked);
              close();
            }}
          />
        </AnchoredDialog>
      )}

      {dialog?.kind === 'remove' && (
        <AnchoredDialog isOpen onClose={close} title="Remove from role" beside={dialog.beside}>
          <ConfirmRemove
            person={dialog.person}
            roleName={roleName}
            left={people.filter((row) => row.person_id !== dialog.person.person_id)}
            onCancel={close}
            onConfirm={async () => {
              await removePerson(dialog.person);
              close();
            }}
          />
        </AnchoredDialog>
      )}

      {dialog?.kind === 'history' && roleId && (
        <AnchoredDialog isOpen onClose={close} title="History" beside={dialog.beside}>
          <RoleHistory roleId={roleId} />
        </AnchoredDialog>
      )}

      {dialog?.kind === 'roles' && (
        <ChangeRolesDialog
          person={{
            person_id: dialog.person.person_id,
            display_name: dialog.person.display_name,
            inactive: dialog.person.status !== 'ACTIVE',
          }}
          beside={dialog.beside}
          onClose={close}
          onSaved={refresh}
        />
      )}
    </div>
  );
};

/** Finds active people and ticks one or more. Ticked people stay in view while the search changes. */
const PeoplePicker: React.FC<{ inRole: Set<string>; onAdd: (people: RolePerson[]) => Promise<void> }> = ({
  inRole,
  onAdd,
}) => {
  const [search, setSearch] = useState('');
  const [found, setFound] = useState<RolePerson[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [picked, setPicked] = useState<Map<string, RolePerson>>(new Map());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let outdated = false;
    setLoading(true);
    const timer = setTimeout(() => {
      api
        .listPersons({ status: 'ACTIVE', search: search.trim() || undefined, limit: PICKER_PAGE })
        .then((res) => {
          if (outdated) return;
          setFound(res.items);
          setTotal(res.total);
          setError(null);
        })
        .catch((err: Error) => !outdated && setError(err.message || 'People could not be loaded.'))
        .finally(() => !outdated && setLoading(false));
    }, 200);
    return () => {
      outdated = true;
      clearTimeout(timer);
    };
  }, [search]);

  const free = found.filter((person) => !inRole.has(person.person_id));
  const rows = [...picked.values()].filter((person) => !free.some((row) => row.person_id === person.person_id)).concat(free);
  const more = total > found.length;

  const toggle = (person: RolePerson) => {
    setPicked((before) => {
      const next = new Map(before);
      if (!next.delete(person.person_id)) next.set(person.person_id, person);
      return next;
    });
  };

  const add = async () => {
    setSaving(true);
    setError(null);
    try {
      await onAdd([...picked.values()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'These people could not be added.');
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-gray-400" />
        <input
          type="text"
          autoFocus
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by name, ID, or email"
          className="w-full rounded-md border border-gray-200 bg-white py-1.5 pl-8 pr-2.5 text-xs text-gray-900 placeholder:text-gray-400 focus:border-blue-600 focus:outline-none"
        />
      </div>

      <ul className="max-h-60 min-h-[5rem] divide-y divide-gray-100 overflow-y-auto">
        {rows.map((person) => (
          <li key={person.person_id}>
            <label className="flex cursor-pointer items-center gap-2.5 px-1 py-2 hover:bg-gray-50">
              <input
                type="checkbox"
                checked={picked.has(person.person_id)}
                onChange={() => toggle(person)}
                className="h-3.5 w-3.5 rounded border-gray-300"
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs font-medium text-gray-800">{person.display_name}</span>
                <span className="block truncate text-[10px] text-gray-400">
                  <span className="font-mono">{person.person_id}</span>
                  {person.primary_email ? ` · ${person.primary_email}` : ''}
                </span>
              </span>
            </label>
          </li>
        ))}
        {rows.length === 0 && (
          <li className="py-5 text-center text-xs text-gray-400">
            {loading ? (
              <Loader2 className="mx-auto h-4 w-4 animate-spin" />
            ) : search.trim() && found.length === 0 ? (
              'No active person matches.'
            ) : more ? (
              'Everyone found so far is in this role already. Search to find others.'
            ) : (
              'Every active person found is in this role already.'
            )}
          </li>
        )}
      </ul>

      {more && rows.length > 0 && (
        <p className="text-[11px] text-gray-400">
          Showing the first {found.length} of {total} active people. Search to find others.
        </p>
      )}
      {error && <p className="text-xs text-red-600">{error}</p>}

      <div className="flex justify-end">
        <button
          type="button"
          onClick={add}
          disabled={saving || picked.size === 0}
          className="flex items-center gap-1.5 rounded-md bg-gray-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-black disabled:opacity-50"
        >
          {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>{picked.size ? `Add ${countPeople(picked.size)}` : 'Add people'}</span>
        </button>
      </div>
    </div>
  );
};

const ConfirmRemove: React.FC<{
  person: RolePerson;
  roleName: string;
  left: RolePerson[];
  onCancel: () => void;
  onConfirm: () => Promise<void>;
}> = ({ person, roleName, left, onCancel, onConfirm }) => {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const name = person.display_name;
  const tasks = person.open_tasks || 0;
  const onlyInactiveLeft = left.length > 0 && person.status === 'ACTIVE' && !left.some((row) => row.status === 'ACTIVE');

  const confirm = async () => {
    setSaving(true);
    setError(null);
    try {
      await onConfirm();
    } catch (err) {
      setError(err instanceof Error ? err.message : `${name} could not be removed.`);
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3 text-xs text-gray-700">
      <p>
        Remove <span className="font-semibold text-gray-900">{name}</span> from{' '}
        <span className="font-semibold text-gray-900">{roleName}</span>?{' '}
        {person.status !== 'MISSING' && `${name} stays in People.`}
        {tasks > 0 && ` ${tasks === 1 ? '1 open task from this role stays' : `${tasks} open tasks from this role stay`} with ${name}.`}
      </p>
      {(left.length === 0 || onlyInactiveLeft) && (
        <p className="rounded-md border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] text-amber-800">
          {left.length === 0
            ? 'Nobody will be left. New tasks for this role can be completed by anyone.'
            : 'Only inactive people will be left. New tasks for this role will go to them.'}
        </p>
      )}
      {error && <p className="text-red-600">{error}</p>}
      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded-md border border-gray-200 bg-white px-3 py-1.5 font-medium text-gray-700 hover:bg-gray-50"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={confirm}
          disabled={saving}
          className="flex items-center gap-1.5 rounded-md border border-red-200 bg-white px-3 py-1.5 font-semibold text-red-600 hover:bg-red-50 disabled:opacity-50"
        >
          {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>Remove</span>
        </button>
      </div>
    </div>
  );
};

/** Who joined and left, newest first, a page at a time. */
const RoleHistory: React.FC<{ roleId: string }> = ({ roleId }) => {
  const [rows, setRows] = useState<RoleHistoryEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async (offset: number) => {
    setLoading(true);
    try {
      const res = await api.getRoleHistory(roleId, offset);
      setRows((before) => (offset ? [...before, ...res.items] : res.items));
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The history could not be loaded.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(0);
  }, [roleId]);

  return (
    <div className="space-y-2">
      {error && <p className="text-xs text-red-600">{error}</p>}
      {!loading && !error && rows.length === 0 && (
        <p className="py-4 text-center text-xs text-gray-400">Nobody has been added or removed yet.</p>
      )}
      <ul className="divide-y divide-gray-100">
        {rows.map((row) => (
          <li key={row.id} className="py-2 text-xs">
            <p className="text-gray-700">
              <span className="font-semibold text-gray-900">{row.person_name}</span>{' '}
              {row.action === 'ADDED' ? 'was added' : 'was removed'}
            </p>
            <p className="text-[11px] text-gray-400">
              {new Date(row.changed_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })} · {row.changed_by}
            </p>
          </li>
        ))}
      </ul>
      {loading && <Loader2 className="mx-auto h-4 w-4 animate-spin text-gray-400" />}
      {!loading && rows.length < total && (
        <button
          type="button"
          onClick={() => load(rows.length)}
          className="w-full rounded-md py-1.5 text-xs font-medium text-gray-600 hover:bg-gray-50"
        >
          Show older
        </button>
      )}
    </div>
  );
};
