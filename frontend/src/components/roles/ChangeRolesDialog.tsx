import React, { useEffect, useMemo, useState } from 'react';
import { Loader2, Search } from 'lucide-react';
import { api } from '../../api/client';
import type { PersonRoles, WorkflowRole } from '../../types';
import { navigate } from '../../lib/router';
import { AnchoredDialog } from '../people/AnchoredDialog';

/** Someone in People, or a CompassX workspace user who is not in People yet and is known by email only. */
export interface RoleCandidate {
  person_id?: string;
  email?: string;
  display_name: string;
  inactive?: boolean;
}

interface ChangeRolesDialogProps {
  person: RoleCandidate;
  beside: DOMRect;
  onClose: () => void;
  onSaved: () => void;
}

const SHOW_SEARCH_FROM = 8;

/** One tick box for each People role. Only the boxes that changed are saved. */
export const ChangeRolesDialog: React.FC<ChangeRolesDialogProps> = ({ person, beside, onClose, onSaved }) => {
  const [roles, setRoles] = useState<WorkflowRole[]>([]);
  const [current, setCurrent] = useState<PersonRoles | null>(null);
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let closed = false;
    Promise.all([
      api.listRoles(undefined, 'PERSON'),
      person.person_id ? api.getPersonRoles(person.person_id) : Promise.resolve(null),
    ])
      .then(([allRoles, held]) => {
        if (closed) return;
        setRoles([...allRoles.items].sort((a, b) => a.name.localeCompare(b.name)));
        setCurrent(held);
        setTicked(new Set(held?.role_ids || []));
      })
      .catch((err: Error) => !closed && setError(err.message || 'The roles could not be loaded.'))
      .finally(() => !closed && setLoading(false));
    return () => {
      closed = true;
    };
  }, [person.person_id]);

  const held = useMemo(() => new Set(current?.role_ids || []), [current]);
  const add = [...ticked].filter((id) => !held.has(id));
  const remove = [...held].filter((id) => !ticked.has(id));
  const emptied = roles.filter((role) => remove.includes(role.id) && role.people_count === 1);

  const term = search.trim().toLowerCase();
  const shown = roles.filter((role) => `${role.name} ${role.id}`.toLowerCase().includes(term));

  const toggle = (roleId: string) => {
    setTicked((before) => {
      const next = new Set(before);
      if (!next.delete(roleId)) next.add(roleId);
      return next;
    });
  };

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      if (person.person_id) await api.changePersonRoles(person.person_id, { add, remove });
      else await api.addWorkspacePerson(person.email || '', add);
      onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The roles could not be saved.');
      setSaving(false);
    }
  };

  return (
    <AnchoredDialog
      isOpen
      onClose={onClose}
      title={`Roles of ${person.display_name}`}
      info={
        person.person_id
          ? 'A person can have several roles. Each role gives them its tasks from now on.'
          : 'This person can open the workspace in CompassX but is not in People yet. Giving them a role adds them to People.'
      }
      beside={beside}
    >
      {loading ? (
        <div className="flex h-24 items-center justify-center">
          <Loader2 className="h-4 w-4 animate-spin text-gray-400" />
        </div>
      ) : roles.length === 0 ? (
        <div className="space-y-2 py-4 text-center text-xs text-gray-500">
          <p>{error || 'There is no People role yet.'}</p>
          {!error && (
            <button
              type="button"
              onClick={() => navigate('/people/roles/new')}
              className="font-semibold text-blue-700 hover:underline"
            >
              Create a role
            </button>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {roles.length >= SHOW_SEARCH_FROM && (
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-gray-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Find a role"
                className="w-full rounded-md border border-gray-200 bg-white py-1.5 pl-8 pr-2.5 text-xs text-gray-900 placeholder:text-gray-400 focus:border-blue-600 focus:outline-none"
              />
            </div>
          )}

          <ul className="max-h-56 divide-y divide-gray-100 overflow-y-auto">
            {shown.map((role) => (
              <li key={role.id}>
                <label className="flex cursor-pointer items-center gap-2.5 px-1 py-2 hover:bg-gray-50">
                  <input
                    type="checkbox"
                    checked={ticked.has(role.id)}
                    disabled={person.inactive && !held.has(role.id)}
                    onChange={() => toggle(role.id)}
                    className="h-3.5 w-3.5 rounded border-gray-300"
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-xs font-medium text-gray-800">{role.name}</span>
                    <span className="block truncate font-mono text-[10px] text-gray-400">{role.id}</span>
                  </span>
                </label>
              </li>
            ))}
            {shown.length === 0 && <li className="py-4 text-center text-xs text-gray-400">No role matches.</li>}
          </ul>

          {person.inactive && (
            <p className="text-[11px] text-gray-500">{person.display_name} is inactive, so roles can only be removed.</p>
          )}
          {(current?.group_roles || []).map((role) => (
            <p key={role.id} className="text-[11px] text-gray-500">
              Also in {role.name}, through the group {role.group_name}.
            </p>
          ))}
          {emptied.map((role) => (
            <p key={role.id} className="rounded-md border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] text-amber-800">
              Nobody will be left in {role.name}. New tasks for this role can be completed by anyone.
            </p>
          ))}
          {error && <p className="text-xs text-red-600">{error}</p>}

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-gray-200 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-50"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={save}
              disabled={saving || add.length + remove.length === 0}
              className="flex items-center gap-1.5 rounded-md bg-gray-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-black disabled:opacity-50"
            >
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              <span>Save roles</span>
            </button>
          </div>
        </div>
      )}
    </AnchoredDialog>
  );
};
