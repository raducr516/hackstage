export interface WorkspaceTab {
  key: string;
  to: string;
  label: string;
}

export const WORKSPACE_TABS: WorkspaceTab[] = [
  { key: "1", to: "/montaj", label: "Montaj" },
  { key: "2", to: "/detectare", label: "Detectare" },
  { key: "3", to: "/subtitrari", label: "Subtitrări" },
  { key: "4", to: "/livrare", label: "Livrare" },
  { key: "5", to: "/perete", label: "Perete" },
  { key: "6", to: "/setari", label: "Setări" },
  { key: "7", to: "/cifre", label: "Cifre" },
];

export const TAB_BY_KEY = new Map<string, WorkspaceTab>(
  WORKSPACE_TABS.map((tab) => [tab.key, tab]),
);

/** Întoarce `true` dacă focusul e într-un câmp de editare unde tastele rapide nu trebuie să fure tastarea. */
export function isEditableTarget(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  return Boolean(el.isContentEditable);
}

/** Verifică dacă există un dialog modal deschis (fără a număra dialogul de taste rapide când e necesar). */
export function hasOpenModal(excludeTestId?: string): boolean {
  if (typeof document === "undefined") return false;
  const dialogs = document.querySelectorAll('[role="dialog"][aria-modal="true"]');
  for (const dlg of dialogs) {
    if (excludeTestId && dlg.getAttribute("data-testid") === excludeTestId) continue;
    return true;
  }
  return false;
}
