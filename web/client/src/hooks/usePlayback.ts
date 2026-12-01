import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '@/api/client';
import type { PlaybackStatus } from '@/types/matrix';

interface UsePlaybackOptions {
  enabled: boolean;
  paused?: boolean;
  targetKey?: string;
  onUnauthorized?: (err: unknown) => boolean;
}

const DEFAULT_STATUS: PlaybackStatus = {
  running: false,
  managed: false,
  pid: null,
  status: 'stopped',
  mode: 'stopped',
  currentIndex: null,
  currentEffect: null,
  currentConfig: null,
  playlistLength: null,
  playlistDelay: null,
  startedAt: null,
  elapsedSeconds: 0,
  virtual: null,
};

function playbackStatusEqual(a: PlaybackStatus, b: PlaybackStatus): boolean {
  return (
    a.running === b.running &&
    a.managed === b.managed &&
    a.pid === b.pid &&
    a.status === b.status &&
    a.mode === b.mode &&
    a.currentIndex === b.currentIndex &&
    a.currentEffect === b.currentEffect &&
    a.playlistLength === b.playlistLength &&
    a.playlistDelay === b.playlistDelay &&
    a.startedAt === b.startedAt &&
    a.elapsedSeconds === b.elapsedSeconds &&
    a.virtual === b.virtual &&
    JSON.stringify(a.currentConfig) === JSON.stringify(b.currentConfig)
  );
}

export function usePlayback({
  enabled,
  paused = false,
  targetKey = 'local',
  onUnauthorized,
}: UsePlaybackOptions) {
  const [status, setStatus] = useState<PlaybackStatus>(DEFAULT_STATUS);
  const [busy, setBusy] = useState(false);
  const followUpTimerRef = useRef<number | null>(null);
  const inFlightRef = useRef(false);
  const epochRef = useRef(0);
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;
  const pausedRef = useRef(paused);
  pausedRef.current = paused;

  const clearFollowUpTimer = useCallback(() => {
    if (followUpTimerRef.current !== null) {
      window.clearTimeout(followUpTimerRef.current);
      followUpTimerRef.current = null;
    }
  }, []);

  const poll = useCallback(async () => {
    if (!enabledRef.current || pausedRef.current || inFlightRef.current) return;
    const epoch = epochRef.current;
    inFlightRef.current = true;
    try {
      const next = await api.playback.status();
      if (enabledRef.current && epoch === epochRef.current) {
        setStatus((prev) => (playbackStatusEqual(prev, next) ? prev : next));
      }
    } catch (err) {
      if (epoch === epochRef.current) {
        onUnauthorized?.(err);
      }
    } finally {
      inFlightRef.current = false;
    }
  }, [onUnauthorized]);

  useEffect(() => {
    epochRef.current += 1;
    inFlightRef.current = false;
    clearFollowUpTimer();
    setStatus(DEFAULT_STATUS);

    if (!enabled) {
      return;
    }

    void poll();
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void poll();
      }
    }, 1500);

    return () => {
      epochRef.current += 1;
      window.clearInterval(timer);
      clearFollowUpTimer();
    };
  }, [enabled, targetKey, poll, clearFollowUpTimer]);

  const runAction = useCallback(
    async (fn: () => Promise<PlaybackStatus>) => {
      const epoch = epochRef.current;
      setBusy(true);
      try {
        const next = await fn();
        if (enabledRef.current && epoch === epochRef.current) {
          setStatus((prev) => (playbackStatusEqual(prev, next) ? prev : next));
          clearFollowUpTimer();
          followUpTimerRef.current = window.setTimeout(() => {
            followUpTimerRef.current = null;
            void poll();
          }, 350);
        }
        return next;
      } catch (err) {
        if (epoch === epochRef.current) {
          onUnauthorized?.(err);
        }
        throw err;
      } finally {
        if (epoch === epochRef.current) {
          setBusy(false);
        }
      }
    },
    [onUnauthorized, poll, clearFollowUpTimer]
  );

  const start = useCallback(
    (opts?: { index?: number; effect?: string; config?: Record<string, unknown> }) =>
      runAction(() => api.playback.start(opts)),
    [runAction]
  );

  const stop = useCallback(
    () => runAction(() => api.playback.stop()),
    [runAction]
  );

  const next = useCallback(
    () => runAction(() => api.playback.next()),
    [runAction]
  );

  const jump = useCallback(
    (index: number) => runAction(() => api.playback.jump(index)),
    [runAction]
  );

  const playEffect = useCallback(
    (effect: string, config?: Record<string, unknown>) =>
      runAction(() => api.playback.playEffect(effect, config)),
    [runAction]
  );

  return {
    status,
    busy,
    refresh: poll,
    start,
    stop,
    next,
    jump,
    playEffect,
  };
}
