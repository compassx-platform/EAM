import { useRef, type ChangeEvent, type ReactNode } from 'react';
import { AlignCenter, AlignLeft, AlignRight, Bold, X } from 'lucide-react';
import type { FieldGroup } from '../../lib/headerFields';
import type { HeaderContent } from '../../types';

const MAX_IMAGE_BYTES = 1024 * 1024;
const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp'];
const FONT_SIZES = [7, 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28];

export const INPUT = 'mt-1 w-full rounded-md border border-gray-300 bg-white px-2 py-1.5 text-xs text-gray-900';

export function newId(kind: string): string {
  return `${kind}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function readImage(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

export function Choice({ active, title, onClick, children }: { active: boolean; title: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      title={title}
      aria-pressed={active}
      onClick={onClick}
      className={`flex flex-1 items-center justify-center rounded px-2 py-1 text-[11px] ${active ? 'bg-white font-semibold text-gray-900 shadow-sm' : 'text-gray-500 hover:text-gray-800'}`}
    >
      {children}
    </button>
  );
}

export function AlignChoice({ align, onChange }: { align: HeaderContent['align']; onChange: (align: HeaderContent['align']) => void }) {
  return (
    <div className="flex rounded-md bg-gray-100 p-0.5">
      <Choice active={align === 'left'} title="Align left" onClick={() => onChange('left')}><AlignLeft className="h-3.5 w-3.5" /></Choice>
      <Choice active={align === 'center'} title="Align center" onClick={() => onChange('center')}><AlignCenter className="h-3.5 w-3.5" /></Choice>
      <Choice active={align === 'right'} title="Align right" onClick={() => onChange('right')}><AlignRight className="h-3.5 w-3.5" /></Choice>
    </div>
  );
}

/** Opens the file picker and hands back a checked image. */
export function ImageButton({ className, children, onImage, onError }: {
  className: string;
  children: ReactNode;
  onImage: (image: string, name: string) => void;
  onError: (message: string) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);

  const choose = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (!IMAGE_TYPES.includes(file.type)) {
      onError('Choose a PNG, JPG, or WebP image.');
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      onError('An image can be up to 1 MB.');
      return;
    }
    try {
      onImage(await readImage(file), file.name);
    } catch {
      onError('The image could not be read.');
    }
  };

  return (
    <>
      <button type="button" title="PNG, JPG, or WebP, up to 1 MB" onClick={() => fileRef.current?.click()} className={className}>
        {children}
      </button>
      <input ref={fileRef} type="file" accept={IMAGE_TYPES.join(',')} onChange={(e) => void choose(e)} className="hidden" aria-label="Header image file" />
    </>
  );
}

/** A color swatch. The browser's own color picker opens on the first click. */
export function ColorInput({ label, value, unset, shown, fixed = false, onChange }: {
  label: string;
  value: string | undefined;
  /** What it is called while no color is picked, and the color drawn then. */
  unset: string;
  shown: string;
  /** Set when the color cannot be taken away. */
  fixed?: boolean;
  onChange: (value: string | undefined) => void;
}) {
  return (
    <div className="text-[11px] text-gray-500">
      {label}
      <div className="mt-1 flex items-center gap-1.5 rounded-md border border-gray-300 bg-white px-1.5 py-1">
        <input type="color" aria-label={label} value={value ?? shown} onChange={(e) => onChange(e.target.value)} className="h-5 w-7 cursor-pointer border-0 bg-transparent p-0" />
        {!value && <span className="text-xs text-gray-400">{unset}</span>}
        {value && !fixed && (
          <button type="button" title="Remove the color" onClick={() => onChange(undefined)} className="ml-auto rounded p-0.5 text-gray-400 hover:text-gray-700">
            <X className="h-3 w-3" />
          </button>
        )}
      </div>
    </div>
  );
}

export function SizeAndBold({ content, onChange }: { content: HeaderContent; onChange: (patch: Partial<HeaderContent>) => void }) {
  return (
    <div className="flex items-end gap-1.5">
      <label className="block flex-1 text-[11px] text-gray-500">
        Size
        <select value={content.font_pt ?? 10} onChange={(e) => onChange({ font_pt: Number(e.target.value) })} className={INPUT}>
          {FONT_SIZES.map((size) => <option key={size} value={size}>{size} pt</option>)}
        </select>
      </label>
      <button
        type="button"
        title="Bold"
        aria-pressed={Boolean(content.bold)}
        onClick={() => onChange({ bold: !content.bold })}
        className={`rounded-md border px-2 py-2 ${content.bold ? 'border-gray-400 bg-gray-100 text-gray-900' : 'border-gray-300 text-gray-400 hover:text-gray-700'}`}
      >
        <Bold className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

/** The words of a box, with fields, size, and weight. Give it a key, so each one starts fresh. */
export function TextControls({ content, fields, onChange }: {
  content: HeaderContent;
  fields: FieldGroup[];
  onChange: (patch: Partial<HeaderContent>) => void;
}) {
  const text = content.text || '';
  const boxRef = useRef<HTMLTextAreaElement>(null);
  /** Until someone clicks into the text, a field goes at the end of it. */
  const used = useRef(false);

  const addField = (insert: string) => {
    const box = boxRef.current;
    if (!box) return;
    const start = used.current ? box.selectionStart : text.length;
    const end = used.current ? box.selectionEnd : text.length;
    const caret = start + insert.length;
    onChange({ text: text.slice(0, start) + insert + text.slice(end) });
    requestAnimationFrame(() => {
      box.focus();
      box.setSelectionRange(caret, caret);
    });
  };

  return (
    <>
      <textarea
        ref={boxRef}
        value={text}
        onFocus={() => { used.current = true; }}
        onChange={(e) => onChange({ text: e.target.value })}
        rows={3}
        maxLength={500}
        aria-label="Header text"
        className={`${INPUT} resize-y`}
      />
      <select value="" onChange={(e) => addField(e.target.value)} aria-label="Add a field" className={INPUT}>
        <option value="" disabled hidden>Add a field</option>
        {fields.map(({ group, choices }) => (
          <optgroup key={group} label={group}>
            {choices.map((choice) => <option key={choice.insert} value={choice.insert}>{choice.label}</option>)}
          </optgroup>
        ))}
      </select>
      <SizeAndBold content={content} onChange={onChange} />
    </>
  );
}
