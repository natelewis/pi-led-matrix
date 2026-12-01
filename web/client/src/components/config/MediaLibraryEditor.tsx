import { type ReactNode, useEffect, useState } from 'react';
import { Film, Image as ImageIcon, Trash2, Upload } from 'lucide-react';
import { api } from '@/api/client';
import {
  Badge,
  Button,
  ConfirmDialog,
  Field,
  Input,
  useToast,
} from '@/components/ui';
import { ImageUploadCropper } from '@/components/config/ImageUploadCropper';
import { VideoUploadCropper } from '@/components/config/VideoUploadCropper';
import type { UploadedImageMeta, UploadedVideoMeta } from '@/types/matrix';

type MediaKind = 'image' | 'video';
type MediaFile = UploadedImageMeta & { duration?: number | null };

export interface MediaLibraryEditorProps {
  kind: MediaKind;
  open: boolean;
  fileName: string;
  pixelWidth: number;
  pixelHeight: number;
  ledDots: boolean;
  onSelectFile: (file: string) => void;
  onEffectsChanged?: () => void;
  onApiError?: (err: unknown) => boolean;
  libraryFooter?: ReactNode;
}

export function MediaLibraryEditor({
  kind,
  open,
  fileName,
  pixelWidth,
  pixelHeight,
  ledDots,
  onSelectFile,
  onEffectsChanged,
  onApiError,
  libraryFooter,
}: MediaLibraryEditorProps) {
  const { notify } = useToast();
  const [tab, setTab] = useState<'library' | 'upload'>('library');
  const [files, setFiles] = useState<MediaFile[]>([]);
  const [loading, setLoading] = useState(false);
  const [deletingFile, setDeletingFile] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<{
    file: string;
    name: string;
  } | null>(null);

  const isVideo = kind === 'video';
  const plural = isVideo ? 'Videos' : 'Images';
  const singular = isVideo ? 'video' : 'image';

  useEffect(() => {
    if (!open) {
      setConfirmDelete(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    const req = isVideo ? api.effects.video.listFiles() : api.effects.image.listFiles();
    req
      .then((res) => {
        if (cancelled) return;
        setFiles(res.files);
        setTab(res.files.length === 0 ? 'upload' : 'library');
      })
      .catch((err) => {
        if (cancelled) return;
        setFiles([]);
        if (!onApiError?.(err)) {
          notify(
            'error',
            `Could not load ${singular} library`,
            err instanceof Error ? err.message : undefined
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, isVideo, singular, onApiError, notify]);

  const handleUploaded = (
    uploaded: UploadedImageMeta | UploadedVideoMeta,
    allFiles: MediaFile[]
  ) => {
    setFiles(allFiles);
    onSelectFile(uploaded.file);
    setTab('library');
    onEffectsChanged?.();
  };

  const handleConfirmDelete = async () => {
    if (!confirmDelete) return;
    const target = confirmDelete;
    setDeletingFile(target.file);
    try {
      const res = isVideo
        ? await api.effects.video.deleteFile(target.file)
        : await api.effects.image.deleteFile(target.file);
      setFiles(res.files);
      if (fileName === target.file) onSelectFile('');
      onEffectsChanged?.();
      notify('info', `Deleted ${singular}`, target.name);
      setConfirmDelete(null);
    } catch (err) {
      if (!onApiError?.(err)) {
        notify(
          'error',
          'Delete failed',
          err instanceof Error ? err.message : 'Unable to delete file.'
        );
      }
    } finally {
      setDeletingFile(null);
    }
  };

  return (
    <>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex rounded-xl border border-slate-800 bg-surface-950 p-1">
            <button
              type="button"
              onClick={() => setTab('library')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                tab === 'library'
                  ? 'bg-cyan-500/20 text-cyan-200 ring-1 ring-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {isVideo ? (
                <Film className="h-3.5 w-3.5" />
              ) : (
                <ImageIcon className="h-3.5 w-3.5" />
              )}
              Saved {plural} ({files.length})
            </button>
            <button
              type="button"
              onClick={() => setTab('upload')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                tab === 'upload'
                  ? 'bg-cyan-500/20 text-cyan-200 ring-1 ring-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Upload className="h-3.5 w-3.5" />
              Upload &amp; Smart Crop
            </button>
          </div>
          <Badge tone="neutral" className="font-mono">
            Target: {pixelWidth}×{pixelHeight}
          </Badge>
        </div>

        {tab === 'upload' ? (
          isVideo ? (
            <VideoUploadCropper
              targetWidth={pixelWidth}
              targetHeight={pixelHeight}
              ledDots={ledDots}
              onCancel={files.length > 0 ? () => setTab('library') : undefined}
              onUploaded={handleUploaded}
            />
          ) : (
            <ImageUploadCropper
              targetWidth={pixelWidth}
              targetHeight={pixelHeight}
              ledDots={ledDots}
              onCancel={files.length > 0 ? () => setTab('library') : undefined}
              onUploaded={handleUploaded}
            />
          )
        ) : (
          <div className="space-y-3">
            {loading ? (
              <p className="py-6 text-center text-xs text-slate-400">
                Loading {singular} library...
              </p>
            ) : files.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-800 bg-surface-950/60 p-6 text-center">
                <p className="text-xs text-slate-400">
                  No {plural.toLowerCase()} found in{' '}
                  <code>src/effects/{singular}/</code> or <code>_uploads/</code> yet.
                </p>
                <Button
                  variant="primary"
                  size="sm"
                  className="mt-3"
                  onClick={() => setTab('upload')}
                  leftIcon={<Upload className="h-3.5 w-3.5" />}
                >
                  Upload {isVideo ? 'a Video' : 'an Image'}
                </Button>
              </div>
            ) : (
              <div className="grid max-h-[260px] grid-cols-2 gap-2.5 overflow-y-auto pr-1 sm:grid-cols-3">
                {files.map((item) => {
                  const selected = fileName === item.file;
                  const sizeMatches =
                    item.width === pixelWidth && item.height === pixelHeight;
                  return (
                    <div
                      key={item.file}
                      onClick={() => onSelectFile(item.file)}
                      className={`group relative cursor-pointer overflow-hidden rounded-xl border transition-all ${
                        selected
                          ? 'border-cyan-400 bg-cyan-500/10 ring-1 ring-cyan-400/40'
                          : 'border-slate-800 bg-surface-950/80 hover:border-slate-600'
                      }`}
                    >
                      <div className="flex h-24 items-center justify-center bg-black p-1.5">
                        {isVideo ? (
                          <video
                            src={api.effects.video.previewUrl(item.file)}
                            muted
                            loop
                            playsInline
                            preload="metadata"
                            onMouseEnter={(e) => {
                              void e.currentTarget.play().catch(() => {});
                            }}
                            onMouseLeave={(e) => {
                              e.currentTarget.pause();
                            }}
                            className="max-h-full max-w-full object-contain"
                            style={{ imageRendering: 'pixelated' }}
                          />
                        ) : (
                          <img
                            src={api.effects.image.previewUrl(item.file)}
                            alt={item.name}
                            className="max-h-full max-w-full object-contain"
                            style={{ imageRendering: 'pixelated' }}
                          />
                        )}
                      </div>
                      <div className="space-y-1 p-2">
                        <div className="truncate font-mono text-[11px] text-slate-200">
                          {item.name}
                        </div>
                        <div className="flex items-center justify-between gap-1">
                          <div className="flex items-center gap-1">
                            {item.width && item.height ? (
                              <Badge
                                tone={sizeMatches ? 'emerald' : 'amber'}
                                className="font-mono text-[10px]"
                              >
                                {item.width}×{item.height}
                              </Badge>
                            ) : (
                              <Badge tone="neutral" className="text-[10px]">
                                {singular}
                              </Badge>
                            )}
                            {isVideo &&
                              typeof item.duration === 'number' &&
                              item.duration !== null && (
                                <span className="font-mono text-[10px] text-slate-400">
                                  {item.duration.toFixed(1)}s
                                </span>
                              )}
                          </div>
                          <button
                            type="button"
                            disabled={deletingFile === item.file}
                            title={`Delete ${item.name}`}
                            aria-label={`Delete ${item.name}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              setConfirmDelete({
                                file: item.file,
                                name: item.name,
                              });
                            }}
                            className="rounded p-1 text-slate-400 transition-colors hover:bg-rose-500/15 hover:text-rose-300 cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            <Field
              label="Selected File Path"
              description={`Relative to src/effects/${singular}/ (uploaded ${plural.toLowerCase()} live in _uploads/).`}
            >
              <Input
                value={fileName}
                placeholder={
                  isVideo
                    ? `_uploads/my_clip_${pixelWidth}x${pixelHeight}.mp4`
                    : `_uploads/my_photo_${pixelWidth}x${pixelHeight}.png`
                }
                onChange={(e) => onSelectFile(e.target.value)}
              />
            </Field>

            {libraryFooter}
          </div>
        )}
      </div>

      <ConfirmDialog
        open={Boolean(confirmDelete)}
        onClose={() => setConfirmDelete(null)}
        onConfirm={() => void handleConfirmDelete()}
        title={`Delete ${confirmDelete?.name ?? 'file'}?`}
        description={`This permanently removes ${confirmDelete?.file ?? 'this file'} from the active device. Any playlist entries referencing it will need another file selected.`}
        confirmLabel={`Delete ${isVideo ? 'Video' : 'Image'}`}
        danger
        loading={Boolean(deletingFile)}
      />
    </>
  );
}
