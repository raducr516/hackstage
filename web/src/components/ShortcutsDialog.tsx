import { useEffect } from "react";
import { Keyboard, X } from "lucide-react";

interface ShortcutItem {
  keys: string[];
  label: string;
}

interface ShortcutGroup {
  title: string;
  items: ShortcutItem[];
}

const GROUPS: ShortcutGroup[] = [
  {
    title: "Spații de lucru",
    items: [
      { keys: ["1"], label: "Montaj" },
      { keys: ["2"], label: "Detectare" },
      { keys: ["3"], label: "Subtitrări" },
      { keys: ["4"], label: "Livrare" },
      { keys: ["5"], label: "Perete" },
      { keys: ["6"], label: "Setări" },
      { keys: ["7"], label: "Cifre" },
    ],
  },
  {
    title: "Montaj",
    items: [
      { keys: ["A"], label: "Aprobă clipul din Program" },
      { keys: ["R"], label: "Respinge clipul din Program" },
      { keys: ["M"], label: "Marchează „Asta!” în jurnal" },
      { keys: ["J", "K"], label: "Clipul următor / anterior din listă" },
    ],
  },
  {
    title: "Proiector și afișare",
    items: [
      { keys: ["F"], label: "Ecran complet (intră / ieși)" },
      { keys: ["?"], label: "Arată sau ascunde tastele rapide" },
      { keys: ["Esc"], label: "Închide fereastra sau ieși din ecran complet" },
    ],
  },
];

export function ShortcutsDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="shortcuts-dialog-title"
      data-testid="shortcuts-dialog"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-6"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-2xl rounded-lg border border-rule bg-panel shadow-2xl">
        <header className="flex items-center justify-between border-b border-rule px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <Keyboard className="size-5 text-accent" />
            <h2 id="shortcuts-dialog-title" className="text-lg font-extrabold text-ink">
              Taste rapide
            </h2>
          </div>
          <button
            type="button"
            data-testid="shortcuts-dialog-close"
            onClick={onClose}
            aria-label="Închide lista tastelor rapide"
            className="rounded p-1.5 text-ink-soft transition-colors hover:bg-panel-2 hover:text-ink"
          >
            <X className="size-5" />
          </button>
        </header>

        <div className="grid grid-cols-1 gap-5 p-5 sm:grid-cols-2">
          {GROUPS.map((group) => (
            <section
              key={group.title}
              className="flex flex-col gap-2.5 rounded border border-rule bg-bg/60 p-4"
            >
              <h3 className="text-sm font-bold uppercase tracking-wide text-accent">
                {group.title}
              </h3>
              <ul className="flex flex-col gap-2">
                {group.items.map((item) => (
                  <li
                    key={item.label}
                    className="flex items-center justify-between gap-3 text-[14px] text-ink-soft"
                  >
                    <span>{item.label}</span>
                    <span className="flex shrink-0 items-center gap-1">
                      {item.keys.map((k) => (
                        <kbd
                          key={k}
                          className="min-w-7 rounded border border-rule bg-panel-2 px-2 py-0.5 text-center font-mono text-[13px] font-bold text-ink"
                        >
                          {k}
                        </kbd>
                      ))}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>

        <footer className="flex items-center justify-between border-t border-rule px-5 py-3 text-sm text-ink-muted">
          <span>Tastele rapide se opresc automat când scrii într-un câmp de text.</span>
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-rule bg-panel-2 px-3 py-1 font-semibold text-ink hover:border-accent/60 hover:text-accent"
          >
            Închide
          </button>
        </footer>
      </div>
    </div>
  );
}
