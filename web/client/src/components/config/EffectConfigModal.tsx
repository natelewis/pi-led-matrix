import { useEffect, useMemo, useState } from 'react';
import { Check, Copy, Terminal } from 'lucide-react';
import { api } from '@/api/client';
import { Button, Field, Modal, useToast } from '@/components/ui';
import { EffectLivePreview } from '@/components/config/EffectLivePreview';
import { MediaLibraryEditor } from '@/components/config/MediaLibraryEditor';
import {
  buildInitialFieldValues,
  SchemaFieldsEditor,
  serializeFieldValues,
} from '@/components/config/SchemaFieldsEditor';
import { useCopyFeedback } from '@/hooks/useCopyFeedback';
import { buildEffectRunCommand } from '@/utils/cliCommand';
import type {
  EffectConfigPreset,
  EffectFieldValue,
  EffectMeta,
  FontMeta,
  PlaylistItem,
} from '@/types/matrix';

interface EffectConfigModalProps {
  open: boolean;
  item: PlaylistItem | null;
  effectMeta?: EffectMeta;
  fonts: string[];
  fontCatalog?: FontMeta[];
  pixelWidth: number;
  pixelHeight: number;
  ledDots: boolean;
  onEffectsChanged?: () => void;
  onFontsChanged?: (nextFonts: FontMeta[]) => void;
  onApiError?: (err: unknown) => boolean;
  onClose: () => void;
  onSave: (config?: Record<string, unknown>) => void;
}

function rgbToHex(r: number, g: number, b: number): string {
  const clamp = (n: number) => Math.max(0, Math.min(255, Math.round(n)));
  return (
    '#' +
    [clamp(r), clamp(g), clamp(b)]
      .map((c) => c.toString(16).padStart(2, '0'))
      .join('')
  );
}

/**
 * Seamlessly migrates legacy `{ messages: [...] }` marquee configs into the
 * declarative `content_mode: 'layers'` form shape when opened in the editor.
 */
function normalizeExistingConfig(
  effectId: string,
  raw: Record<string, unknown>,
  defaultFont: string
): Record<string, unknown> {
  if (
    effectId === 'marquee' &&
    Array.isArray(raw.messages) &&
    raw.messages.length > 0 &&
    !('content_mode' in raw) &&
    !('text' in raw) &&
    !('lines' in raw)
  ) {
    const rest = { ...raw };
    delete rest.messages;
    const lines = (raw.messages as Record<string, unknown>[]).map((m) => ({
      text: String(m.message ?? ''),
      font: String(m.font ?? defaultFont),
      size: m.font_size !== undefined ? Number(m.font_size) : 'auto',
      color: rgbToHex(Number(m.r ?? 255), Number(m.g ?? 255), Number(m.b ?? 255)),
      color_mode: 'solid',
      color2: '#ff4081',
      align: 'center',
      motion: 'scroll_left',
    }));
    return {
      ...rest,
      content_mode: 'layers',
      mode: 'scroll_left',
      lines,
    };
  }
  return raw;
}

