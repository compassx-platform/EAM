import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { InfoTooltip } from './InfoTooltip';

export function computeAnchoredDialogStyle(anchorY?: number, estimatedHeight: number = 380) {
  if (anchorY === undefined || anchorY === null) {
    return { top: 120, arrowTop: 40 };
  }

  const padding = 16;
  const viewportHeight = typeof window !== 'undefined' ? window.innerHeight : 800;
  const maxTop = Math.max(padding, viewportHeight - estimatedHeight - padding);

  // Center dialog around anchorY, clamped within viewport bounds
  const rawTop = anchorY - Math.min(60, estimatedHeight * 0.2);
  const clampedTop = Math.max(padding, Math.min(rawTop, maxTop));

  // Caret arrow points exactly to trigger button anchorY
  const rawArrow = anchorY - clampedTop;
  const clampedArrow = Math.max(16, Math.min(rawArrow, estimatedHeight - 24));

  return {
    top: clampedTop,
    arrowTop: clampedArrow,
  };
}

const BESIDE_WIDTH = 380;

/** Right beside the clicked button: on its right when there is room, otherwise on its left, and always in view. */
function placeBeside(button: DOMRect, height: number) {
  const gap = 14;
  const padding = 16;
  const center = button.top + button.height / 2;
  const width = Math.min(BESIDE_WIDTH, window.innerWidth - 2 * padding);
  const onRight = button.right + gap + width + padding <= window.innerWidth;
  const left = onRight ? button.right + gap : Math.max(padding, button.left - gap - width);
  const top = Math.max(padding, Math.min(center - 28, window.innerHeight - height - padding));
  const arrowTop = Math.max(12, Math.min(center - top - 7, height - 26));
  return { left, width, onRight, top, arrowTop };
}

interface AnchoredDialogProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  /** Explains the dialog when someone points at the icon next to its title. */
  info?: string;
  anchorY?: number;
  /** The clicked button. The dialog then opens right beside it instead of at a fixed place. */
  beside?: DOMRect | null;
  widthClass?: string;
  children: React.ReactNode;
}

export const AnchoredDialog: React.FC<AnchoredDialogProps> = ({
  isOpen,
  onClose,
  title,
  info,
  anchorY,
  beside,
  widthClass = 'w-[380px]',
  children,
}) => {
  const dialogRef = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);
  const place = beside ? placeBeside(beside, height) : null;
  const { top, arrowTop } = place || computeAnchoredDialogStyle(anchorY, 400);

  // Beside a button, the place depends on the real height, which changes while lists load
  useLayoutEffect(() => {
    const node = dialogRef.current;
    if (!isOpen || !beside || !node) return;
    const measure = () => setHeight(node.offsetHeight);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [isOpen, beside]);

  // Outside click dismissal & Escape key
  useEffect(() => {
    if (!isOpen) return;
    const handleMouseDown = (e: MouseEvent) => {
      if (dialogRef.current && !dialogRef.current.contains(e.target as Node)) {
        onClose();
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('mousedown', handleMouseDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleMouseDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      ref={dialogRef}
      style={place ? { top: `${top}px`, left: `${place.left}px`, width: `${place.width}px` } : { top: `${top}px` }}
      className={`fixed z-50 ${place ? '' : `right-[340px] ${widthClass}`} rounded-xl border border-gray-200 bg-white shadow-2xl transition-all duration-150 animate-in fade-in zoom-in-95`}
    >
      {/* Pointer Notch pointing toward the inspector trigger button */}
      <div
        style={{ top: `${arrowTop}px` }}
        className={`pointer-events-none absolute h-3.5 w-3.5 rotate-45 border-gray-200 bg-white shadow-xs ${
          place?.onRight ? '-left-[7px] border-b border-l' : '-right-[7px] border-r border-t'
        }`}
      />

      {/* Header */}
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
        <div className="flex items-center gap-1.5">
          <h3 className="text-xs font-bold uppercase tracking-wider text-gray-700">
            {title}
          </h3>
          {info && <InfoTooltip text={info} />}
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700 transition-colors"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Body with live controls */}
      <div className="max-h-[calc(100vh-180px)] overflow-y-auto p-4 space-y-4">
        {children}
      </div>
    </div>
  );
};
