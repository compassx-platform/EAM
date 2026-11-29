import type { ReactNode } from 'react';

/** Text shown before or after an input. Empty values are ignored. */
export function fieldAffixText(source?: {
  inputPrefix?: string | null;
  input_prefix?: string | null;
  inputSuffix?: string | null;
  input_suffix?: string | null;
} | null): { prefix: string; suffix: string } {
  return {
    prefix: (source?.inputPrefix ?? source?.input_prefix ?? '').trim(),
    suffix: (source?.inputSuffix ?? source?.input_suffix ?? '').trim(),
  };
}

/** Unit or other fixed text beside a value. The typed value itself is unchanged. */
export function FieldAffix({
  prefix,
  suffix,
  children,
}: {
  prefix?: string | null;
  suffix?: string | null;
  children: ReactNode;
}) {
  const pre = (prefix || '').trim();
  const post = (suffix || '').trim();
  if (!pre && !post) return <>{children}</>;
  return (
    <div className={`flex w-full min-w-0 items-stretch ${pre ? 'field-affix-has-prefix' : ''} ${post ? 'field-affix-has-suffix' : ''}`}>
      {pre ? <span className="field-affix-label rounded-l-md border border-r-0">{pre}</span> : null}
      <div className="min-w-0 flex-1">{children}</div>
      {post ? <span className="field-affix-label rounded-r-md border border-l-0">{post}</span> : null}
    </div>
  );
}
