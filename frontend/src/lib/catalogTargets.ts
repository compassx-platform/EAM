/** Catalogs a reference field can point at. Other targets are entity types. */
export const CATALOG_TARGETS: Array<{ value: string; label: string }> = [
  { value: 'asset', label: 'Asset' },
  { value: 'classification', label: 'Classification' },
  { value: 'company', label: 'Company' },
  { value: 'person', label: 'Person' },
  { value: 'person_group', label: 'Person group' },
];

export function catalogLabel(target: string): string {
  return CATALOG_TARGETS.find((item) => item.value === target)?.label || target;
}
