import { useCallback, useEffect, useState } from "react";

export interface FullscreenControl {
  isFullscreen: boolean;
  startupPrompt: boolean;
  error: string | null;
  enter: () => Promise<boolean>;
  exit: () => Promise<void>;
  toggle: () => Promise<void>;
  dismissStartupPrompt: () => void;
  clearError: () => void;
}

/** Verifică dacă URL-ul cere pornirea pe tot ecranul (`?fullscreen=1` sau `?proiector=1`). */
export function wantsStartupFullscreen(search: string): boolean {
  const params = new URLSearchParams(search);
  const flag = params.get("fullscreen") ?? params.get("proiector");
  if (flag == null) return false;
  return flag !== "0" && flag.toLowerCase() !== "false";
}

function readNativeFullscreen(): boolean {
  return typeof document !== "undefined" && Boolean(document.fullscreenElement);
}

/**
 * Controlează modul pe tot ecranul al aplicației prin Fullscreen API nativ.
 * Nu declară niciodată `isFullscreen = true` dacă browserul respinge cererea.
 */
export function useProjectorFullscreen(): FullscreenControl {
  const [isFullscreen, setIsFullscreen] = useState<boolean>(readNativeFullscreen);
  const [startupPrompt, setStartupPrompt] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onFsChange = () => {
      const active = readNativeFullscreen();
      setIsFullscreen(active);
      if (active) {
        setStartupPrompt(false);
        setError(null);
      }
    };
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  const enter = useCallback(async (): Promise<boolean> => {
    setError(null);
    if (readNativeFullscreen()) {
      setIsFullscreen(true);
      setStartupPrompt(false);
      return true;
    }
    const el = document.documentElement;
    if (!el || typeof el.requestFullscreen !== "function") {
      setIsFullscreen(false);
      setError("Browserul nu permite modul pe tot ecranul de aici. Folosește F11.");
      return false;
    }
    try {
      await el.requestFullscreen();
      const active = readNativeFullscreen();
      setIsFullscreen(active);
      if (active) {
        setStartupPrompt(false);
        return true;
      }
      setError("Browserul nu a activat ecranul complet. Încearcă din nou sau apasă F11.");
      return false;
    } catch {
      setIsFullscreen(false);
      setError("Browserul a blocat ecranul complet. Apasă butonul sau folosește F11.");
      return false;
    }
  }, []);

  const exit = useCallback(async () => {
    setStartupPrompt(false);
    setError(null);
    if (document.fullscreenElement && typeof document.exitFullscreen === "function") {
      try {
        await document.exitFullscreen();
      } catch {
        // Ignorăm dacă documentul a ieșit deja din fullscreen.
      }
    }
    setIsFullscreen(readNativeFullscreen());
  }, []);

  const toggle = useCallback(async () => {
    if (readNativeFullscreen()) await exit();
    else await enter();
  }, [enter, exit]);

  const dismissStartupPrompt = useCallback(() => setStartupPrompt(false), []);
  const clearError = useCallback(() => setError(null), []);

  // La pornirea cu `?fullscreen=1` sau `?proiector=1`, încearcă Fullscreen API;
  // dacă browserul cere un gest explicit, afișează bara de pornire pe tot ecranul (fără a declara fals fullscreen).
  useEffect(() => {
    if (typeof window === "undefined") return;
    if (!wantsStartupFullscreen(window.location.search)) return;
    if (readNativeFullscreen()) return;
    const el = document.documentElement;
    if (el && typeof el.requestFullscreen === "function") {
      el.requestFullscreen()
        .then(() => {
          const active = readNativeFullscreen();
          setIsFullscreen(active);
          setStartupPrompt(!active);
        })
        .catch(() => {
          setIsFullscreen(false);
          setStartupPrompt(true);
        });
    } else {
      setStartupPrompt(true);
    }
  }, []);

  return {
    isFullscreen,
    startupPrompt,
    error,
    enter,
    exit,
    toggle,
    dismissStartupPrompt,
    clearError,
  };
}
