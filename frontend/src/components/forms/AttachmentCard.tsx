import { useState } from 'react';
import { ExternalLink, FileText, Folder, X } from 'lucide-react';
import type { AttachedFile } from '../../types';

function formatFileSize(bytes: number): string {
  if (!bytes) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function extensionLabel(file: AttachedFile): string {
  const fromName = (file.name.split('.').pop() || '').toUpperCase();
  if (fromName && fromName !== file.name.toUpperCase() && fromName.length <= 5) return fromName;
  const type = (file.type || '').toLowerCase();
  if (type.includes('pdf')) return 'PDF';
  if (type.startsWith('text/')) return 'TXT';
  return 'FILE';
}

type PreviewKind = 'image' | 'pdf' | 'video' | 'other';

function previewKind(file: AttachedFile): PreviewKind {
  const type = (file.type || '').toLowerCase();
  const name = (file.name || '').toLowerCase();
  const url = (file.dataUrl || '').toLowerCase();
  if (type.startsWith('image/') || url.startsWith('data:image/') || /\.(png|jpe?g|gif|webp|bmp|svg)$/.test(name)) {
    return 'image';
  }
  if (type === 'application/pdf' || url.startsWith('data:application/pdf') || name.endsWith('.pdf')) {
    return 'pdf';
  }
  if (type.startsWith('video/') || url.startsWith('data:video/')) return 'video';
  return 'other';
}

function canEmbed(src: string): boolean {
  return src.startsWith('data:') || src.startsWith('http://') || src.startsWith('https://') || src.startsWith('/');
}

export function AttachmentCard({
  file,
  readOnly = false,
  onDescriptionChange,
  onRemove,
}: {
  file: AttachedFile;
  readOnly?: boolean;
  onDescriptionChange: (description: string) => void;
  onRemove?: () => void;
}) {
  const [imageFailed, setImageFailed] = useState(false);
  const kind = imageFailed ? 'other' : previewKind(file);
  const src = file.dataUrl || '';
  const showImage = kind === 'image' && Boolean(src);
  const showPdf = kind === 'pdf' && src.startsWith('data:');
  const showVideo = kind === 'video' && canEmbed(src);
  const isExternalLink = Boolean(file.urlName && src && !src.startsWith('/api') && !src.startsWith('data:'));
  const description = file.description || '';

  return (
    <div className="overflow-hidden rounded-md border border-gray-200 bg-white shadow-xs">
      {showImage && (
        <a href={src} target="_blank" rel="noopener noreferrer" className="block border-b border-gray-100 bg-gray-50">
          <img
            src={src}
            alt={file.name}
            onError={() => setImageFailed(true)}
            className="mx-auto max-h-36 w-full object-contain"
          />
        </a>
      )}
      {showPdf && (
        <embed src={src} type="application/pdf" title={file.name} className="h-36 w-full border-b border-gray-100 bg-gray-50" />
      )}
      {showVideo && (
        <video src={src} controls className="max-h-36 w-full border-b border-gray-100 bg-black" />
      )}

      <div className="flex items-start gap-2 px-2.5 py-2">
        {!showImage && !showPdf && !showVideo && (
          <div className="flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-md border border-gray-200 bg-gray-50 text-gray-500">
            <FileText className="h-4 w-4" />
            <span className="mt-0.5 font-mono text-[9px] font-semibold">{extensionLabel(file)}</span>
          </div>
        )}

        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="truncate text-xs font-medium text-gray-800" title={file.name}>
                {file.name}
              </div>
              <div className="mt-0.5 flex flex-wrap items-center gap-1.5">
                {file.fromDocModule && (
                  <span className="inline-flex items-center gap-1 rounded bg-gray-100 px-1.5 py-0.5 font-mono text-[9px] font-medium text-gray-700">
                    <Folder className="h-2.5 w-2.5 text-gray-500" />
                    {file.documentCode || 'Doc Library'}
                  </span>
                )}
                <span className="font-mono text-[10px] text-gray-400">{formatFileSize(file.size)}</span>
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              {src && (
                <a
                  href={src}
                  download={isExternalLink ? undefined : file.name}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={(e) => e.stopPropagation()}
                  className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium text-blue-600 hover:bg-blue-50"
                >
                  <span>{isExternalLink ? 'Open Link' : 'Download'}</span>
                  {isExternalLink && <ExternalLink className="h-2.5 w-2.5" />}
                </a>
              )}
              {!readOnly && onRemove && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onRemove();
                  }}
                  className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-600"
                  title="Remove file"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>

          {readOnly ? (
            description.trim() ? (
              <p className="mt-1.5 text-xs text-gray-700">{description}</p>
            ) : null
          ) : (
            <label className="mt-1.5 block">
              <span className="mb-0.5 block text-[10px] font-medium text-gray-500">Description</span>
              <input
                type="text"
                value={description}
                placeholder="Describe this attachment"
                aria-label={`Description for ${file.name}`}
                onClick={(e) => e.stopPropagation()}
                onChange={(e) => onDescriptionChange(e.target.value)}
                className="w-full rounded-md border border-gray-300 bg-white px-2 py-1 text-xs text-gray-900 placeholder:text-gray-400 focus:border-blue-600 focus:outline-none focus:ring-1 focus:ring-blue-600"
              />
            </label>
          )}
        </div>
      </div>
    </div>
  );
}
