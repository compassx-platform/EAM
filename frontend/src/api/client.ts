import type {
  Workflow,
  WorkflowDefinition,
  ConditionDefinition,
  ConditionGroup,
  ConditionVersion,
  ConditionTypeInfo,
  ConditionTraceItem,
  ValidationResult,
  EntityField,
  EntityRecord,
  RecordMatch,
  EntityEvent,
  ValidTransition,
  EntityForm,
  ReportLayout,
  FailureNode,
  ApplicableFailureClass,
  ReportBlock,
  EntityFormItem,
  FormTab,
  FormVersion,
  OptionListSummary,
  ListDefinition,
  ResolvedList,
  ListKind,
  ChecklistItem,
  ListUsage,
  EntityTypeDefinition,
  EntityTypeVersion,
  EntityFieldInput,
  Person,
  PersonGroup,
  PersonGroupMember,
  PersonAvailability,
  PersonAudit,
  PersonRelated,
  WorkflowRole,
  RoleResolutionResult,
  RolePeople,
  RoleHistoryEntry,
  PeopleWithoutRole,
  PersonRoles,
  TaskAssignment,
  InAppNotification,
  WorkflowTemplateManifest,
  WorkflowBundle,
  WorkflowImportPayload,
  WorkflowImportResult,
  Escalation,
  EscalationLog,
  EntityLifecycleStatus,
  CompanySet,
  CompanyMaster,
  Organization,
  AutonumberSequence,
  RecordNumberSetting,
  Site,
  CompanyOrg,
  CompanyContact,
  Location,
  Asset,
  DrilldownSite,
  AssetAttribute,
  Classification,
  ClassificationTreeNode,
  ClassSpec,
  SpecValueItem,
  InstanceSpecificationResponse,
  AttributeInstancesSearchResult,
  Meter,
  MeterGroup,
  MeterInGroup,
  AssetMeter,
  LocationMeter,
  MeterReading,
  MeasurePoint,
  MeterReadingResponse,
  Hazard,
  Precaution,
  TagOut,
  SafetyPlan,
  AppliedSafety,
} from '../types';


import { compassxRequestHeaders, getCompassxSession, renewCompassxSession } from '../lib/compassxSession';

const API_BASE = '/api';

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...compassxRequestHeaders(),
      ...(options.headers || {}),
    },
    ...options,
  });

  if (!res.ok) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      /* non-JSON error body */
    }
    const detail =
      body && typeof body === 'object' && 'detail' in body ? (body as { detail: unknown }).detail : body;
    let message: string;
    if (typeof detail === 'string') {
      message = detail;
    } else if (
      detail &&
      typeof detail === 'object' &&
      'errors' in detail &&
      Array.isArray((detail as { errors: unknown }).errors) &&
      (detail as { errors: unknown[] }).errors.length > 0
    ) {
      const errList = (detail as { errors: string[] }).errors.join('; ');
      const prefix = 'message' in detail ? String((detail as { message: unknown }).message) : 'Validation failed';
      message = `${prefix}: ${errList}`;
    } else if (detail && typeof detail === 'object' && 'message' in detail) {
      message = String((detail as { message: unknown }).message);
    } else {
      message = JSON.stringify(detail || res.statusText);
    }
    const err = new Error(message) as Error & { status?: number; body?: unknown };
    err.status = res.status;
    err.body = detail ?? body;
    throw err;
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/**
 * For a change that is saved with the name of whoever makes it. A page can stay open longer than its
 * CompassX token lasts. Then this gets a new token and tries once more. A refused change saves nothing.
 */
async function requestAsUser<T>(path: string, options: RequestInit = {}): Promise<T> {
  const used = getCompassxSession()?.accessToken;
  try {
    return await request<T>(path, options);
  } catch (error) {
    if (!used || (error as { status?: number }).status !== 401) throw error;
    if (await renewCompassxSession(used)) return request<T>(path, options);
    throw new Error('Your CompassX login has ended. Reload the page and try again.');
  }
}

