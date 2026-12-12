// Utilitare pentru „Adaugă un unghi” și „Trimite o filmare” (contract 0.12.0 §10).
import {
  RIGHTS_LABEL,
  type Angle,
  type Rights,
  type Source,
  type Upload,
  type UploadStatus,
} from "@/lib/contract";
import type { Tone } from "@/components/StatusBadge";
import { num } from "@/lib/format";

export const UPLOAD_STATUS_TONE: Record<UploadStatus, Tone> = {
  uploading: "accent",
  checking: "accent",
  aligning: "accent",
  aligned: "ok",
  same_picture: "warn",
  refused: "bad",
  added: "ok",
};

export const UPLOAD_ANGLE_OPTIONS: { value: Angle; label: string }[] = [
  { value: "unknown", label: "Detectare automată" },
  { value: "wide", label: "Plan larg" },
  { value: "medium", label: "Plan mediu" },
  { value: "closeup", label: "Prim-plan" },
  { value: "crowd", label: "Public" },
  { value: "aerial", label: "Aerian" },
];

export const UPLOAD_RIGHTS_OPTIONS: { value: Rights; label: string; hint: string }[] = [
  {
    value: "own",
    label: RIGHTS_LABEL.own,
    hint: "Filmare proprie — intră în montaj și poate fi descărcată și livrată.",
  },
  {
    value: "written_consent",
    label: RIGHTS_LABEL.written_consent,
    hint: "Acord scris de la autor — intră în montaj și poate fi livrată.",
  },
  {
    value: "organizer_preview",
    label: RIGHTS_LABEL.organizer_preview,
    hint: "Doar previzualizare — blochează descărcarea, partajarea și intrarea în kit.",
  },
];

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes == null || !Number.isFinite(bytes) || bytes < 0) return "–";
  if (bytes >= 1_000_000_000) return `${num(bytes / 1_000_000_000, 2)} GB`;
  if (bytes >= 1_000_000) return `${num(bytes / 1_000_000, 1)} MB`;
  if (bytes >= 1_000) return `${num(bytes / 1_000, 0)} KB`;
  return `${Math.round(bytes)} octeți`;
}

export function uploadProgressPct(u: Upload): number | null {
  if (!u.bytes_total || u.bytes_total <= 0) return null;
  return Math.max(0, Math.min(100, Math.round((u.bytes_received / u.bytes_total) * 100)));
}

export function sourceNameById(sources: Source[], id: string | null | undefined): string | null {
  if (!id) return null;
  return sources.find((s) => s.id === id)?.name ?? null;
}

export function defaultNameFromFile(fileName: string): string {
  return fileName.replace(/\.[^/.]+$/, "").replace(/[_-]+/g, " ").trim();
}
