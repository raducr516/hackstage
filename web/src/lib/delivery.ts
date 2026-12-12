// Calcule pentru spațiul Livrare (B11): stări, drepturi, eligibilitate kit și export texte.
import { RIGHTS_LABEL, type Clip, type ClipStatus, type State } from "@/lib/contract";
import { clipMoment, momentTitle } from "@/lib/derive";
import { duration } from "@/lib/format";

export const DELIVERY_STATUS_ORDER: ClipStatus[] = [
  "approved",
  "ready",
  "review",
  "rendering",
  "sent",
  "rejected",
];

/** Drepturi care permit descărcarea, partajarea și intrarea în kitul serii. */
export function canExportClip(clip: Clip): boolean {
  return clip.rights === "own" || clip.rights === "written_consent";
}

/** Kitul serii conține exclusiv clipuri aprobate și cu drepturi care permit livrarea. */
export function isKitEligible(clip: Clip): boolean {
  return clip.status === "approved" && canExportClip(clip);
}

/** Clipuri aprobate dar blocate de eticheta „material organizator: doar previzualizare”. */
export function isApprovedButBlocked(clip: Clip): boolean {
  return clip.status === "approved" && !canExportClip(clip);
}

export function countClipsByStatus(clips: Clip[]): Record<ClipStatus, number> {
  const counts: Record<ClipStatus, number> = {
    rendering: 0,
    ready: 0,
    review: 0,
    approved: 0,
    rejected: 0,
    sent: 0,
  };
  for (const c of clips) counts[c.status] += 1;
  return counts;
}

export function ensureAiDisclosure(postText: string): string {
  const trimmed = postText.trim();
  if (!trimmed) return "Montat automat cu AI.";
  if (/montat automat cu ai/i.test(trimmed)) return trimmed;
  return `${trimmed}\nMontat automat cu AI.`;
}

export function formatKitTexts(clips: Clip[], state: State | null, eveningName: string): string {
  const eligible = clips.filter(isKitEligible);
  const header = `Kitul serii — ${eveningName}\nClipuri incluse: ${eligible.length}\n`;
  if (eligible.length === 0) return `${header}\nNiciun clip aprobat și permis pentru livrare.\n`;

  const blocks = eligible.map((clip, idx) => {
    const moment = clipMoment(state, clip);
    const title = momentTitle(moment, clip);
    const lines = [
      `${idx + 1}. ${title} (${duration(clip.duration_s)})`,
      `Drepturi: ${RIGHTS_LABEL[clip.rights]}`,
    ];
    if (clip.texts.top_text.trim()) lines.push(`Titlu pe imagine: ${clip.texts.top_text.trim()}`);
    if (clip.texts.name_band.trim()) lines.push(`Bandă nume: ${clip.texts.name_band.trim()}`);
    lines.push(`Text postare: ${ensureAiDisclosure(clip.texts.post_text)}`);
    return lines.join("\n");
  });

  return `${header}\n${blocks.join("\n\n---\n\n")}\n`;
}