export const api = {
  listDirectoryUsers(): Promise<Array<{
    id: string;
    email: string;
    display_name: string;
    person_id?: string | null;
    active: boolean;
    roles: string[];
  }>> {
    return request('/auth/users');
  },

  getCurrentUser(): Promise<{
    id?: string;
    email?: string | null;
    actor_id: string;
    display_name: string;
    person_id?: string | null;
    groups?: string[];
    roles: string[];
    active: boolean;
  }> {
    return request('/auth/me');
  },

  listWorkflows(entityType?: string): Promise<Workflow[]> {
    const q = entityType ? `?entity_type=${encodeURIComponent(entityType)}` : '';
    return request<Workflow[]>(`/workflows${q}`);
  },

  getWorkflowHistory(entityType: string): Promise<Workflow[]> {
    return request<Workflow[]>(`/workflows/entity/${encodeURIComponent(entityType)}/history`);
  },

  getWorkflow(id: string): Promise<Workflow> {
    return request<Workflow>(`/workflows/${encodeURIComponent(id)}`);
  },

  saveDraft(input: {
    id?: string;
    entity_type: string;
    version_label: string;
    definition: WorkflowDefinition;
  }): Promise<Workflow> {
    return request<Workflow>('/workflows/draft', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  validateWorkflow(id: string): Promise<ValidationResult> {
    return request<ValidationResult>(`/workflows/${encodeURIComponent(id)}/validate`, {
      method: 'POST',
    });
  },

  publishWorkflow(id: string): Promise<{ published: boolean; workflow: Workflow; warnings: string[] }> {
    return request(`/workflows/${encodeURIComponent(id)}/publish`, { method: 'POST' });
  },

  deprecateWorkflow(id: string): Promise<Workflow> {
    return request<Workflow>(`/workflows/${encodeURIComponent(id)}/deprecate`, { method: 'POST' });
  },

  deleteWorkflow(id: string): Promise<{ deleted: boolean; id: string }> {
    return request(`/workflows/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },

  listWorkflowTemplates(): Promise<WorkflowTemplateManifest[]> {
    return request<WorkflowTemplateManifest[]>('/workflows/templates');
  },

  getWorkflowTemplate(templateId: string): Promise<WorkflowBundle> {
    return request<WorkflowBundle>(`/workflows/templates/${encodeURIComponent(templateId)}`);
  },

  exportWorkflow(id: string): Promise<WorkflowBundle> {
    return request<WorkflowBundle>(`/workflows/${encodeURIComponent(id)}/export`);
  },

  importWorkflow(payload: WorkflowImportPayload): Promise<WorkflowImportResult> {
    return request<WorkflowImportResult>('/workflows/import', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  listConditions(entityType?: string): Promise<ConditionDefinition[]> {
    const q = entityType ? `?entity_type=${encodeURIComponent(entityType)}` : '';
    return request<ConditionDefinition[]>(`/conditions${q}`);
  },

  getCondition(id: string): Promise<ConditionDefinition> {
    return request<ConditionDefinition>(`/conditions/${encodeURIComponent(id)}`);
  },

  createCondition(input: {
    id?: string;
    entity_type: string;
    label: string;
    description?: string;
    type?: 'structured' | 'script';
    definition: ConditionGroup;
    failure_policy?: 'block' | 'allow';
  }): Promise<ConditionDefinition> {
    return request<ConditionDefinition>('/conditions', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  listConditionTypes(): Promise<ConditionTypeInfo> {
    return request<ConditionTypeInfo>('/conditions/types');
  },

  listConditionVersions(id: string): Promise<ConditionVersion[]> {
    return request<ConditionVersion[]>(`/conditions/${encodeURIComponent(id)}/versions`);
  },

  getConditionUsage(id: string): Promise<{
    workflows: Array<{ id: string; version_label: string; status: string; references: string[] }>;
    forms: Array<{ entity_type: string; references: string[] }>;
    referenced: boolean;
  }> {
    return request(`/conditions/${encodeURIComponent(id)}/used-by`);
  },

  evaluateCondition(
    id: string,
    input: { custom_fields: Record<string, unknown>; actor_id?: string; actor_type?: string; actor_roles?: string[] }
  ): Promise<ConditionTraceItem> {
    return request<ConditionTraceItem>(`/conditions/${encodeURIComponent(id)}/eval`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  deleteCondition(id: string): Promise<{ deleted: boolean; id: string }> {
    return request(`/conditions/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },

  listActionTypes(): Promise<
    Array<{ type: string; name: string; description: string }>
  > {
    return request('/actions/types');
  },

  listFields(entityType?: string): Promise<EntityField[]> {
    const q = entityType ? `?entity_type=${encodeURIComponent(entityType)}` : '';
    return request<EntityField[]>(`/fields${q}`);
  },

  saveField(input: {
    entity_type: string;
    field_name: string;
    field_type: string;
    label?: string | null;
    required?: boolean;
    select_options?: string[];
    option_list_key?: string | null;
    reference_entity_type?: string | null;
    autonumber_sequence?: string | null;
    autonumber_level?: 'organization' | 'site' | null;
  }): Promise<EntityField> {
    return request<EntityField>('/fields', { method: 'POST', body: JSON.stringify(input) });
  },

  deleteField(entityType: string, fieldName: string): Promise<{ deleted: boolean; entity_type: string; field_name: string }> {
    return request(`/fields/${encodeURIComponent(entityType)}/${encodeURIComponent(fieldName)}`, { method: 'DELETE' });
  },

  listForms(): Promise<Array<{ entity_type: string; cols: number; row_height: number; item_count: number; updated_at?: string | null }>> {
    return request('/forms');
  },

  listReports(entityType?: string): Promise<ReportLayout[]> {
    const q = entityType ? `?entity_type=${encodeURIComponent(entityType)}` : '';
    return request<ReportLayout[]>(`/reports${q}`);
  },

  getReport(id: string): Promise<ReportLayout> {
    return request<ReportLayout>(`/reports/${encodeURIComponent(id)}`);
  },

  saveReport(input: {
    id?: string;
    entity_type: string;
    name: string;
    is_default: boolean;
    paper_size?: 'a4' | 'letter';
    orientation?: 'portrait' | 'landscape';
    blocks: ReportBlock[];
  }): Promise<ReportLayout> {
    const body = JSON.stringify({
      entity_type: input.entity_type,
      name: input.name,
      is_default: input.is_default,
      paper_size: input.paper_size || 'a4',
      orientation: input.orientation || 'portrait',
      blocks: input.blocks,
    });
    if (input.id) {
      return request<ReportLayout>(`/reports/${encodeURIComponent(input.id)}`, { method: 'PUT', body });
    }
    return request<ReportLayout>('/reports', { method: 'POST', body });
  },

  deleteReport(id: string): Promise<{ deleted: boolean }> {
    return request(`/reports/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },

  getForm(entityType: string): Promise<EntityForm & { fields: EntityField[] }> {
    return request(`/forms/${encodeURIComponent(entityType)}`);
  },

  getFormHistory(entityType: string): Promise<FormVersion[]> {
    return request<FormVersion[]>(`/forms/${encodeURIComponent(entityType)}/history`);
  },

  saveForm(input: {
    entity_type: string;
    layout: EntityFormItem[];
    tabs?: FormTab[];
    cols?: number;
    row_height?: number;
  }): Promise<EntityForm & { fields?: EntityField[] }> {
    return request<EntityForm & { fields?: EntityField[] }>('/forms', {
      method: 'POST',
      body: JSON.stringify({
        entity_type: input.entity_type,
        tabs: input.tabs,
        cols: input.cols,
        row_height: input.row_height,
        layout: input.layout.map((it) => {
          const isGroup = Boolean(it.isGroup ?? (it as any).is_group ?? it.i?.startsWith('group:'));
          const isHeader = Boolean(it.isHeader ?? (it as any).is_header ?? it.i?.startsWith('header:'));
          const tabId = it.tabId ?? (it as any).tab_id ?? (input.tabs?.[0]?.id || 'general');
          return {
            ...it,
            tabId,
            tab_id: tabId,
            isGroup,
            is_group: isGroup,
            isHeader,
            is_header: isHeader,
            optionsList: it.optionsList ?? (it as any).options_list ?? null,
            options_list: it.optionsList ?? (it as any).options_list ?? null,
            hiddenOptions: it.hiddenOptions ?? (it as any).hidden_options ?? [],
            hidden_options: it.hiddenOptions ?? (it as any).hidden_options ?? [],
            groupId: it.groupId ?? (it as any).group_id ?? (isGroup ? it.i : null),
            group_id: it.groupId ?? (it as any).group_id ?? (isGroup ? it.i : null),
            groupTitle: it.groupTitle ?? (it as any).group_title ?? (isGroup ? (it.label || 'Group') : null),
            group_title: it.groupTitle ?? (it as any).group_title ?? (isGroup ? (it.label || 'Group') : null),
            visibilityCondition: it.visibilityCondition ?? (it as any).visibility_condition ?? null,
            visibility_condition: it.visibilityCondition ?? (it as any).visibility_condition ?? null,
            accept: it.accept ?? (it as any).accept ?? null,
            maxFileSizeMb: it.maxFileSizeMb ?? (it as any).max_file_size_mb ?? null,
            max_file_size_mb: it.maxFileSizeMb ?? (it as any).max_file_size_mb ?? null,
            allowMultiple: Boolean(it.allowMultiple ?? (it as any).allow_multiple),
            allow_multiple: Boolean(it.allowMultiple ?? (it as any).allow_multiple),
            maxFiles: it.maxFiles ?? (it as any).max_files ?? null,
            max_files: it.maxFiles ?? (it as any).max_files ?? null,
            minRows: it.minRows ?? (it as any).min_rows ?? null,
            min_rows: it.minRows ?? (it as any).min_rows ?? null,
            maxRows: it.maxRows ?? (it as any).max_rows ?? null,
            max_rows: it.maxRows ?? (it as any).max_rows ?? null,
            allowAddRows: it.allowAddRows ?? (it as any).allow_add_rows ?? true,
            allow_add_rows: it.allowAddRows ?? (it as any).allow_add_rows ?? true,
            allowDeleteRows: it.allowDeleteRows ?? (it as any).allow_delete_rows ?? true,
            allow_delete_rows: it.allowDeleteRows ?? (it as any).allow_delete_rows ?? true,
            emptyStateText: it.emptyStateText ?? (it as any).empty_state_text ?? null,
            empty_state_text: it.emptyStateText ?? (it as any).empty_state_text ?? null,
            showSerialNumber: Boolean(it.showSerialNumber ?? (it as any).show_serial_number) || null,
            show_serial_number: Boolean(it.showSerialNumber ?? (it as any).show_serial_number) || null,
          };
        }),
      }),
    });
  },

  listLists(): Promise<OptionListSummary[]> {
    return request('/lists');
  },

  getList(listKey: string): Promise<ListDefinition> {
    return request(`/lists/${encodeURIComponent(listKey)}`);
  },

  listListVersions(listKey: string): Promise<ListDefinition[]> {
    return request(`/lists/${encodeURIComponent(listKey)}/versions`);
  },

  getListUsage(listKey: string): Promise<ListUsage> {
    return request(`/lists/${encodeURIComponent(listKey)}/usages`);
  },

  saveListDraft(input: {
    list_key: string;
    kind: ListKind;
    description?: string;
    items: Array<string | ChecklistItem>;
  }): Promise<ListDefinition> {
    return request<ListDefinition>('/lists/draft', { method: 'POST', body: JSON.stringify(input) });
  },

  publishList(listKey: string): Promise<{ published: boolean; list: ListDefinition }> {
    return request(`/lists/${encodeURIComponent(listKey)}/publish`, { method: 'POST' });
  },

  deleteList(listKey: string): Promise<{ deleted: boolean; list_key: string }> {
    return request(`/lists/${encodeURIComponent(listKey)}`, { method: 'DELETE' });
  },

  resolveLists(listKeys: string[]): Promise<{ resolved: Record<string, ResolvedList> }> {
    const keys = [...new Set(listKeys.map((k) => k.trim()).filter(Boolean))];
    if (keys.length === 0) return Promise.resolve({ resolved: {} });
    const q = `?keys=${encodeURIComponent(keys.join(','))}`;
    return request(`/lists/resolved${q}`);
  },

  deleteForm(entityType: string): Promise<{ deleted: boolean; entity_type: string }> {
    return request(`/forms/${encodeURIComponent(entityType)}`, { method: 'DELETE' });
  },

  listEntities(
    entityType: string,
    opts?: { status?: string; limit?: number; offset?: number }
  ): Promise<{ entity_type: string; total: number; limit: number; offset: number; items: EntityRecord[]; linked_numbers?: Record<string, string> }> {
    const params = new URLSearchParams();
    if (opts?.status) params.set('status', opts.status);
    if (opts?.limit) params.set('limit', String(opts.limit));
    if (opts?.offset) params.set('offset', String(opts.offset));
    const q = params.toString() ? `?${params.toString()}` : '';
    return request(`/${encodeURIComponent(entityType)}${q}`);
  },

  createEntity(
    entityType: string,
    input: { custom_fields?: Record<string, unknown>; payload?: Record<string, unknown>; workflow_version?: string }
  ): Promise<{ accepted: boolean; entity_id: string; status: string; workflow_version: string; event_id: string; entity: EntityRecord }> {
    return request(`/${encodeURIComponent(entityType)}/create`, { method: 'POST', body: JSON.stringify(input) });
  },

  /** linked_numbers holds the short IDs of the records this one points at, by long ID. */
  getEntity(entityType: string, id: string): Promise<{ entity: EntityRecord; events: EntityEvent[]; linked_numbers?: Record<string, string> }> {
    return request(`/${encodeURIComponent(entityType)}/${encodeURIComponent(id)}`);
  },

  /** Finds records in every type by WO-1001, wo1001, 1001, or the long ID. */
  searchRecords(typed: string): Promise<{ query: string; matches: RecordMatch[] }> {
    return request(`/record-search?q=${encodeURIComponent(typed)}`);
  },

  listChildRecords(
    entityType: string,
    id: string
  ): Promise<{ parent_id: string; groups: Array<{ entity_type: string; link_field: string; items: EntityRecord[] }> }> {
    return request(`/${encodeURIComponent(entityType)}/${encodeURIComponent(id)}/children`);
  },

  updateEntityFields(
    entityType: string,
    id: string,
    customFields: Record<string, unknown>
  ): Promise<{ accepted: boolean; entity: EntityRecord }> {
    return request(`/${encodeURIComponent(entityType)}/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ custom_fields: customFields }),
    });
  },

  listValidTransitions(entityType: string, id: string): Promise<{
    entity_id: string;
    entity_type: string;
    current_status: string;
    workflow_version: string;
    valid_transitions: ValidTransition[];
    auto_transitions_pending: Array<{ from: string; event: string; when: string[] }>;
    has_published_workflow?: boolean;
    message?: string;
    can_act?: boolean;
    already_decided?: boolean;
    actor_id?: string;
    current_node?: { kind?: string; name?: string; task_instructions?: string | null; display_one?: boolean | null; task_tab?: string | null } | null;
  }> {
    return request(`/${encodeURIComponent(entityType)}/${encodeURIComponent(id)}/valid-transitions`);
  },

  transition(
    entityType: string,
    input: {
      entity_id: string;
      event_type: string;
      actor_id?: string;
      actor_type?: string;
      actor_roles?: string[];
      payload?: Record<string, unknown>;
      custom_fields_delta?: Record<string, unknown>;
    }
  ): Promise<{
    accepted: boolean;
    entity_id: string;
    from_state: string;
    new_status: string;
    event_id: string;
    condition_trace: ConditionTraceItem[];
    routing?: { choice_index: number; choices: Array<{ choice_index: number; to: string; when: string[]; matched: boolean }> };
    side_effects?: Array<{ type: string; success: boolean; [k: string]: unknown }>;
    settled?: Array<{ success: boolean; event: string; from?: string; to?: string; error?: string }>;
    waiting_for_others?: boolean;
    workflow_stage?: string;
    pending_assignees?: number;
  }> {
    return request(`/${encodeURIComponent(entityType)}/transition`, { method: 'POST', body: JSON.stringify(input) });
  },

  listEntityTypes(): Promise<EntityTypeDefinition[]> {
    return request<EntityTypeDefinition[]>('/entity-types');
  },

  getEntityType(name: string): Promise<EntityTypeDefinition> {
    return request<EntityTypeDefinition>(`/entity-types/${encodeURIComponent(name)}`);
  },

  getEntityTypeHistory(name: string): Promise<EntityTypeVersion[]> {
    return request<EntityTypeVersion[]>(`/entity-types/${encodeURIComponent(name)}/history`);
  },

  createEntityType(input: {
    name: string;
    display_name: string;
    description?: string;
    icon?: string;
    fields?: EntityFieldInput[];
    statuses?: EntityLifecycleStatus[];
    children?: Array<{ entity_type: string; link_field: string }>;
    list_columns?: Array<{ source: 'builtin' | 'field'; key: string }>;
    validation_conditions?: string[];
    record_prefix?: string;
    record_next_number?: number;
  }): Promise<EntityTypeDefinition> {
    return request<EntityTypeDefinition>('/entity-types', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateEntityType(
    name: string,
    input: {
      display_name?: string;
      description?: string;
      icon?: string;
      statuses?: EntityLifecycleStatus[];
      children?: Array<{ entity_type: string; link_field: string }>;
      list_columns?: Array<{ source: 'builtin' | 'field'; key: string }>;
      validation_conditions?: string[];
    }
  ): Promise<EntityTypeDefinition> {
    return request<EntityTypeDefinition>(`/entity-types/${encodeURIComponent(name)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  /** Turns record numbers on, or changes them. Without a next number the count carries on. */
  saveRecordNumber(name: string, input: { prefix: string; next_number?: number }): Promise<RecordNumberSetting & { numbered: number }> {
    return request(`/entity-types/${encodeURIComponent(name)}/record-number`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteEntityType(name: string): Promise<{ deleted: boolean; name: string }> {
    return request(`/entity-types/${encodeURIComponent(name)}`, { method: 'DELETE' });
  },

  // ---- People & Person Groups (Enterprise People Management) --------------

  listPersons(opts?: {
    status?: string;
    search?: string;
    group?: string;
    limit?: number;
    offset?: number;
  }): Promise<{ total: number; limit: number; offset: number; items: Person[] }> {
    const params = new URLSearchParams();
    if (opts?.status) params.set('status', opts.status);
    if (opts?.search) params.set('search', opts.search);
    if (opts?.group) params.set('group', opts.group);
    if (opts?.limit) params.set('limit', String(opts.limit));
    if (opts?.offset) params.set('offset', String(opts.offset));
    const q = params.toString() ? `?${params.toString()}` : '';
    return request<{ total: number; limit: number; offset: number; items: Person[] }>(`/persons${q}`);
  },

  getPerson(personId: string): Promise<Person> {
    return request<Person>(`/persons/${encodeURIComponent(personId)}`);
  },

  createPerson(input: Partial<Person> & { display_name: string }): Promise<Person> {
    return request<Person>('/persons', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updatePerson(personId: string, input: Partial<Person>): Promise<Person> {
    return request<Person>(`/persons/${encodeURIComponent(personId)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deletePerson(personId: string): Promise<{ deleted: boolean; person_id: string }> {
    return requestAsUser(`/persons/${encodeURIComponent(personId)}`, { method: 'DELETE' });
  },

  inactivatePerson(personId: string): Promise<{
    inactivated: boolean;
    person_id: string;
    inactivated_user_id?: string | null;
    already?: boolean;
  }> {
    return request(`/persons/${encodeURIComponent(personId)}/inactivate`, { method: 'POST' });
  },

  activatePerson(personId: string): Promise<{ activated: boolean; person_id: string }> {
    return request(`/persons/${encodeURIComponent(personId)}/activate`, { method: 'POST' });
  },

  getPersonRelated(personId: string): Promise<PersonRelated> {
    return request<PersonRelated>(`/persons/${encodeURIComponent(personId)}/related`);
  },

  createPersonAvailability(
    personId: string,
    input: { reason: string; available_from: string; available_to: string }
  ): Promise<PersonAvailability> {
    return request<PersonAvailability>(`/persons/${encodeURIComponent(personId)}/availability`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  listPersonAvailability(personId: string): Promise<{ person_id: string; items: PersonAvailability[] }> {
    return request(`/persons/${encodeURIComponent(personId)}/availability`);
  },

  listPersonAudit(personId: string): Promise<{ person_id: string; items: PersonAudit[] }> {
    return request(`/persons/${encodeURIComponent(personId)}/audit`);
  },

  listPersonGroups(search?: string): Promise<{ items: PersonGroup[] }> {
    const q = search ? `?search=${encodeURIComponent(search)}` : '';
    return request<{ items: PersonGroup[] }>(`/person-groups${q}`);
  },

  getPersonGroup(groupName: string): Promise<PersonGroup> {
    return request<PersonGroup>(`/person-groups/${encodeURIComponent(groupName)}`);
  },

  createPersonGroup(input: {
    group_name: string;
    description?: string;
    is_crew_work_group?: boolean;
    use_for_org?: string;
    use_for_site?: string;
    members?: Array<{
      person_id: string;
      sequence?: number;
      is_group_default?: boolean;
      is_org_default?: boolean;
      is_site_default?: boolean;
    }>;
  }): Promise<PersonGroup> {
    return request<PersonGroup>('/person-groups', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updatePersonGroup(
    groupName: string,
    input: {
      description?: string;
      is_crew_work_group?: boolean;
      use_for_org?: string;
      use_for_site?: string;
    }
  ): Promise<PersonGroup> {
    return request<PersonGroup>(`/person-groups/${encodeURIComponent(groupName)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deletePersonGroup(groupName: string): Promise<{ deleted: boolean; group_name: string }> {
    return request(`/person-groups/${encodeURIComponent(groupName)}`, { method: 'DELETE' });
  },

  addGroupMember(
    groupName: string,
    input: {
      person_id: string;
      sequence?: number;
      is_group_default?: boolean;
      is_org_default?: boolean;
      is_site_default?: boolean;
    }
  ): Promise<PersonGroup> {
    return request<PersonGroup>(`/person-groups/${encodeURIComponent(groupName)}/members`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateGroupMember(
    groupName: string,
    personId: string,
    input: {
      sequence?: number;
      is_group_default?: boolean;
      is_org_default?: boolean;
      is_site_default?: boolean;
    }
  ): Promise<PersonGroup> {
    return request<PersonGroup>(
      `/person-groups/${encodeURIComponent(groupName)}/members/${encodeURIComponent(personId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(input),
      }
    );
  },

  removeGroupMember(
    groupName: string,
    personId: string
  ): Promise<{ deleted: boolean; group_name: string; person_id: string }> {
    return request(
      `/person-groups/${encodeURIComponent(groupName)}/members/${encodeURIComponent(personId)}`,
      {
        method: 'DELETE',
      }
    );
  },

  // ---- Roles & Task Assignment (Dynamic Role & WFTASK) ----------------

  listRoles(search?: string, roleType?: string): Promise<{ items: WorkflowRole[]; total: number }> {
    const params = new URLSearchParams();
    if (search) params.set('search', search);
    if (roleType) params.set('role_type', roleType);
    const qs = params.toString() ? `?${params.toString()}` : '';
    return request<{ items: WorkflowRole[]; total: number }>(`/roles${qs}`);
  },

  getRole(roleId: string): Promise<WorkflowRole> {
    return request<WorkflowRole>(`/roles/${encodeURIComponent(roleId)}`);
  },

  createRole(input: {
    id?: string;
    name: string;
    description?: string;
    role_type: string;
    person_ids?: string[];
    group_name?: string;
    field_name?: string;
    email_address?: string;
    resolution_strategy?: string;
  }): Promise<WorkflowRole> {
    return requestAsUser<WorkflowRole>('/roles', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateRole(
    roleId: string,
    input: {
      name?: string;
      description?: string;
      role_type?: string;
      /** Replaces everyone in the role. Leave it out to keep the people as they are. */
      person_ids?: string[];
      group_name?: string;
      field_name?: string;
      email_address?: string;
      resolution_strategy?: string;
    }
  ): Promise<WorkflowRole> {
    return requestAsUser<WorkflowRole>(`/roles/${encodeURIComponent(roleId)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteRole(roleId: string): Promise<{ deleted: boolean; id: string }> {
    return requestAsUser(`/roles/${encodeURIComponent(roleId)}`, { method: 'DELETE' });
  },

  getRolePeople(roleId: string): Promise<RolePeople> {
    return request<RolePeople>(`/roles/${encodeURIComponent(roleId)}/people`);
  },

  addRolePeople(roleId: string, personIds: string[]): Promise<RolePeople> {
    return requestAsUser<RolePeople>(`/roles/${encodeURIComponent(roleId)}/people`, {
      method: 'POST',
      body: JSON.stringify({ person_ids: personIds }),
    });
  },

  removeRolePerson(roleId: string, personId: string): Promise<RolePeople> {
    return requestAsUser<RolePeople>(`/roles/${encodeURIComponent(roleId)}/people/${encodeURIComponent(personId)}`, {
      method: 'DELETE',
    });
  },

  getRoleHistory(roleId: string, offset = 0): Promise<{ items: RoleHistoryEntry[]; total: number }> {
    return request(`/roles/${encodeURIComponent(roleId)}/history?offset=${offset}`);
  },

  /** Active people in no role and, inside CompassX, the workspace users who are not in People yet. */
  async listPeopleWithoutRole(params: { search?: string; limit?: number } = {}): Promise<PeopleWithoutRole> {
    const q = new URLSearchParams();
    if (params.search) q.set('search', params.search);
    if (params.limit !== undefined) q.set('limit', String(params.limit));
    const qs = q.toString() ? `?${q.toString()}` : '';
    const used = getCompassxSession()?.accessToken;
    const load = () => request<PeopleWithoutRole>(`/roles/no-role${qs}`);
    const result = await load();
    // The people are there either way. Only the workspace users need a token that still works.
    if (used && result.workspace_error?.status === 401 && (await renewCompassxSession(used))) return load();
    return result;
  },

  getPersonRoles(personId: string): Promise<PersonRoles> {
    return request<PersonRoles>(`/persons/${encodeURIComponent(personId)}/roles`);
  },

  /** Changes only the roles named here, so a change someone else made to another role stays. */
  changePersonRoles(personId: string, change: { add: string[]; remove: string[] }): Promise<PersonRoles> {
    return requestAsUser<PersonRoles>(`/persons/${encodeURIComponent(personId)}/roles`, {
      method: 'PATCH',
      body: JSON.stringify(change),
    });
  },

  addWorkspacePerson(email: string, roleIds: string[]): Promise<PersonRoles> {
    return requestAsUser<PersonRoles>('/persons/from-workspace', {
      method: 'POST',
      body: JSON.stringify({ email, role_ids: roleIds }),
    });
  },

  resolveRole(
    roleId: string,
    payload?: { custom_fields?: Record<string, any>; entity_data?: Record<string, any> }
  ): Promise<RoleResolutionResult> {
    return request<RoleResolutionResult>(`/roles/${encodeURIComponent(roleId)}/resolve`, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  },

  previewRoleResolution(
    role: {
      id?: string;
      name: string;
      description?: string;
      role_type: string;
      person_ids?: string[];
      group_name?: string;
      field_name?: string;
      email_address?: string;
      resolution_strategy?: string;
    },
    payload?: { custom_fields?: Record<string, any>; entity_data?: Record<string, any> }
  ): Promise<RoleResolutionResult> {
    return request<RoleResolutionResult>('/roles/resolve-preview', {
      method: 'POST',
      body: JSON.stringify({ payload: role, req_data: payload || {} }),
    });
  },

  listTaskAssignments(params?: {
    entity_type?: string;
    entity_id?: string;
    assigned_person_id?: string;
    status?: string;
  }): Promise<{ items: TaskAssignment[]; total: number }> {
    const sp = new URLSearchParams();
    if (params?.entity_type) sp.set('entity_type', params.entity_type);
    if (params?.entity_id) sp.set('entity_id', params.entity_id);
    if (params?.assigned_person_id) sp.set('assigned_person_id', params.assigned_person_id);
    if (params?.status) sp.set('status', params.status);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<{ items: TaskAssignment[]; total: number }>(`/tasks/assignments${qs}`);
  },

  getTaskAssignment(taskId: string): Promise<TaskAssignment> {
    return request<TaskAssignment>(`/tasks/assignments/${encodeURIComponent(taskId)}`);
  },

  updateTaskStatus(
    taskId: string,
    input: { status: string; completed_by?: string }
  ): Promise<TaskAssignment> {
    return request<TaskAssignment>(`/tasks/assignments/${encodeURIComponent(taskId)}/status`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  triggerEscalationCheck(): Promise<{ checked: number; escalated_count: number; results: any[] }> {
    return request('/tasks/escalations/check', { method: 'POST' });
  },

  escalateTask(
    taskId: string,
    input?: { target_person_id?: string; reason?: string }
  ): Promise<{ success: boolean; task_id: string; status: string; escalated_to_person_id?: string; escalation_reason?: string; new_task_id?: string }> {
    return request(`/tasks/assignments/${encodeURIComponent(taskId)}/escalate`, {
      method: 'POST',
      body: JSON.stringify(input || {}),
    });
  },

  // ---- In-App Notifications (Notification Center) --------------------------

  listNotifications(params?: {
    recipient_id?: string;
    is_read?: boolean;
    category?: string;
    limit?: number;
    offset?: number;
  }): Promise<{ items: InAppNotification[]; total: number; unread_count: number }> {
    const sp = new URLSearchParams();
    if (params?.recipient_id) sp.set('recipient_id', params.recipient_id);
    if (params?.is_read !== undefined) sp.set('is_read', String(params.is_read));
    if (params?.category) sp.set('category', params.category);
    if (params?.limit) sp.set('limit', String(params.limit));
    if (params?.offset) sp.set('offset', String(params.offset));
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<{ items: InAppNotification[]; total: number; unread_count: number }>(`/notifications${qs}`);
  },

  getUnreadNotificationsCount(recipient_id?: string): Promise<{ unread_count: number }> {
    const sp = new URLSearchParams();
    if (recipient_id) sp.set('recipient_id', recipient_id);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<{ unread_count: number }>(`/notifications/unread_count${qs}`);
  },

  createNotification(input: {
    recipient_id: string;
    title: string;
    message: string;
    category?: string;
    entity_type?: string;
    entity_id?: string;
    link_url?: string;
    sender_id?: string;
  }): Promise<InAppNotification> {
    return request<InAppNotification>('/notifications', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  markNotificationRead(id: string, is_read: boolean = true): Promise<InAppNotification> {
    return request<InAppNotification>(`/notifications/${encodeURIComponent(id)}/read`, {
      method: 'PATCH',
      body: JSON.stringify({ is_read }),
    });
  },

  markAllNotificationsRead(recipient_id?: string): Promise<{ marked_count: number }> {
    return request<{ marked_count: number }>('/notifications/mark_all_read', {
      method: 'POST',
      body: JSON.stringify({ recipient_id }),
    });
  },

  deleteNotification(id: string): Promise<{ deleted: boolean; id: string }> {
    return request<{ deleted: boolean; id: string }>(`/notifications/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  },

  getSubprocess(entityType: string, id: string): Promise<{
    found: boolean;
    entity_id?: string;
    entity_type?: string;
    status?: string;
    is_subprocess_state?: boolean;
    is_child_record?: boolean;
    subprocess_node?: {
      name: string;
      subprocess_id: string;
      target_entity_type: string;
      resume_event: string;
      autocreate_child: boolean;
    };
    child_subprocess?: {
      child_id: string;
      child_record_number?: string | null;
      child_entity_type: string;
      child_status: string;
      created_at?: string;
      updated_at?: string;
      custom_fields?: Record<string, unknown>;
    } | null;
    parent_workflow?: {
      parent_entity_id: string;
      parent_record_number?: string | null;
      parent_entity_type: string;
      parent_state?: string;
      parent_status?: string;
      subprocess_id?: string;
    } | null;
  }> {
    return request(`/${encodeURIComponent(entityType)}/${encodeURIComponent(id)}/subprocess`);
  },

  launchSubprocess(entityType: string, id: string): Promise<{
    success: boolean;
    subprocess: {
      subprocess_id: string;
      target_entity_type: string;
      child_id: string;
      child_status: string;
      action: string;
    };
  }> {
    return request(`/${encodeURIComponent(entityType)}/${encodeURIComponent(id)}/subprocess/launch`, {
      method: 'POST',
    });
  },

  // Escalations Engine
  listEscalations(params?: { entity_type?: string; status?: string }): Promise<Escalation[]> {
    const sp = new URLSearchParams();
    if (params?.entity_type) sp.set('entity_type', params.entity_type);
    if (params?.status) sp.set('status', params.status);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<Escalation[]>(`/escalations${qs}`);
  },

  getEscalation(id: string): Promise<Escalation> {
    return request<Escalation>(`/escalations/${encodeURIComponent(id)}`);
  },

  createEscalation(input: Partial<Escalation>): Promise<Escalation> {
    return request<Escalation>('/escalations', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateEscalation(id: string, input: Partial<Escalation>): Promise<Escalation> {
    return request<Escalation>(`/escalations/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteEscalation(id: string): Promise<{ deleted: boolean; id: string }> {
    return request<{ deleted: boolean; id: string }>(`/escalations/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  },

  activateEscalation(id: string, active: boolean = true): Promise<{ id: string; status: string }> {
    return request<{ id: string; status: string }>(`/escalations/${encodeURIComponent(id)}/activate?active=${active}`, {
      method: 'POST',
    });
  },

  runEscalation(id: string): Promise<{ escalation_id: string; executed: boolean; triggered_count: number; results: unknown[] }> {
    return request(`/escalations/${encodeURIComponent(id)}/run`, {
      method: 'POST',
    });
  },

  runAllEscalations(): Promise<{ executed: boolean; triggered_count: number; results: unknown[] }> {
    return request('/escalations/run-all', {
      method: 'POST',
    });
  },

  getEscalationLogs(id?: string, limit: number = 50): Promise<EscalationLog[]> {
    if (id) {
      return request<EscalationLog[]>(`/escalations/${encodeURIComponent(id)}/logs?limit=${limit}`);
    }
    return request<EscalationLog[]>(`/escalations/logs?limit=${limit}`);
  },

  // ==========================================================================
  // Company Sets API
  // ==========================================================================
  listCompanySets(params?: { search?: string; status?: string }): Promise<CompanySet[]> {
    const sp = new URLSearchParams();
    if (params?.search) sp.set('search', params.search);
    if (params?.status) sp.set('status', params.status);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<CompanySet[]>(`/company-sets${qs}`);
  },

  getCompanySet(setId: string): Promise<CompanySet> {
    return request<CompanySet>(`/company-sets/${encodeURIComponent(setId)}`);
  },

  createCompanySet(input: {
    set_id: string;
    description?: string;
    auto_add_companies?: boolean;
    status?: string;
  }): Promise<CompanySet> {
    return request<CompanySet>('/company-sets', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateCompanySet(
    setId: string,
    input: { description?: string; auto_add_companies?: boolean; status?: string }
  ): Promise<CompanySet> {
    return request<CompanySet>(`/company-sets/${encodeURIComponent(setId)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteCompanySet(setId: string): Promise<void> {
    return request<void>(`/company-sets/${encodeURIComponent(setId)}`, {
      method: 'DELETE',
    });
  },

  // ==========================================================================
  // Company Master API (Set Level)
  // ==========================================================================
  listCompanyMasters(params?: {
    company_set_id?: string;
    search?: string;
    type?: string;
    status?: string;
  }): Promise<CompanyMaster[]> {
    const sp = new URLSearchParams();
    if (params?.company_set_id) sp.set('company_set_id', params.company_set_id);
    if (params?.search) sp.set('search', params.search);
    if (params?.type) sp.set('type', params.type);
    if (params?.status) sp.set('status', params.status);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<CompanyMaster[]>(`/company-master${qs}`);
  },

  getCompanyMaster(companySetId: string, company: string): Promise<CompanyMaster> {
    return request<CompanyMaster>(
      `/company-master/${encodeURIComponent(companySetId)}/${encodeURIComponent(company)}`
    );
  },

  createCompanyMaster(input: Partial<CompanyMaster>): Promise<CompanyMaster> {
    return request<CompanyMaster>('/company-master', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateCompanyMaster(
    companySetId: string,
    company: string,
    input: Partial<CompanyMaster>
  ): Promise<CompanyMaster> {
    return request<CompanyMaster>(
      `/company-master/${encodeURIComponent(companySetId)}/${encodeURIComponent(company)}`,
      {
        method: 'PUT',
        body: JSON.stringify(input),
      }
    );
  },

  deleteCompanyMaster(companySetId: string, company: string): Promise<void> {
    return request<void>(
      `/company-master/${encodeURIComponent(companySetId)}/${encodeURIComponent(company)}`,
      {
        method: 'DELETE',
      }
    );
  },

  addCompanyToOrgs(
    companySetId: string,
    company: string,
    input: {
      org_ids: string[];
      payment_terms?: string;
      freight_terms?: string;
      fob?: string;
      currency_code?: string;
    }
  ): Promise<{ company: string; company_set_id: string; added_to: string[]; skipped: string[] }> {
    return request(
      `/company-master/${encodeURIComponent(companySetId)}/${encodeURIComponent(company)}/add-to-orgs`,
      {
        method: 'POST',
        body: JSON.stringify(input),
      }
    );
  },

  // ==========================================================================
  // Organizations API
  // ==========================================================================
  listOrganizations(params?: {
    company_set_id?: string;
    search?: string;
    status?: string;
  }): Promise<Organization[]> {
    const sp = new URLSearchParams();
    if (params?.company_set_id) sp.set('company_set_id', params.company_set_id);
    if (params?.search) sp.set('search', params.search);
    if (params?.status) sp.set('status', params.status);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<Organization[]>(`/organizations${qs}`);
  },

  getOrganization(orgId: string): Promise<Organization> {
    return request<Organization>(`/organizations/${encodeURIComponent(orgId)}`);
  },

  listAutonumbers(): Promise<AutonumberSequence[]> {
    return request<AutonumberSequence[]>('/autonumbers');
  },

  listOrgAutonumbers(orgId: string): Promise<AutonumberSequence[]> {
    return request<AutonumberSequence[]>(`/organizations/${encodeURIComponent(orgId)}/autonumbers`);
  },

  saveAutonumber(orgId: string, sequenceName: string, input: {
    organization: { prefix: string; seed: number };
    sites: Array<{ site_id: string; prefix: string; seed: number }>;
  }): Promise<AutonumberSequence[]> {
    return request<AutonumberSequence[]>(
      `/organizations/${encodeURIComponent(orgId)}/autonumbers/${encodeURIComponent(sequenceName)}`,
      { method: 'PUT', body: JSON.stringify(input) },
    );
  },

  deleteAutonumber(orgId: string, sequenceName: string): Promise<{ deleted: boolean }> {
    return request(`/organizations/${encodeURIComponent(orgId)}/autonumbers/${encodeURIComponent(sequenceName)}`, {
      method: 'DELETE',
    });
  },

  createOrganization(input: Partial<Organization>): Promise<Organization> {
    return request<Organization>('/organizations', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateOrganization(orgId: string, input: Partial<Organization>): Promise<Organization> {
    return request<Organization>(`/organizations/${encodeURIComponent(orgId)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteOrganization(orgId: string): Promise<void> {
    return request<void>(`/organizations/${encodeURIComponent(orgId)}`, {
      method: 'DELETE',
    });
  },

  // ==========================================================================
  // Sites API
  // ==========================================================================
  listSites(orgId?: string): Promise<Site[]> {
    if (orgId) {
      return request<Site[]>(`/organizations/${encodeURIComponent(orgId)}/sites`);
    }
    return request<Site[]>('/sites');
  },

  createSite(
    orgId: string,
    input: { site_id: string; name: string; description?: string; status?: string }
  ): Promise<Site> {
    return request<Site>(`/organizations/${encodeURIComponent(orgId)}/sites`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateSite(siteId: string, input: Partial<Site>): Promise<Site> {
    return request<Site>(`/sites/${encodeURIComponent(siteId)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteSite(siteId: string): Promise<void> {
    return request<void>(`/sites/${encodeURIComponent(siteId)}`, {
      method: 'DELETE',
    });
  },

  // ==========================================================================
  // Organization Companies API (Enterprise COMPANIES table)
  // ==========================================================================
  listOrgCompanies(
    orgId: string,
    params?: { search?: string; type?: string; disabled?: boolean }
  ): Promise<CompanyOrg[]> {
    const sp = new URLSearchParams();
    if (params?.search) sp.set('search', params.search);
    if (params?.type) sp.set('type', params.type);
    if (params?.disabled !== undefined) sp.set('disabled', String(params.disabled));
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<CompanyOrg[]>(`/organizations/${encodeURIComponent(orgId)}/companies${qs}`);
  },

  listAllCompanies(params?: { org_id?: string; search?: string }): Promise<CompanyOrg[]> {
    const sp = new URLSearchParams();
    if (params?.org_id) sp.set('org_id', params.org_id);
    if (params?.search) sp.set('search', params.search);
    const qs = sp.toString() ? `?${sp.toString()}` : '';
    return request<CompanyOrg[]>(`/companies${qs}`);
  },

  getCompanyOrg(orgId: string, company: string): Promise<CompanyOrg> {
    return request<CompanyOrg>(
      `/companies/${encodeURIComponent(orgId)}/${encodeURIComponent(company)}`
    );
  },

  addCompanyToOrganization(orgId: string, input: Partial<CompanyOrg>): Promise<CompanyOrg> {
    return request<CompanyOrg>(`/organizations/${encodeURIComponent(orgId)}/companies`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateCompanyOrg(
    orgId: string,
    company: string,
    input: Partial<CompanyOrg>
  ): Promise<CompanyOrg> {
    return request<CompanyOrg>(
      `/companies/${encodeURIComponent(orgId)}/${encodeURIComponent(company)}`,
      {
        method: 'PUT',
        body: JSON.stringify(input),
      }
    );
  },

  removeCompanyFromOrganization(orgId: string, company: string): Promise<void> {
    return request<void>(
      `/companies/${encodeURIComponent(orgId)}/${encodeURIComponent(company)}`,
      {
        method: 'DELETE',
      }
    );
  },

  // ==========================================================================
  // Company Contacts API
  // ==========================================================================
  listCompanyContacts(
    company: string,
    companySetId: string,
    orgId?: string
  ): Promise<CompanyContact[]> {
    const sp = new URLSearchParams({
      company,
      company_set_id: companySetId,
    });
    if (orgId) sp.set('org_id', orgId);
    return request<CompanyContact[]>(`/company-contacts?${sp.toString()}`);
  },

  createCompanyContact(input: Partial<CompanyContact>): Promise<CompanyContact> {
    return request<CompanyContact>('/company-contacts', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  deleteCompanyContact(contactId: string): Promise<void> {
    return request<void>(`/company-contacts/${encodeURIComponent(contactId)}`, {
      method: 'DELETE',
    });
  },

  // ==========================================================================
  // Locations & Asset Hierarchy API
  // ==========================================================================
  listLocations(params?: {
    site_id?: string;
    org_id?: string;
    type?: string;
    search?: string;
  }): Promise<Location[]> {
    const sp = new URLSearchParams();
    if (params?.site_id) sp.set('site_id', params.site_id);
    if (params?.org_id) sp.set('org_id', params.org_id);
    if (params?.type) sp.set('type', params.type);
    if (params?.search) sp.set('search', params.search);
    const qs = sp.toString();
    return request<Location[]>(`/locations${qs ? `?${qs}` : ''}`);
  },

  getLocation(siteId: string, locationId: string): Promise<Location> {
    return request<Location>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}`
    );
  },

  createLocation(input: Partial<Location>): Promise<Location> {
    return request<Location>('/locations', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateLocation(
    siteId: string,
    locationId: string,
    input: Partial<Location>
  ): Promise<Location> {
    return request<Location>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(input),
      }
    );
  },

  deleteLocation(siteId: string, locationId: string): Promise<void> {
    return request<void>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}`,
      {
        method: 'DELETE',
      }
    );
  },

  listAssets(params?: {
    site_id?: string;
    org_id?: string;
    location_id?: string;
    parent_asset_id?: string;
    classstructure_id?: string;
    status?: string;
    search?: string;
  }): Promise<Asset[]> {
    const sp = new URLSearchParams();
    if (params?.site_id) sp.set('site_id', params.site_id);
    if (params?.org_id) sp.set('org_id', params.org_id);
    if (params?.location_id) sp.set('location_id', params.location_id);
    if (params?.parent_asset_id) sp.set('parent_asset_id', params.parent_asset_id);
    if (params?.classstructure_id) sp.set('classstructure_id', params.classstructure_id);
    if (params?.status) sp.set('status', params.status);
    if (params?.search) sp.set('search', params.search);
    const qs = sp.toString();
    return request<Asset[]>(`/assets${qs ? `?${qs}` : ''}`);
  },

  getAsset(siteId: string, assetId: string): Promise<Asset> {
    return request<Asset>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}`
    );
  },

  createAsset(input: Partial<Asset>): Promise<Asset> {
    return request<Asset>('/assets', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateAsset(
    siteId: string,
    assetId: string,
    input: Partial<Asset>
  ): Promise<Asset> {
    return request<Asset>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(input),
      }
    );
  },

  deleteAsset(siteId: string, assetId: string): Promise<void> {
    return request<void>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}`,
      {
        method: 'DELETE',
      }
    );
  },

  getDrilldownHierarchy(params?: {
    site_id?: string;
    org_id?: string;
  }): Promise<DrilldownSite[]> {
    const sp = new URLSearchParams();
    if (params?.site_id) sp.set('site_id', params.site_id);
    if (params?.org_id) sp.set('org_id', params.org_id);
    const qs = sp.toString();
    return request<DrilldownSite[]>(`/hierarchy/drilldown${qs ? `?${qs}` : ''}`);
  },

  listFailureNodes(orgId: string): Promise<FailureNode[]> {
    return request<FailureNode[]>(`/failure-nodes?org_id=${encodeURIComponent(orgId)}`);
  },

  createFailureNode(input: {
    org_id: string;
    code: string;
    description: string;
    node_type: FailureNode['node_type'];
    parent_id?: string | null;
  }): Promise<FailureNode> {
    return request<FailureNode>('/failure-nodes', { method: 'POST', body: JSON.stringify(input) });
  },

  deleteFailureNode(nodeId: string): Promise<{ deleted: boolean }> {
    return request(`/failure-nodes/${encodeURIComponent(nodeId)}`, { method: 'DELETE' });
  },

  updateFailureCode(orgId: string, code: string, description: string): Promise<{ code: string; description: string }> {
    return request(`/failure-codes/${encodeURIComponent(orgId)}/${encodeURIComponent(code)}`, {
      method: 'PUT',
      body: JSON.stringify({ description }),
    });
  },

  applicableFailureClass(siteId: string, assetId: string): Promise<ApplicableFailureClass> {
    const params = new URLSearchParams({ site_id: siteId, asset_id: assetId });
    return request(`/failure-classes/applicable?${params.toString()}`);
  },

  listClassifications(params?: {
    use_with?: string;
    org_id?: string;
    site_id?: string;
    parent_id?: string;
    status?: string;
    search?: string;
  }): Promise<Classification[]> {
    const sp = new URLSearchParams();
    if (params?.use_with) sp.set('use_with', params.use_with);
    if (params?.org_id) sp.set('org_id', params.org_id);
    if (params?.site_id) sp.set('site_id', params.site_id);
    if (params?.parent_id !== undefined) sp.set('parent_id', params.parent_id);
    if (params?.status) sp.set('status', params.status);
    if (params?.search) sp.set('search', params.search);
    const qs = sp.toString();
    return request<Classification[]>(`/classifications${qs ? `?${qs}` : ''}`);
  },

  getClassificationTree(params?: {
    use_with?: string;
    org_id?: string;
    site_id?: string;
  }): Promise<ClassificationTreeNode[]> {
    const sp = new URLSearchParams();
    if (params?.use_with) sp.set('use_with', params.use_with);
    if (params?.org_id) sp.set('org_id', params.org_id);
    if (params?.site_id) sp.set('site_id', params.site_id);
    const qs = sp.toString();
    return request<ClassificationTreeNode[]>(`/classifications/tree${qs ? `?${qs}` : ''}`);
  },

  getClassification(classstructureId: string): Promise<Classification> {
    return request<Classification>(
      `/classifications/${encodeURIComponent(classstructureId)}`
    );
  },

  createClassification(
    input: Partial<Classification> & { attributes?: Partial<ClassSpec>[] }
  ): Promise<Classification> {
    return request<Classification>('/classifications', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateClassification(
    classstructureId: string,
    input: Partial<Classification>
  ): Promise<Classification> {
    return request<Classification>(
      `/classifications/${encodeURIComponent(classstructureId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(input),
      }
    );
  },

  deleteClassification(classstructureId: string): Promise<void> {
    return request<void>(
      `/classifications/${encodeURIComponent(classstructureId)}`,
      {
        method: 'DELETE',
      }
    );
  },

  addClassificationAttribute(
    classstructureId: string,
    input: Partial<ClassSpec>
  ): Promise<ClassSpec> {
    return request<ClassSpec>(
      `/classifications/${encodeURIComponent(classstructureId)}/attributes`,
      {
        method: 'POST',
        body: JSON.stringify(input),
      }
    );
  },

  updateClassificationAttribute(
    classstructureId: string,
    attributeId: string,
    input: Partial<ClassSpec>
  ): Promise<ClassSpec> {
    return request<ClassSpec>(
      `/classifications/${encodeURIComponent(classstructureId)}/attributes/${encodeURIComponent(attributeId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(input),
      }
    );
  },

  deleteClassificationAttribute(
    classstructureId: string,
    attributeId: string
  ): Promise<void> {
    return request<void>(
      `/classifications/${encodeURIComponent(classstructureId)}/attributes/${encodeURIComponent(attributeId)}`,
      {
        method: 'DELETE',
      }
    );
  },

  getAssetSpecifications(
    siteId: string,
    assetId: string
  ): Promise<InstanceSpecificationResponse> {
    return request<InstanceSpecificationResponse>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}/specifications`
    );
  },

  updateAssetSpecifications(
    siteId: string,
    assetId: string,
    payload: { classstructure_id?: string | null; specs?: SpecValueItem[] }
  ): Promise<InstanceSpecificationResponse> {
    return request<InstanceSpecificationResponse>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}/specifications`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      }
    );
  },

  getLocationSpecifications(
    siteId: string,
    locationId: string
  ): Promise<InstanceSpecificationResponse> {
    return request<InstanceSpecificationResponse>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}/specifications`
    );
  },

  updateLocationSpecifications(
    siteId: string,
    locationId: string,
    payload: { classstructure_id?: string | null; specs?: SpecValueItem[] }
  ): Promise<InstanceSpecificationResponse> {
    return request<InstanceSpecificationResponse>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}/specifications`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      }
    );
  },

  // ---- Master Attribute Catalog (ASSETATTRIBUTE Dictionary) ------------------

  listMasterAttributes(params?: {
    org_id?: string;
    site_id?: string;
    data_type?: string;
    status?: string;
    search?: string;
  }): Promise<AssetAttribute[]> {
    const sp = new URLSearchParams();
    if (params?.org_id) sp.set('org_id', params.org_id);
    if (params?.site_id) sp.set('site_id', params.site_id);
    if (params?.data_type) sp.set('data_type', params.data_type);
    if (params?.status) sp.set('status', params.status);
    if (params?.search) sp.set('search', params.search);
    const qs = sp.toString();
    return request<AssetAttribute[]>(`/attributes${qs ? `?${qs}` : ''}`);
  },

  getMasterAttribute(attributeId: string): Promise<AssetAttribute> {
    return request<AssetAttribute>(`/attributes/${encodeURIComponent(attributeId)}`);
  },

  createMasterAttribute(
    input: Partial<AssetAttribute> & { attribute_id: string; description: string }
  ): Promise<AssetAttribute> {
    return request<AssetAttribute>('/attributes', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateMasterAttribute(
    attributeId: string,
    input: Partial<AssetAttribute>
  ): Promise<AssetAttribute> {
    return request<AssetAttribute>(`/attributes/${encodeURIComponent(attributeId)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteMasterAttribute(attributeId: string): Promise<void> {
    return request<void>(`/attributes/${encodeURIComponent(attributeId)}`, {
      method: 'DELETE',
    });
  },

  searchAttributeInstances(
    attributeId: string,
    params?: {
      min_num?: number;
      max_num?: number;
      aln_match?: string;
      exact_aln?: string;
      site_id?: string;
      entity_type?: 'ASSET' | 'LOCATION' | 'ALL';
    }
  ): Promise<AttributeInstancesSearchResult> {
    const sp = new URLSearchParams();
    if (params?.min_num !== undefined) sp.set('min_num', String(params.min_num));
    if (params?.max_num !== undefined) sp.set('max_num', String(params.max_num));
    if (params?.aln_match) sp.set('aln_match', params.aln_match);
    if (params?.exact_aln) sp.set('exact_aln', params.exact_aln);
    if (params?.site_id) sp.set('site_id', params.site_id);
    if (params?.entity_type) sp.set('entity_type', params.entity_type);
    const qs = sp.toString();
    return request<AttributeInstancesSearchResult>(
      `/attributes/${encodeURIComponent(attributeId)}/instances${qs ? `?${qs}` : ''}`
    );
  },

  // ==========================================================================
  // Meters & Condition Monitoring API (METER, METERGROUP, MEASUREPOINT)
  // ==========================================================================

  listMeters(params?: {
    meter_type?: string;
    status?: string;
    search?: string;
    org_id?: string;
    site_id?: string;
  }): Promise<Meter[]> {
    const sp = new URLSearchParams();
    if (params?.meter_type) sp.set('meter_type', params.meter_type);
    if (params?.status) sp.set('status', params.status);
    if (params?.search) sp.set('search', params.search);
    if (params?.org_id) sp.set('org_id', params.org_id);
    if (params?.site_id) sp.set('site_id', params.site_id);
    const qs = sp.toString();
    return request<Meter[]>(`/meters${qs ? `?${qs}` : ''}`);
  },

  getMeter(meterId: string): Promise<Meter> {
    return request<Meter>(`/meters/${encodeURIComponent(meterId)}`);
  },

  createMeter(input: Partial<Meter> & { meter_id: string; description: string }): Promise<Meter> {
    return request<Meter>('/meters', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateMeter(meterId: string, input: Partial<Meter>): Promise<Meter> {
    return request<Meter>(`/meters/${encodeURIComponent(meterId)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteMeter(meterId: string): Promise<void> {
    return request<void>(`/meters/${encodeURIComponent(meterId)}`, {
      method: 'DELETE',
    });
  },

  // ---- Meter Groups ----

  listMeterGroups(params?: { status?: string; search?: string }): Promise<MeterGroup[]> {
    const sp = new URLSearchParams();
    if (params?.status) sp.set('status', params.status);
    if (params?.search) sp.set('search', params.search);
    const qs = sp.toString();
    return request<MeterGroup[]>(`/meter-groups${qs ? `?${qs}` : ''}`);
  },

  getMeterGroup(groupId: string): Promise<MeterGroup> {
    return request<MeterGroup>(`/meter-groups/${encodeURIComponent(groupId)}`);
  },

  createMeterGroup(
    input: Partial<MeterGroup> & { group_id: string; description: string; meters?: any[] }
  ): Promise<MeterGroup> {
    return request<MeterGroup>('/meter-groups', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  addMeterToGroup(groupId: string, input: Partial<MeterInGroup> & { meter_id: string }): Promise<MeterGroup> {
    return request<MeterGroup>(`/meter-groups/${encodeURIComponent(groupId)}/meters`, {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  removeMeterFromGroup(groupId: string, meterId: string): Promise<void> {
    return request<void>(
      `/meter-groups/${encodeURIComponent(groupId)}/meters/${encodeURIComponent(meterId)}`,
      {
        method: 'DELETE',
      }
    );
  },

  deleteMeterGroup(groupId: string): Promise<void> {
    return request<void>(`/meter-groups/${encodeURIComponent(groupId)}`, {
      method: 'DELETE',
    });
  },

  // ---- Asset & Location Meters & Readings ----

  getAssetMeters(siteId: string, assetId: string): Promise<{ site_id: string; asset_id: string; asset_name: string; meters: AssetMeter[] }> {
    return request<{ site_id: string; asset_id: string; asset_name: string; meters: AssetMeter[] }>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}/meters`
    );
  },

  attachMeterToAsset(
    siteId: string,
    assetId: string,
    input: { meter_id?: string; group_id?: string; rollover_point?: number; initial_reading?: number; initial_reading_aln?: string; avg_calc_method?: string }
  ): Promise<{ site_id: string; asset_id: string; asset_name: string; meters: AssetMeter[] }> {
    return request<{ site_id: string; asset_id: string; asset_name: string; meters: AssetMeter[] }>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}/meters`,
      {
        method: 'POST',
        body: JSON.stringify(input),
      }
    );
  },

  recordAssetMeterReading(
    siteId: string,
    assetId: string,
    meterId: string,
    input: { reading_value?: number; reading_aln?: string; reading_date?: string; inspector_id?: string; workorder_id?: string; remarks?: string; is_rollover_manual?: boolean }
  ): Promise<MeterReadingResponse> {
    return request<MeterReadingResponse>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}/meters/${encodeURIComponent(meterId)}/readings`,
      {
        method: 'POST',
        body: JSON.stringify(input),
      }
    );
  },

  resetAssetMeter(
    siteId: string,
    assetId: string,
    meterId: string,
    input: { reset_type: 'OVERHAUL' | 'REPAIR' | 'REPLACE_METER'; new_initial_reading?: number; rollover_point?: number; remarks?: string }
  ): Promise<AssetMeter> {
    return request<AssetMeter>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}/meters/${encodeURIComponent(meterId)}/reset`,
      {
        method: 'POST',
        body: JSON.stringify(input),
      }
    );
  },

  getAssetMeterReadings(siteId: string, assetId: string, meterId: string, limit: number = 50): Promise<MeterReading[]> {
    return request<MeterReading[]>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}/meters/${encodeURIComponent(meterId)}/readings?limit=${limit}`
    );
  },

  detachMeterFromAsset(siteId: string, assetId: string, meterId: string): Promise<void> {
    return request<void>(
      `/assets/${encodeURIComponent(siteId)}/${encodeURIComponent(assetId)}/meters/${encodeURIComponent(meterId)}`,
      {
        method: 'DELETE',
      }
    );
  },

  getLocationMeters(siteId: string, locationId: string): Promise<{ site_id: string; location_id: string; location_description?: string; meters: LocationMeter[] }> {
    return request<{ site_id: string; location_id: string; location_description?: string; meters: LocationMeter[] }>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}/meters`
    );
  },

  attachMeterToLocation(
    siteId: string,
    locationId: string,
    input: { meter_id?: string; group_id?: string; rollover_point?: number; initial_reading?: number; initial_reading_aln?: string; avg_calc_method?: string }
  ): Promise<{ site_id: string; location_id: string; location_description?: string; meters: LocationMeter[] }> {
    return request<{ site_id: string; location_id: string; location_description?: string; meters: LocationMeter[] }>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}/meters`,
      {
        method: 'POST',
        body: JSON.stringify(input),
      }
    );
  },

  recordLocationMeterReading(
    siteId: string,
    locationId: string,
    meterId: string,
    input: { reading_value?: number; reading_aln?: string; reading_date?: string; inspector_id?: string; remarks?: string }
  ): Promise<{ reading: MeterReading; location_meter: LocationMeter }> {
    return request<{ reading: MeterReading; location_meter: LocationMeter }>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}/meters/${encodeURIComponent(meterId)}/readings`,
      {
        method: 'POST',
        body: JSON.stringify(input),
      }
    );
  },

  detachMeterFromLocation(siteId: string, locationId: string, meterId: string): Promise<void> {
    return request<void>(
      `/locations/${encodeURIComponent(siteId)}/${encodeURIComponent(locationId)}/meters/${encodeURIComponent(meterId)}`,
      {
        method: 'DELETE',
      }
    );
  },

  // ---- Condition Monitoring / Measure Points ----

  listMeasurePoints(params?: {
    site_id?: string;
    asset_id?: string;
    location_id?: string;
    status?: string;
    search?: string;
  }): Promise<MeasurePoint[]> {
    const sp = new URLSearchParams();
    if (params?.site_id) sp.set('site_id', params.site_id);
    if (params?.asset_id) sp.set('asset_id', params.asset_id);
    if (params?.location_id) sp.set('location_id', params.location_id);
    if (params?.status) sp.set('status', params.status);
    if (params?.search) sp.set('search', params.search);
    const qs = sp.toString();
    return request<MeasurePoint[]>(`/measure-points${qs ? `?${qs}` : ''}`);
  },

  getMeasurePoint(pointId: string): Promise<MeasurePoint> {
    return request<MeasurePoint>(`/measure-points/${encodeURIComponent(pointId)}`);
  },

  createMeasurePoint(input: Partial<MeasurePoint> & { point_id: string; description: string; site_id: string; meter_id: string }): Promise<MeasurePoint> {
    return request<MeasurePoint>('/measure-points', {
      method: 'POST',
      body: JSON.stringify(input),
    });
  },

  updateMeasurePoint(pointId: string, input: Partial<MeasurePoint>): Promise<MeasurePoint> {
    return request<MeasurePoint>(`/measure-points/${encodeURIComponent(pointId)}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    });
  },

  deleteMeasurePoint(pointId: string): Promise<void> {
    return request<void>(`/measure-points/${encodeURIComponent(pointId)}`, {
      method: 'DELETE',
    });
  },

  listHazards(siteId?: string): Promise<Hazard[]> {
    const qs = siteId ? `?site_id=${encodeURIComponent(siteId)}` : '';
    return request<Hazard[]>(`/hazards${qs}`);
  },

  createHazard(input: Partial<Hazard> & { hazard_id: string; description: string; precaution_ids?: string[] }): Promise<Hazard> {
    return request<Hazard>('/hazards', { method: 'POST', body: JSON.stringify(input) });
  },

  listPrecautions(): Promise<Precaution[]> {
    return request<Precaution[]>('/precautions');
  },

  createPrecaution(input: { precaution_id: string; description: string; site_id?: string }): Promise<Precaution> {
    return request<Precaution>('/precautions', { method: 'POST', body: JSON.stringify(input) });
  },

  listTagOuts(): Promise<TagOut[]> {
    return request<TagOut[]>('/tag-outs');
  },

  createTagOut(input: { tagout_id: string; hazard_id: string; description: string; device?: string }): Promise<TagOut> {
    return request<TagOut>('/tag-outs', { method: 'POST', body: JSON.stringify(input) });
  },

  listSafetyPlans(siteId?: string): Promise<SafetyPlan[]> {
    const qs = siteId ? `?site_id=${encodeURIComponent(siteId)}` : '';
    return request<SafetyPlan[]>(`/safety-plans${qs}`);
  },

  createSafetyPlan(input: {
    safety_plan_id: string;
    site_id: string;
    description: string;
    document_id?: string | null;
    hazards?: Array<{ hazard_id: string; related_asset_id?: string; related_location_id?: string }>;
    tagouts?: Array<{ tagout_id: string; work_asset_id?: string; work_location_id?: string }>;
  }): Promise<SafetyPlan> {
    return request<SafetyPlan>('/safety-plans', { method: 'POST', body: JSON.stringify(input) });
  },

  applySafetyPlan(input: {
    entity_type: string;
    entity_id: string;
    safety_plan_id?: string;
    site_id?: string;
    asset_id?: string;
    location_id?: string;
  }): Promise<AppliedSafety> {
    return request<AppliedSafety>('/safety-plans/apply', { method: 'POST', body: JSON.stringify(input) });
  },

  getAppliedSafety(entityType: string, entityId: string): Promise<AppliedSafety> {
    return request<AppliedSafety>(`/applied-safety/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}`);
  },

  async uploadSafetyPlanPdf(planId: string, file: File): Promise<SafetyPlan> {
    const body = new FormData();
    body.append('file', file);
    const res = await fetch(`${API_BASE}/safety-plans/${encodeURIComponent(planId)}/document`, {
      method: 'POST',
      body,
    });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const payload = await res.json();
        detail = payload.detail || detail;
      } catch {
        /* keep status text */
      }
      throw new Error(typeof detail === 'string' ? detail : 'Could not attach the PDF');
    }
    return res.json();
  },

  async downloadBulkCsv(dataset: string, kind: 'export' | 'template', entityType?: string): Promise<void> {
    const params = new URLSearchParams();
    if (entityType) params.set('entity_type', entityType);
    const qs = params.toString();
    const res = await fetch(`${API_BASE}/bulk/${encodeURIComponent(dataset)}/${kind}${qs ? `?${qs}` : ''}`, {
      headers: compassxRequestHeaders(),
    });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const payload = await res.json();
        detail = payload.detail || detail;
      } catch {
        /* keep status text */
      }
      throw new Error(typeof detail === 'string' ? detail : 'Could not download the CSV file');
    }
    const blob = await res.blob();
    const disposition = res.headers.get('Content-Disposition') || '';
    const match = disposition.match(/filename="([^"]+)"/);
    const filename = match?.[1] || `${dataset}-${kind}.csv`;
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  },

  async importBulkCsv(
    dataset: string,
    file: File,
    entityType?: string,
  ): Promise<{ created: number; updated: number; skipped: number; errors: string[] }> {
    const params = new URLSearchParams();
    if (entityType) params.set('entity_type', entityType);
    const qs = params.toString();
    const body = new FormData();
    body.append('file', file);
    const res = await fetch(`${API_BASE}/bulk/${encodeURIComponent(dataset)}/import${qs ? `?${qs}` : ''}`, {
      method: 'POST',
      headers: compassxRequestHeaders(),
      body,
    });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const payload = await res.json();
        detail = payload.detail || detail;
      } catch {
        /* keep status text */
      }
      throw new Error(typeof detail === 'string' ? detail : 'Could not import the CSV file');
    }
    return res.json();
  },
};

export const apiClient = api;
