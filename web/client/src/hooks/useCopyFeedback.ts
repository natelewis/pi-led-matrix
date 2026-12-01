import { useCallback, useEffect, useRef, useState } from 'react';
import { copyToClipboard } from '@/utils/cliCommand';

/**
 * Copy-to-clipboard helper with automatic "copied" reset and unmount cleanup.
 */
export function useCopyFeedback(durationMs = 1800) {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const copy = useCallback(
    async (text: string): Promise<boolean> => {
      try {
        await copyToClipboard(text);
        setCopied(true);
        if (timerRef.current !== null) {
          window.clearTimeout(timerRef.current);
        }
        timerRef.current = window.setTimeout(() => {
          timerRef.current = null;
          setCopied(false);
        }, durationMs);
        return true;
      } catch {
        return false;
      }
    },
    [durationMs]
  );

  return { copied, copy };
}
