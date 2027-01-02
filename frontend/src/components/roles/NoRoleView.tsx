import React, { useCallback, useEffect, useState, useSyncExternalStore } from 'react';
import { ArrowLeft, Loader2, RefreshCw, Search } from 'lucide-react';
import { api } from '../../api/client';
import type { PeopleWithoutRole } from '../../types';
import { getCompassxSession, subscribeCompassxUser } from '../../lib/compassxSession';
import { navigate } from '../../lib/router';
import { InfoTooltip } from '../people/InfoTooltip';
import { ChangeRolesDialog, type RoleCandidate } from './ChangeRolesDialog';
import { PersonLine, countPeople } from './RolePeople';

/** The page's own address. Role ids are in capitals, so no role can have it. */
export const NO_ROLE_ID = 'no-role';
const PAGE = 100;

/** True once the portal has said who is signed in, which is a moment after the page opens. */
export const useInsideCompassx = () =>
  useSyncExternalStore(subscribeCompassxUser, () => getCompassxSession() !== null);

/** Active people who are in no role. Nobody keeps this list: giving someone a role takes them off it. */
export const NoRoleView: React.FC<{ onBack: () => void }> = ({ onBack }) => {
  const [search, setSearch] = useState('');
  const [data, setData] = useState<PeopleWithoutRole | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const [reloads, setReloads] = useState(0);
  const insideCompassx = useInsideCompassx();
  const [changing, setChanging] = useState<{ person: RoleCandidate; beside: DOMRect } | null>(null);

  useEffect(() => {
    let outdated = false;
    setLoading(true);
    const timer = setTimeout(() => {
      api
        .listPeopleWithoutRole({ search: search.trim() || undefined, limit })
        .then((res) => {
          if (outdated) return;
          setData(res);
          setError(null);
        })
        .catch((err: Error) => !outdated && setError(err.message || 'This list could not be loaded.'))
        .finally(() => !outdated && setLoading(false));
    }, 150);
    return () => {
      outdated = true;
      clearTimeout(timer);
    };
  }, [search, limit, reloads, insideCompassx]);

  const reload = useCallback(() => setReloads((n) => n + 1), []);

  const giveRole = (person: RoleCandidate) => (
    <button
      type="button"
      onClick={(e) => setChanging({ person, beside: e.currentTarget.getBoundingClientRect() })}
      className="rounded-md border border-gray-200 bg-white px-2.5 py-1 text-[11px] font-medium text-gray-700 hover:bg-gray-50"
    >
      Give a role
    </button>
  );

  const people = data?.items || [];
  const workspaceUsers = data?.workspace_users || [];
  const nobody = data && people.length === 0 && workspaceUsers.length === 0;

  return (
    <div className="flex h-full w-full flex-col min-h-0 overflow-hidden bg-white">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-gray-200 bg-white px-6 py-3.5 shrink-0">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            title="Back to roles"
            className="rounded-lg border border-gray-200 bg-white p-2 text-gray-500 hover:bg-gray-50 hover:text-gray-900 transition-colors shadow-2xs"
          >
            <ArrowLeft className="h-4 w-4" />
          </button>
          <div>
            <div className="flex items-center gap-1.5">
              <h1 className="text-base font-bold text-gray-900 tracking-tight">No role</h1>
              <InfoTooltip text="Active people who are in no role. Someone leaves this list as soon as you give them a role. Members of a group count as having a role when a Person Group role uses that group." />
            </div>
            <p className="text-xs text-gray-500 mt-0.5">
              {data ? `${countPeople(data.total + workspaceUsers.length)} without a role` : 'People without a role'}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={reload}
          disabled={loading}
          title="Refresh list"
          className="rounded-lg border border-gray-200 bg-white p-2 text-gray-500 hover:bg-gray-50 hover:text-gray-800 transition-colors shadow-2xs"
        >
          <RefreshCw className={`h-4 w-4 ${loading && data ? 'animate-spin text-gray-700' : ''}`} />
        </button>
      </div>

      <div className="border-b border-gray-200/80 px-6 py-2.5 shrink-0">
        <div className="relative max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setLimit(PAGE);
            }}
            placeholder="Search by name, ID, or email"
            className="w-full rounded-lg border border-gray-200 bg-white pl-9 pr-3 py-1.5 text-xs text-gray-900 placeholder:text-gray-400 focus:border-gray-400 focus:outline-none focus:ring-1 focus:ring-gray-400"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-4 min-h-0">
        <div className="mx-auto max-w-3xl space-y-6">
          {error && <p className="text-xs text-red-600">{error}</p>}
          {!data && loading && (
            <div className="flex h-40 items-center justify-center">
              <Loader2 className="h-6 w-6 animate-spin text-gray-400" />
            </div>
          )}
          {nobody && (
            <p className="rounded-xl border border-dashed border-gray-200 p-10 text-center text-xs text-gray-500">
              {search.trim() ? 'Nobody without a role matches.' : 'Everyone has a role.'}
            </p>
          )}

          {people.length > 0 && (
            <ul className="divide-y divide-gray-100">
              {people.map((person) => (
                <PersonLine
                  key={person.person_id}
                  person={person}
                  onOpen={() => navigate(`/people/${encodeURIComponent(person.person_id)}`, { from: `/people/roles/${NO_ROLE_ID}` })}
                >
                  {giveRole({ person_id: person.person_id, display_name: person.display_name })}
                </PersonLine>
              ))}
            </ul>
          )}
          {data && data.total > people.length && (
            <button
              type="button"
              onClick={() => setLimit((n) => Math.min(n + PAGE, 500))}
              disabled={loading || limit >= 500}
              className="w-full rounded-md py-2 text-xs font-medium text-gray-600 hover:bg-gray-50 disabled:text-gray-400"
            >
              {limit >= 500 ? `Showing ${people.length} of ${data.total}. Search to find others.` : `Show more (${people.length} of ${data.total})`}
            </button>
          )}

          {(workspaceUsers.length > 0 || data?.workspace_error) && (
            <div>
              <div className="flex items-center gap-1.5 border-t border-gray-100 pt-4">
                <h2 className="text-xs font-bold uppercase tracking-wider text-gray-700">
                  In CompassX, not in People yet{data?.workspace_error ? '' : ` (${workspaceUsers.length})`}
                </h2>
                <InfoTooltip text="These users can open this workspace in CompassX but have no record in People. Giving one of them a role adds them to People." />
              </div>
              {data?.workspace_error && (
                <p className="mt-2 text-[11px] text-amber-800">
                  {data.workspace_error.status === 401
                    ? 'Your CompassX login has ended, so CompassX users are not shown. Reload the page.'
                    : 'CompassX did not answer, so its users are not shown. Refresh the list to try again.'}
                </p>
              )}
              <ul className="divide-y divide-gray-100">
                {workspaceUsers.map((user) => (
                  <li key={user.email} className="flex items-center gap-3 py-2.5" data-email={user.email}>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-semibold text-gray-900">{user.display_name}</div>
                      <div className="truncate text-[11px] text-gray-400">{user.email}</div>
                    </div>
                    {giveRole({ email: user.email, display_name: user.display_name })}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>

      {changing && (
        <ChangeRolesDialog
          person={changing.person}
          beside={changing.beside}
          onClose={() => setChanging(null)}
          onSaved={reload}
        />
      )}
    </div>
  );
};