export function EffectConfigModal({
  open,
  item,
  effectMeta,
  fonts,
  fontCatalog = [],
  pixelWidth,
  pixelHeight,
  ledDots,
  onEffectsChanged,
  onFontsChanged,
  onApiError,
  onClose,
  onSave,
}: EffectConfigModalProps) {
  const { notify } = useToast();
  const { copied: copiedCmd, copy: copyCommand } = useCopyFeedback();
  const schema = effectMeta?.configSchema ?? 'none';
  const configFields = useMemo(
    () => effectMeta?.configFields ?? [],
    [effectMeta]
  );
  const configPresets = useMemo(
    () => effectMeta?.configPresets ?? [],
    [effectMeta]
  );
  const hasPreview = Boolean(effectMeta?.hasPreview);
  const defaultFont = fonts[0] ?? 'dosis.ttf';

  const [localFontCatalog, setLocalFontCatalog] = useState<FontMeta[]>(fontCatalog);
  const [fileName, setFileName] = useState('');
  const [fieldValues, setFieldValues] = useState<Record<string, EffectFieldValue>>({});
  const [extraConfig, setExtraConfig] = useState<Record<string, unknown>>({});
  const [rawJson, setRawJson] = useState('{}');
  const [jsonError, setJsonError] = useState<string | null>(null);
  const [useRawMode, setUseRawMode] = useState(false);

  useEffect(() => {
    setLocalFontCatalog(fontCatalog);
  }, [fontCatalog]);

  // If modal opens for an effect with font fields and catalog is empty, fetch it
  useEffect(() => {
    if (!open || localFontCatalog.length > 0) return;
    const usesFonts = configFields.some(
      (f) =>
        f.type === 'font' ||
        (f.type === 'list' && f.itemFields?.some((sf) => sf.type === 'font'))
    );
    if (!usesFonts) return;
    let cancelled = false;
    api.fonts
      .list()
      .then((res) => {
        if (!cancelled) {
          setLocalFontCatalog(res.fonts);
          onFontsChanged?.(res.fonts);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          onApiError?.(err);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open, configFields, localFontCatalog.length, onFontsChanged, onApiError]);

  const liveConfigObject = useMemo<Record<string, unknown>>(() => {
    if (!item) return {};
    if (useRawMode || schema === 'none') {
      try {
        const parsed = JSON.parse(rawJson.trim() || '{}');
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
          return parsed as Record<string, unknown>;
        }
      } catch {
        return item.config ?? {};
      }
      return {};
    }
    if (schema === 'image') {
      return fileName.trim() ? { ...extraConfig, file: fileName.trim() } : {};
    }
    if (schema === 'video') {
      const merged = serializeFieldValues(configFields, fieldValues, extraConfig);
      if (fileName.trim()) {
        merged.file = fileName.trim();
      } else {
        delete merged.file;
      }
      return merged;
    }
    if (schema === 'fields') {
      return serializeFieldValues(configFields, fieldValues, extraConfig);
    }
    return {};
  }, [item, useRawMode, schema, rawJson, fileName, configFields, fieldValues, extraConfig]);

  const previewCommand = useMemo(() => {
    if (!item) return '';
    const cfg = Object.keys(liveConfigObject).length > 0 ? liveConfigObject : undefined;
    return buildEffectRunCommand({ effect: item.effect, config: cfg });
  }, [item, liveConfigObject]);

  useEffect(() => {
    if (!open || !item) return;
    setJsonError(null);
    const existing = normalizeExistingConfig(
      item.effect,
      item.config ?? {},
      defaultFont
    );
    setExtraConfig(existing);

    if (configFields.length > 0) {
      setFieldValues(buildInitialFieldValues(configFields, existing));
    } else {
      setFieldValues({});
    }

    if (schema === 'image' || schema === 'video') {
      setFileName(typeof existing.file === 'string' ? existing.file : '');
      setUseRawMode(false);
    } else if (schema === 'fields' && configFields.length > 0) {
      setUseRawMode(false);
    } else {
      setUseRawMode(true);
    }

    setRawJson(JSON.stringify(item.config ?? {}, null, 2));
  }, [open, item, schema, configFields, defaultFont]);

  if (!item) return null;

  const handleApplyPreset = (preset: EffectConfigPreset) => {
    const nextValues = buildInitialFieldValues(configFields, preset.config);
    setFieldValues(nextValues);
    setExtraConfig({});
    setJsonError(null);
    notify('info', `Applied "${preset.label}" preset`);
  };

  const handleApplyDiagnosticPatch = (patch: Record<string, unknown>) => {
    const merged = { ...liveConfigObject, ...patch };
    setFieldValues(buildInitialFieldValues(configFields, merged));
    if (useRawMode) {
      setRawJson(JSON.stringify(merged, null, 2));
    }
    setJsonError(null);
  };

  const handleFontsUpdated = (nextFonts: FontMeta[]) => {
    setLocalFontCatalog(nextFonts);
    onFontsChanged?.(nextFonts);
    onEffectsChanged?.();
  };

  const handleSave = () => {
    if (useRawMode || schema === 'none') {
      const trimmed = rawJson.trim();
      if (!trimmed || trimmed === '{}') {
        onSave(undefined);
        onClose();
        return;
      }
      try {
        const parsed = JSON.parse(trimmed);
        if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
          setJsonError('Effect config must be a JSON object.');
          return;
        }
        onSave(Object.keys(parsed).length > 0 ? parsed : undefined);
        onClose();
      } catch {
        setJsonError('Invalid JSON syntax.');
      }
      return;
    }

    if (schema === 'fields') {
      for (const field of configFields) {
        if (field.required) {
          const val = fieldValues[field.key];
          if (val === undefined || val === null || String(val).trim() === '') {
            setJsonError(`${field.label} is required.`);
            return;
          }
        }
      }
      const serialized = serializeFieldValues(configFields, fieldValues, extraConfig);
      onSave(Object.keys(serialized).length > 0 ? serialized : undefined);
      onClose();
      return;
    }

    if (schema === 'image' || schema === 'video') {
      const trimmed = fileName.trim();
      if (!trimmed) {
        setJsonError(`Enter a ${schema} filename.`);
        return;
      }
      if (schema === 'video' && configFields.length > 0) {
        const merged = serializeFieldValues(configFields, fieldValues, extraConfig);
        merged.file = trimmed;
        onSave(merged);
      } else {
        onSave({ ...extraConfig, file: trimmed });
      }
      onClose();
    }
  };

  const showTwoColumnPreview = hasPreview && schema === 'fields' && !useRawMode;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`Configure ${effectMeta?.label ?? item.effect}`}
      description={
        schema === 'none'
          ? 'Optional JSON config passed to this effect when it runs.'
          : effectMeta?.description
      }
      size={showTwoColumnPreview ? 'xl' : 'lg'}
      footer={
        <>
          {schema !== 'none' && (
            <Button
              variant="ghost"
              size="sm"
              className="mr-auto"
              onClick={() => {
                if (!useRawMode) {
                  setRawJson(JSON.stringify(liveConfigObject, null, 2));
                  setUseRawMode(true);
                  setJsonError(null);
                } else {
                  try {
                    const parsed = JSON.parse(rawJson.trim() || '{}');
                    if (
                      typeof parsed !== 'object' ||
                      parsed === null ||
                      Array.isArray(parsed)
                    ) {
                      setJsonError(
                        'Fix invalid JSON object before switching back to Form Editor.'
                      );
                      return;
                    }
                    const parsedObj = normalizeExistingConfig(
                      item.effect,
                      parsed as Record<string, unknown>,
                      defaultFont
                    );
                    setExtraConfig(parsedObj);
                    if (schema === 'image' || schema === 'video') {
                      if (typeof parsedObj.file === 'string') {
                        setFileName(parsedObj.file);
                      }
                      if (schema === 'video' && configFields.length > 0) {
                        setFieldValues(buildInitialFieldValues(configFields, parsedObj));
                      }
                    } else if (schema === 'fields') {
                      setFieldValues(buildInitialFieldValues(configFields, parsedObj));
                    }
                    setUseRawMode(false);
                    setJsonError(null);
                  } catch {
                    setJsonError(
                      'Fix invalid JSON syntax before switching back to Form Editor.'
                    );
                  }
                }
              }}
            >
              {useRawMode ? 'Switch to Form Editor' : 'Edit Raw JSON'}
            </Button>
          )}
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" onClick={handleSave}>
            Apply Effect Config
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {!useRawMode && (schema === 'image' || schema === 'video') && (
          <MediaLibraryEditor
            kind={schema}
            open={open}
            fileName={fileName}
            pixelWidth={pixelWidth}
            pixelHeight={pixelHeight}
            ledDots={ledDots}
            onSelectFile={(next) => {
              setFileName(next);
              setJsonError(null);
            }}
            onEffectsChanged={onEffectsChanged}
            onApiError={onApiError}
            libraryFooter={
              schema === 'video' && configFields.length > 0 ? (
                <SchemaFieldsEditor
                  heading="Playback Options"
                  fields={configFields}
                  values={fieldValues}
                  fontCatalog={localFontCatalog}
                  pixelHeight={pixelHeight}
                  onFontsChanged={handleFontsUpdated}
                  onChange={(key, val) => {
                    setFieldValues((prev) => ({ ...prev, [key]: val }));
                    setJsonError(null);
                  }}
                  onResetDefaults={() => {
                    setFieldValues(buildInitialFieldValues(configFields));
                    setJsonError(null);
                  }}
                />
              ) : undefined
            }
          />
        )}

        {!useRawMode && schema === 'fields' && configFields.length > 0 && (
          <div
            className={
              showTwoColumnPreview
                ? 'grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.12fr)] lg:items-start'
                : ''
            }
          >
            {showTwoColumnPreview && (
              <div className="lg:sticky lg:top-0">
                <EffectLivePreview
                  effectId={item.effect}
                  config={liveConfigObject}
                  pixelWidth={pixelWidth}
                  pixelHeight={pixelHeight}
                  defaultLedDots={ledDots}
                  onApplyPatch={handleApplyDiagnosticPatch}
                />
              </div>
            )}

            <SchemaFieldsEditor
              fields={configFields}
              values={fieldValues}
              presets={configPresets}
              fontCatalog={localFontCatalog}
              pixelHeight={pixelHeight}
              onFontsChanged={handleFontsUpdated}
              onApplyPreset={handleApplyPreset}
              onChange={(key, val) => {
                setFieldValues((prev) => ({ ...prev, [key]: val }));
                setJsonError(null);
              }}
              onResetDefaults={() => {
                setFieldValues(buildInitialFieldValues(configFields));
                setExtraConfig({});
                setJsonError(null);
              }}
            />
          </div>
        )}

        {(useRawMode || schema === 'none') && (
          <Field
            label="Effect Config JSON"
            description="Leave empty or {} for effects that need no extra parameters."
          >
            <textarea
              rows={8}
              value={rawJson}
              onChange={(e) => {
                setRawJson(e.target.value);
                setJsonError(null);
              }}
              spellCheck={false}
              className="w-full rounded-xl border border-slate-700/90 bg-surface-950 p-3 font-mono text-xs text-slate-100 focus:border-cyan-400 focus:outline-none focus:ring-2 focus:ring-cyan-400/20"
            />
          </Field>
        )}

        {jsonError && <p className="text-xs text-rose-400">{jsonError}</p>}

        {/* Terminal Command Preview */}
        <div className="space-y-1.5 rounded-xl border border-slate-800 bg-surface-950/90 p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-slate-400">
              <Terminal className="h-3.5 w-3.5 text-cyan-400" />
              Terminal Command
            </span>
            <Button
              variant="ghost"
              size="sm"
              onClick={async () => {
                const ok = await copyCommand(previewCommand);
                if (ok) {
                  notify('success', 'Copied terminal command');
                } else {
                  notify('error', 'Copy failed');
                }
              }}
              leftIcon={
                copiedCmd ? (
                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                ) : (
                  <Copy className="h-3.5 w-3.5" />
                )
              }
            >
              {copiedCmd ? 'Copied' : 'Copy'}
            </Button>
          </div>
          <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg bg-black/50 px-2.5 py-2 font-mono text-[11px] text-cyan-200">
            {previewCommand}
          </pre>
        </div>
      </div>
    </Modal>
  );
}
