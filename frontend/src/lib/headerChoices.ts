import { api } from '../api/client';
import { bindFieldChoices } from '../components/forms/formUtils';
import type { EntityField } from '../types';
import { tickFields } from './headerFields';

/**
 * The choices that tick boxes can print, by field name. They are the ones people see in the
 * form of the entity: a form can hold choices of its own, follow a shared list, or hide some.
 * When the form leads nowhere, such as to a list that was deleted, the field's own choices count.
 * A field without any choices has an empty list.
 */
export async function headerChoices(entityType: string, fields: EntityField[]): Promise<Record<string, string[]>> {
  const choices: Record<string, string[]> = {};
  const offered = tickFields(fields).filter((field) => {
    if (field.field_type !== 'boolean') return true;
    choices[field.field_name] = ['Yes', 'No'];
    return false;
  });
  if (offered.length === 0) return choices;

  const { layout } = await api.getForm(entityType);
  const sources = offered.map((field) => {
    const item = layout.find((entry) => (entry.fieldName ?? entry.field_name) === field.field_name);
    const { options, optionsList } = bindFieldChoices({ options: item?.options, optionsList: item?.optionsList ?? item?.options_list }, field);
    return { name: field.field_name, options: options?.length ? options : field.select_options ?? [], optionsList, hidden: new Set(item?.hiddenOptions ?? item?.hidden_options) };
  });
  const keys = [...new Set(sources.map((source) => source.optionsList).filter((key): key is string => Boolean(key)))];
  const lists = keys.length > 0 ? (await api.resolveLists(keys)).resolved : {};
  for (const { name, options, optionsList, hidden } of sources) {
    const shared = optionsList ? lists[optionsList] : undefined;
    const labels = shared ? shared.items.map((item) => (typeof item === 'string' ? item : item.label)) : options;
    choices[name] = labels.filter((label) => label && !hidden.has(label));
  }
  return choices;
}
