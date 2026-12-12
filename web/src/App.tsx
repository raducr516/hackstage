import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate, Outlet, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { LinkBanner, TopBar } from "@/components/TopBar";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { ShortcutsDialog } from "@/components/ShortcutsDialog";
import { Livrare } from "@/pages/Livrare";
import { Setari } from "@/pages/Setari";
import { Phone } from "@/pages/Phone";
import { Detectare } from "@/pages/detectare/Detectare";
import { Subtitrari } from "@/pages/Subtitrari";
import { Cifre } from "@/pages/Cifre";
import { Perete } from "@/pages/perete/Perete";
import { Montaj } from "@/pages/montaj/Montaj";
import { programTarget } from "@/lib/derive";
import { useProjectorFullscreen } from "@/lib/fullscreen";
import { hasOpenModal, isEditableTarget, TAB_BY_KEY } from "@/lib/hotkeys";
import { connect } from "@/lib/live";
import { useGreffier } from "@/store/state";

function stepSelectedClip(delta: 1 | -1): void {
  const store = useGreffier.getState();
  const state = store.state;
  if (!state || state.clips.length === 0) return;
  // Ordinea din panoul „Clipurile serii”: cel mai nou sus.
  const ordered = [...state.clips].reverse();
  const current = programTarget(state, store.selectedClipId, store.selectedMomentId).clip;
  const idx = current ? ordered.findIndex((c) => c.id === current.id) : 0;
  const nextIdx = Math.max(0, Math.min(ordered.length - 1, (idx < 0 ? 0 : idx) + delta));
  const next = ordered[nextIdx];
  if (next && next.id !== current?.id) {
    store.selectClip(next.id);
  }
}

function Workspace() {
  const navigate = useNavigate();
  const location = useLocation();
  const fullscreen = useProjectorFullscreen();
  const [shortcutsOpen, setShortcutsOpen] = useState(false);

  useEffect(() => connect(), []);

  const closeShortcuts = useCallback(() => setShortcutsOpen(false), []);
  const openShortcuts = useCallback(() => setShortcutsOpen(true), []);

  const pathRef = useRef(location.pathname);
  const fullscreenRef = useRef(fullscreen);
  const shortcutsOpenRef = useRef(shortcutsOpen);
  pathRef.current = location.pathname;
  fullscreenRef.current = fullscreen;
  shortcutsOpenRef.current = shortcutsOpen;

  // Listener global în faza capture (montat o singură dată pe Workspace, fără curse la schimbarea rutei):
  // 1) blochează scurgerea tastelor rapide (A/R/M/J/K/F/1–7) către Program/Timeline când un dialog modal e deschis;
  // 2) păstrează tastarea normală în câmpuri editabile și tasta Escape pentru închiderea dialogurilor.
  useEffect(() => {
    const onKeyCapture = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (isEditableTarget(e.target)) return;

      const key = e.key;
      const lower = key.toLowerCase();

      if (hasOpenModal()) {
        if (key === "Escape") return;
        if (key === "?" && shortcutsOpenRef.current) {
          e.preventDefault();
          e.stopPropagation();
          setShortcutsOpen(false);
          return;
        }
        // Oprește orice scurtătură de o singură tastă (inclusiv A, R, M) cât timp un dialog modal e deschis.
        if (key.length === 1) {
          e.preventDefault();
          e.stopPropagation();
        }
        return;
      }

      if (e.repeat) return;

      if (key === "?") {
        e.preventDefault();
        e.stopPropagation();
        setShortcutsOpen((cur) => !cur);
        return;
      }

      const tab = TAB_BY_KEY.get(key);
      if (tab) {
        e.preventDefault();
        e.stopPropagation();
        if (pathRef.current !== tab.to) navigate(tab.to);
        return;
      }

      // Pe /perete, tasta F este gestionată exclusiv de modul ecran complet al peretelui (fără dublu F).
      if (lower === "f" && pathRef.current !== "/perete") {
        e.preventDefault();
        e.stopPropagation();
        void fullscreenRef.current.toggle();
        return;
      }

      if (pathRef.current === "/montaj") {
        if (lower === "j") {
          e.preventDefault();
          e.stopPropagation();
          stepSelectedClip(1);
          return;
        }
        if (lower === "k") {
          e.preventDefault();
          e.stopPropagation();
          stepSelectedClip(-1);
          return;
        }
      }
    };

    window.addEventListener("keydown", onKeyCapture, true);
    return () => window.removeEventListener("keydown", onKeyCapture, true);
  }, [navigate]);

  return (
    <div
      data-testid="workspace-root"
      data-fullscreen={fullscreen.isFullscreen ? "true" : "false"}
      className="flex h-full flex-col"
    >
      <TopBar
        isFullscreen={fullscreen.isFullscreen}
        onToggleFullscreen={() => void fullscreen.toggle()}
        onOpenShortcuts={openShortcuts}
      />
      <LinkBanner
        fullscreenPrompt={fullscreen.startupPrompt}
        fullscreenError={fullscreen.error}
        onEnterFullscreen={() => void fullscreen.enter()}
        onDismissFullscreenPrompt={fullscreen.dismissStartupPrompt}
        onClearFullscreenError={fullscreen.clearError}
      />
      <ErrorBoundary resetKey={location.pathname}>
        <Outlet />
      </ErrorBoundary>
      <ShortcutsDialog open={shortcutsOpen} onClose={closeShortcuts} />
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<Workspace />}>
        <Route path="/montaj" element={<Montaj />} />
        <Route path="/detectare" element={<Detectare />} />
        <Route path="/subtitrari" element={<Subtitrari />} />
        <Route path="/livrare" element={<Livrare />} />
        <Route path="/setari" element={<Setari />} />
        <Route path="/cifre" element={<Cifre />} />
        <Route path="/perete" element={<Perete />} />
      </Route>
      <Route path="/telefon" element={<Phone />} />
      <Route path="*" element={<Navigate to="/montaj" replace />} />
    </Routes>
  );
}
