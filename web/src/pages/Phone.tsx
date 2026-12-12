import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowLeft, Check, Download, Film, Flame, Loader2, Lock, MessageSquare,
  Send, Sparkles, Volume2, VolumeX, X,
} from "lucide-react";
import { useGrefier } from "@/store/state";
import { approveClip, createMarker, mediaUrl, rejectClip, sendChat } from "@/lib/api";
import { StatusBadge } from "@/components/StatusBadge";
import {
  CLIP_STATUS_LABEL, clipMoment, momentTitle, RIGHTS_SHORT, STATUS_TONE,
} from "@/lib/derive";
import { duration, num, wallClock } from "@/lib/format";
import { RIGHTS_LABEL, type ChatReply, type ChatRequest, type Clip, type ClipStatus } from "@/lib/contract";
import { getConfiguredPhoneCode, normalizePhoneCode } from "@/lib/phoneLink";
import { cn } from "@/lib/utils";

const CHAT_ACTION_LABEL: Record<ChatReply["action"], string> = {
  recut: "Re-tăiere",
  restyle: "Stil",
  retext: "Text",
  new_moment: "Fază nouă",
  none: "Răspuns",
};

const CHAT_STATUS_LABEL: Record<ChatReply["status"], string> = {
  working: "în lucru",
  done: "gata",
  failed: "eșuat",
};

const CHAT_STATUS_TONE: Record<ChatReply["status"], "accent" | "ok" | "bad"> = {
  working: "accent",
  done: "ok",
  failed: "bad",
};

function orderPhoneClips(clips: Clip[]): Clip[] {
  const viewable: Clip[] = [];
  const rendering: Clip[] = [];
  for (let i = clips.length - 1; i >= 0; i--) {
    const c = clips[i];
    if (c.status === "rendering") rendering.push(c);
    else viewable.push(c);
  }
  return [...viewable, ...rendering];
}

function canSaveClip(clip: Clip): boolean {
  return clip.rights === "own" || clip.rights === "written_consent";
}

function PhoneCodeGate({
  expected,
  onUnlock,
}: {
  expected: string;
  onUnlock: (code: string) => void;
}) {
  const [input, setInput] = useState("");
  const [err, setErr] = useState<string | null>(null);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const norm = normalizePhoneCode(input);
    if (!norm || norm !== expected) {
      setErr("Codul nu se potrivește. Verifică codul scurt de lângă QR-ul de pe laptop.");
      return;
    }
    setErr(null);
    onUnlock(norm);
  };

  return (
    <main
      data-testid="phone-code-gate"
      className="mx-auto flex h-[100dvh] w-full max-w-[430px] flex-col items-center justify-center bg-bg px-6 text-ink"
    >
      <div className="w-full rounded-xl border border-rule bg-panel p-6 shadow-xl">
        <div className="flex items-center gap-2.5 text-accent">
          <Lock className="size-5" />
          <span className="text-base font-extrabold tracking-tight">Grefier · Telefon</span>
        </div>
        <h1 className="mt-3 text-xl font-extrabold">Introdu codul scurt</h1>
        <p className="mt-1.5 text-sm leading-relaxed text-ink-soft">
          Codul din adresă nu se potrivește. Scrie codul afișat pe laptop lângă codul QR.
        </p>

        <form onSubmit={handleSubmit} className="mt-4 flex flex-col gap-3">
          <input
            data-testid="phone-gate-input"
            type="text"
            autoComplete="off"
            autoCapitalize="characters"
            value={input}
            onChange={(e) => {
              setInput(e.target.value);
              if (err) setErr(null);
            }}
            placeholder="Ex. K7M4P2"
            className="tabular min-h-12 w-full rounded-lg border border-rule bg-bg px-3.5 font-mono text-lg font-bold tracking-widest text-ink uppercase placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
          {err && (
            <p data-testid="phone-gate-error" className="text-sm text-bad">
              {err}
            </p>
          )}
          <button
            type="submit"
            data-testid="phone-gate-submit"
            className="min-h-12 w-full rounded-lg bg-accent px-4 text-base font-extrabold text-accent-ink hover:brightness-105"
          >
            Deschide fluxul
          </button>
        </form>
      </div>
    </main>
  );
}

function PhoneSlide({
  clip,
  active,
  soundOn,
  onToggleSound,
  onDecide,
  busy,
  decisionNote,
}: {
  clip: Clip;
  active: boolean;
  soundOn: boolean;
  onToggleSound: () => void;
  onDecide: (clip: Clip, action: "approve" | "reject") => void;
  busy: boolean;
  decisionNote: string | null;
}) {
  const state = useGrefier((s) => s.state);
  const moment = clipMoment(state, clip);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [broken, setBroken] = useState(false);
  const [reasonExpanded, setReasonExpanded] = useState(false);
  const [saveNote, setSaveNote] = useState<string | null>(null);

  const src = mediaUrl(clip.files.final);
  const poster = mediaUrl(clip.files.poster);
  const isPreviewOnly = clip.rights === "organizer_preview";
  const allowSave = canSaveClip(clip);
  const isRendering = clip.status === "rendering";
  const showVideo = !!src && !broken && !isRendering;

  useEffect(() => {
    setBroken(false);
  }, [clip.id, src]);

  // Controlează redarea și sunetul pe slide-ul activ.
  useEffect(() => {
    const v = videoRef.current;
    if (!v || !showVideo) return;
    v.muted = !soundOn;
    if (active) {
      v.play().catch(() => {
        // Autoplay cu sunet poate fi blocat înainte de gestul utilizatorului.
      });
    } else {
      v.pause();
    }
  }, [active, soundOn, showVideo]);

  const title = momentTitle(moment, clip);
  const score = moment?.score_total ?? null;
  const confidence = moment?.confidence ?? null;
  const reason = moment?.reason || clip.texts.post_text || "Clip pregătit automat din seară.";
  const locked = clip.status === "sent";
  const isApproved = clip.status === "approved";
  const isRejected = clip.status === "rejected";

  const handleSave = () => {
    if (!allowSave) return;
    if (!src || broken || state?.clock.mode === "example") {
      setSaveNote(
        state?.clock.mode === "example"
          ? "Mod exemplu: fișierul MP4 e disponibil pe serverul live."
          : "Fișierul clipului nu este încă disponibil pe server.",
      );
      setTimeout(() => setSaveNote(null), 2600);
      return;
    }
    const a = document.createElement("a");
    a.href = src;
    a.download = `${clip.id}.mp4`;
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  return (
    <section
      data-testid="phone-slide"
      data-clip-id={clip.id}
      data-rights={clip.rights}
      data-status={clip.status}
      className="relative flex h-[100dvh] w-full shrink-0 snap-start items-center justify-center overflow-hidden bg-bg"
    >
      {/* Fundal video 9:16 pe tot ecranul */}
      {showVideo ? (
        <video
          ref={videoRef}
          data-testid="phone-video"
          src={src}
          poster={poster ?? undefined}
          playsInline
          loop
          muted={!soundOn}
          controlsList={isPreviewOnly ? "nodownload noplaybackrate" : undefined}
          disablePictureInPicture={isPreviewOnly}
          onContextMenu={isPreviewOnly ? (e) => e.preventDefault() : undefined}
          onError={() => setBroken(true)}
          onClick={onToggleSound}
          className="h-full w-full bg-bg object-contain"
        />
      ) : (
        <div
          data-testid="phone-video-fallback"
          className="flex h-full w-full flex-col items-center justify-center gap-3 bg-gradient-to-b from-panel to-bg px-6 pb-40 pt-16 text-center"
        >
          {isRendering ? (
            <>
              <Loader2 className="size-10 animate-spin text-accent" />
              <p className="text-lg font-extrabold text-ink">Se randează clipul…</p>
              <p className="max-w-xs text-sm text-ink-soft">
                Apare automat cu imagine și sunet imediat ce trece verificarea.
              </p>
            </>
          ) : (
            <>
              <Film className="size-10 text-ink-muted" />
              <p className="text-base font-bold text-ink">
                {state?.clock.mode === "example" ? "Previzualizare mod exemplu" : "Fișierul clipului nu e pe server"}
              </p>
              <p className="tabular text-sm text-ink-soft">
                {duration(clip.duration_s)} · {clip.width}×{clip.height}
              </p>
            </>
          )}
        </div>
      )}

      {/* Buton clar de sunet (activat la tap pe telefon) */}
      {showVideo && (
        <button
          type="button"
          data-testid="phone-sound-btn"
          aria-pressed={soundOn}
          aria-label={soundOn ? "Oprește sunetul" : "Pornește sunetul"}
          onClick={onToggleSound}
          className={cn(
            "absolute right-3 top-16 z-20 flex h-11 items-center gap-1.5 rounded-full px-3 text-sm font-bold shadow-lg backdrop-blur-xs transition-colors",
            soundOn
              ? "bg-ok/20 text-ok ring-1 ring-ok/60"
              : "bg-black/70 text-ink ring-1 ring-white/25",
          )}
        >
          {soundOn ? <Volume2 className="size-4" /> : <VolumeX className="size-4" />}
          <span>{soundOn ? "Sunet pornit" : "Fără sunet"}</span>
        </button>
      )}

      {/* Scrim jos peste video: scor, motiv, drepturi, Aprobă / Respinge / Salvează */}
      <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 h-[58%] bg-gradient-to-t from-black/95 via-black/75 to-transparent" />

      <div className="absolute inset-x-0 bottom-[74px] z-20 flex flex-col gap-2 px-3.5 pb-1">
        {/* Titlu + Scor */}
        <div className="flex items-end justify-between gap-3">
          <div className="min-w-0 flex-1">
            <h2 data-testid="phone-clip-title" className="truncate text-lg font-extrabold leading-tight text-ink">
              {title}
            </h2>
          </div>
          {score != null && (
            <div className="tabular flex shrink-0 items-baseline gap-1">
              <span
                data-testid="phone-clip-score"
                className={cn(
                  "text-2xl font-extrabold leading-none",
                  score >= 70 ? "text-accent" : "text-ink",
                )}
              >
                {score}
              </span>
              <span className="text-sm font-semibold text-ink-soft">/100</span>
            </div>
          )}
        </div>

        {/* Insigne: stare, încredere, drepturi, AI */}
        <div className="flex flex-wrap items-center gap-1.5 text-sm">
          <StatusBadge testId="phone-clip-status" tone={STATUS_TONE[clip.status]}>
            {CLIP_STATUS_LABEL[clip.status]}
          </StatusBadge>
          {confidence != null && (
            <span
              data-testid="phone-clip-confidence"
              className={cn(
                "tabular rounded-sm bg-black/55 px-2 py-0.5 text-[13px] font-semibold ring-1 ring-inset ring-white/15",
                confidence < 0.6 ? "text-warn" : "text-ink-soft",
              )}
            >
              încredere {num(confidence, 2)}
            </span>
          )}
          {isPreviewOnly ? (
            <StatusBadge
              testId="phone-preview-only"
              tone="warn"
              title={RIGHTS_LABEL[clip.rights]}
            >
              Doar previzualizare
            </StatusBadge>
          ) : (
            <span
              data-testid="phone-clip-rights"
              title={RIGHTS_LABEL[clip.rights]}
              className="rounded-sm bg-black/55 px-2 py-0.5 text-[13px] font-semibold text-ink-soft ring-1 ring-inset ring-white/15"
            >
              {RIGHTS_SHORT[clip.rights]}
            </span>
          )}
          <span
            data-testid="phone-ai-disclosure"
            className="rounded-sm bg-black/55 px-2 py-0.5 text-[13px] font-semibold text-ink-soft ring-1 ring-inset ring-white/15"
          >
            Montat automat cu AI
          </span>
        </div>

        {/* Motivul într-un rând (extensibil la tap) */}
        <button
          type="button"
          data-testid="phone-clip-reason"
          onClick={() => setReasonExpanded((v) => !v)}
          className="w-full text-left text-sm leading-snug text-ink-soft"
        >
          <span className={reasonExpanded ? "block whitespace-normal" : "block truncate"}>
            {reason}
          </span>
        </button>

        {/* Note / erori */}
        {(decisionNote || saveNote) && (
          <div
            data-testid="phone-clip-note"
            className="rounded bg-black/80 px-2.5 py-1.5 text-sm font-medium text-warn ring-1 ring-warn/40"
          >
            {decisionNote ?? saveNote}
          </div>
        )}

        {/* Butoane mari pentru degetul mare (min-h-12) */}
        <div className="mt-0.5 flex items-center gap-2">
          <button
            type="button"
            data-testid="phone-approve-btn"
            disabled={busy || locked || isApproved || isRendering}
            onClick={() => onDecide(clip, "approve")}
            className={cn(
              "flex min-h-12 flex-1 items-center justify-center gap-1.5 rounded-lg px-3 text-base font-extrabold transition-all",
              isApproved
                ? "bg-ok/20 text-ok ring-1 ring-inset ring-ok/50"
                : "bg-accent text-accent-ink hover:brightness-105 disabled:opacity-50",
            )}
          >
            <Check className="size-5 shrink-0" />
            <span>{isApproved ? "Aprobat" : "Aprobă"}</span>
          </button>

          <button
            type="button"
            data-testid="phone-reject-btn"
            disabled={busy || locked || isRejected || isRendering}
            onClick={() => onDecide(clip, "reject")}
            className={cn(
              "flex min-h-12 flex-1 items-center justify-center gap-1.5 rounded-lg px-3 text-base font-bold transition-all",
              isRejected
                ? "bg-bad/20 text-bad ring-1 ring-inset ring-bad/50"
                : "bg-panel/90 text-ink ring-1 ring-inset ring-rule hover:bg-panel-2 disabled:opacity-50",
            )}
          >
            <X className="size-5 shrink-0" />
            <span>{isRejected ? "Respins" : "Respinge"}</span>
          </button>

          {allowSave && (
            <button
              type="button"
              data-testid="phone-save-btn"
              onClick={handleSave}
              title={`Salvează (${RIGHTS_LABEL[clip.rights]})`}
              className="flex min-h-12 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-panel/90 px-3.5 text-sm font-bold text-ink ring-1 ring-inset ring-rule hover:border-accent hover:text-accent"
            >
              <Download className="size-4 shrink-0" />
              <span>Salvează</span>
            </button>
          )}
        </div>
      </div>
    </section>
  );
}

function PhoneChatDrawer({
  open,
  onClose,
  activeClip,
  onJumpToClip,
}: {
  open: boolean;
  onClose: () => void;
  activeClip: Clip | null;
  onJumpToClip: (clipId: string) => void;
}) {
  const state = useGrefier((s) => s.state);
  const addChatRequest = useGrefier((s) => s.addChatRequest);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  const requests = useMemo(() => state?.chat.requests ?? [], [state?.chat.requests]);
  const replies = useMemo(() => state?.chat.replies ?? [], [state?.chat.replies]);

  const repliesByReq = useMemo(() => {
    const map = new Map<string, ChatReply[]>();
    for (const r of replies) {
      const arr = map.get(r.request_id) ?? [];
      arr.push(r);
      map.set(r.request_id, arr);
    }
    return map;
  }, [replies]);

  const orphanReplies = useMemo(() => {
    const reqIds = new Set(requests.map((r) => r.id));
    return replies.filter((r) => !reqIds.has(r.request_id));
  }, [requests, replies]);

  useEffect(() => {
    if (!open) return;
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [open, requests.length, replies.length]);

  if (!open) return null;

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text || sending || !state) return;
    setSending(true);
    setNote(null);

    const payload = {
      text,
      clip_id: activeClip?.id ?? null,
      moment_id: activeClip?.moment_id ?? null,
    };

    if (state.clock.mode === "example") {
      const localReq: ChatRequest = {
        id: `chat-local-${Date.now()}`,
        text,
        clip_id: payload.clip_id,
        moment_id: payload.moment_id,
        created_at: new Date().toISOString(),
      };
      addChatRequest(localReq);
      setDraft("");
      setNote("Mod exemplu: cerere adăugată local.");
      setSending(false);
      return;
    }

    try {
      const res = await sendChat(payload);
      if ("fallback" in res) {
        const localReq: ChatRequest = {
          id: `chat-local-${Date.now()}`,
          text,
          clip_id: payload.clip_id,
          moment_id: payload.moment_id,
          created_at: new Date().toISOString(),
        };
        addChatRequest(localReq);
        setDraft("");
        setNote("Chatul serverului vine la A11.");
      } else {
        addChatRequest(res.request);
        setDraft("");
      }
    } catch (err) {
      setNote(err instanceof Error ? err.message : "Nu pot trimite mesajul.");
    } finally {
      setSending(false);
    }
  };

  return (
    <div
      data-testid="phone-chat-backdrop"
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/70 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Chat producător"
        data-testid="phone-chat-drawer"
        className="flex h-[74dvh] w-full max-w-[430px] flex-col rounded-t-2xl border-t border-rule bg-panel text-ink shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-rule px-4 py-3">
          <div className="flex items-center gap-2">
            <MessageSquare className="size-5 text-accent" />
            <h2 className="text-base font-extrabold">Chat cu Grefier</h2>
          </div>
          <button
            type="button"
            data-testid="phone-chat-close"
            onClick={onClose}
            aria-label="Închide chatul"
            className="rounded-lg p-1.5 text-ink-soft hover:bg-panel-2 hover:text-ink"
          >
            <X className="size-5" />
          </button>
        </div>

        <div ref={listRef} data-testid="phone-chat-list" className="flex-1 space-y-3 overflow-y-auto p-4">
          {requests.length === 0 && orphanReplies.length === 0 && (
            <p className="py-8 text-center text-sm text-ink-muted">
              Spune ce vrei schimbat la clip: „mai scurt”, „mai mult public”, „alt titlu”.
            </p>
          )}

          {requests.map((req) => {
            const reqReplies = repliesByReq.get(req.id) ?? [];
            return (
              <div key={req.id} className="space-y-2">
                <div
                  data-testid="phone-chat-request"
                  className="ml-8 rounded-xl rounded-br-sm bg-panel-2 px-3.5 py-2.5 text-sm text-ink ring-1 ring-rule"
                >
                  <p className="leading-snug">{req.text}</p>
                  <div className="mt-1 flex items-center justify-between gap-2 text-[13px] text-ink-muted">
                    <span>Tu</span>
                    <span className="tabular">{wallClock(req.created_at)}</span>
                  </div>
                </div>

                {reqReplies.map((rep) => (
                  <div
                    key={`${rep.request_id}-${rep.created_at}-${rep.status}`}
                    data-testid="phone-chat-reply"
                    className="mr-6 rounded-xl rounded-bl-sm bg-bg px-3.5 py-2.5 text-sm text-ink ring-1 ring-rule"
                  >
                    <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                      <StatusBadge tone={CHAT_STATUS_TONE[rep.status]}>
                        {CHAT_ACTION_LABEL[rep.action]} · {CHAT_STATUS_LABEL[rep.status]}
                      </StatusBadge>
                      {rep.clip_id && (
                        <button
                          type="button"
                          data-testid="phone-chat-clip-link"
                          onClick={() => {
                            onJumpToClip(rep.clip_id!);
                            onClose();
                          }}
                          className="rounded bg-panel-2 px-2 py-0.5 text-[13px] font-semibold text-accent hover:bg-accent/20"
                        >
                          Vezi clipul
                        </button>
                      )}
                    </div>
                    <p className="leading-snug text-ink-soft">{rep.text}</p>
                  </div>
                ))}
              </div>
            );
          })}

          {orphanReplies.map((rep) => (
            <div
              key={`orphan-${rep.request_id}-${rep.created_at}-${rep.status}`}
              data-testid="phone-chat-reply"
              className="mr-6 rounded-xl rounded-bl-sm bg-bg px-3.5 py-2.5 text-sm text-ink ring-1 ring-rule"
            >
              <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                <StatusBadge tone={CHAT_STATUS_TONE[rep.status]}>
                  {CHAT_ACTION_LABEL[rep.action]} · {CHAT_STATUS_LABEL[rep.status]}
                </StatusBadge>
                {rep.clip_id && (
                  <button
                    type="button"
                    data-testid="phone-chat-clip-link"
                    onClick={() => {
                      onJumpToClip(rep.clip_id!);
                      onClose();
                    }}
                    className="rounded bg-panel-2 px-2 py-0.5 text-[13px] font-semibold text-accent hover:bg-accent/20"
                  >
                    Vezi clipul
                  </button>
                )}
              </div>
              <p className="leading-snug text-ink-soft">{rep.text}</p>
            </div>
          ))}
        </div>

        {note && (
          <div data-testid="phone-chat-note" className="border-t border-rule bg-bg px-4 py-2 text-sm text-warn">
            {note}
          </div>
        )}

        <form onSubmit={handleSend} className="flex items-center gap-2 border-t border-rule bg-panel p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
          <input
            data-testid="phone-chat-input"
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Cere o schimbare la clip…"
            className="min-h-12 flex-1 rounded-lg border border-rule bg-bg px-3.5 text-sm text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
          <button
            type="submit"
            data-testid="phone-chat-send"
            disabled={sending || !draft.trim()}
            aria-label="Trimite"
            className="flex min-h-12 min-w-12 items-center justify-center rounded-lg border border-accent/60 bg-accent/20 px-3.5 text-accent hover:bg-accent/30 disabled:opacity-40"
          >
            <Send className="size-5" />
          </button>
        </form>
      </div>
    </div>
  );
}

/** Pagina de telefon (B8): coada ca flux vertical pe tot ecranul, Aprobă/Respinge, „Asta!” și chat. */
export function Phone() {
  const state = useGrefier((s) => s.state);
  const link = useGrefier((s) => s.link);
  const apply = useGrefier((s) => s.apply);
  const addLocalMarker = useGrefier((s) => s.addLocalMarker);
  const [searchParams, setSearchParams] = useSearchParams();

  // Validare cod scurt ?k= (când există cod configurat și parametrul din URL nu se potrivește).
  const configuredCode = getConfiguredPhoneCode();
  const urlCode = searchParams.get("k");
  const [unlocked, setUnlocked] = useState(false);
  const needsCodeGate =
    !unlocked &&
    !!configuredCode &&
    urlCode !== null &&
    normalizePhoneCode(urlCode) !== configuredCode;

  const clips = useMemo(() => orderPhoneClips(state?.clips ?? []), [state?.clips]);
  const deepLinkClipId = searchParams.get("clip");

  const feedRef = useRef<HTMLDivElement | null>(null);
  const [activeIndex, setActiveIndex] = useState(0);
  const [soundOn, setSoundOn] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);

  // Notificare „Clip nou gata” când intră un clip ready/review în timp ce utilizatorul e pe alt clip.
  const seenReadyRef = useRef<Set<string> | null>(null);
  const [newReadyClipId, setNewReadyClipId] = useState<string | null>(null);

  // Gărzi Aprobă/Respinge per (startedAt, clipId).
  const decideInFlightRef = useRef<Set<string>>(new Set());
  const [busyKeys, setBusyKeys] = useState<Record<string, boolean>>({});
  const [decisionNotes, setDecisionNotes] = useState<Record<string, string>>({});

  // Gărzi „Asta!”: 400 ms anti dublu-tap + AbortController la schimbare de seară.
  const astaInFlightRef = useRef(false);
  const astaLastMsRef = useRef(0);
  const astaAbortRef = useRef<AbortController | null>(null);
  const [astaNote, setAstaNote] = useState<{ text: string; tone: "ok" | "warn" } | null>(null);

  const startedAt = state?.clock.started_at ?? "";

  useEffect(() => {
    astaAbortRef.current?.abort();
    astaAbortRef.current = null;
    astaInFlightRef.current = false;
    setAstaNote(null);
    seenReadyRef.current = null;
    setNewReadyClipId(null);
  }, [startedAt]);

  useEffect(() => () => {
    astaAbortRef.current?.abort();
  }, []);

  const scrollToClip = useCallback(
    (clipId: string, behavior: ScrollBehavior = "smooth") => {
      const idx = clips.findIndex((c) => c.id === clipId);
      if (idx < 0) return;
      const el = feedRef.current;
      if (el) {
        const slide = el.querySelector<HTMLElement>(`[data-clip-id="${CSS.escape(clipId)}"]`);
        if (slide) {
          el.scrollTo({ top: slide.offsetTop, behavior });
        } else {
          el.scrollTo({ top: idx * el.clientHeight, behavior });
        }
      }
      setActiveIndex(idx);
      setNewReadyClipId(null);
    },
    [clips],
  );

  // Deep-link ?clip=<id>: sare direct la clipul cerut o singură dată când apare în listă.
  const appliedDeepLinkRef = useRef<string | null>(null);
  useEffect(() => {
    if (!deepLinkClipId || clips.length === 0) return;
    if (appliedDeepLinkRef.current === deepLinkClipId) return;
    if (!clips.some((c) => c.id === deepLinkClipId)) return;
    appliedDeepLinkRef.current = deepLinkClipId;
    scrollToClip(deepLinkClipId, "instant" as ScrollBehavior);
  }, [deepLinkClipId, clips, scrollToClip]);

  // Detectează clipuri noi ready/review sosite după încărcarea inițială.
  useEffect(() => {
    if (clips.length === 0) return;
    const readyIds = clips.filter((c) => c.status === "ready" || c.status === "review").map((c) => c.id);
    if (seenReadyRef.current === null) {
      seenReadyRef.current = new Set(readyIds);
      return;
    }
    const fresh = readyIds.find((id) => !seenReadyRef.current!.has(id));
    for (const id of readyIds) seenReadyRef.current.add(id);
    if (fresh) {
      const activeClip = clips[activeIndex];
      if (activeClip && activeClip.id !== fresh) {
        setNewReadyClipId(fresh);
      }
    }
  }, [clips, activeIndex]);

  const handleScroll = useCallback(() => {
    const el = feedRef.current;
    if (!el || el.clientHeight <= 0) return;
    const idx = Math.round(el.scrollTop / el.clientHeight);
    const clamped = Math.max(0, Math.min(clips.length - 1, idx));
    setActiveIndex(clamped);
    if (newReadyClipId && clips[clamped]?.id === newReadyClipId) {
      setNewReadyClipId(null);
    }
  }, [clips, newReadyClipId]);

  const handleDecide = useCallback(
    async (clip: Clip, action: "approve" | "reject") => {
      if (!state) return;
      const key = `${state.clock.started_at}::${clip.id}`;
      if (decideInFlightRef.current.has(key)) return;
      const targetStatus: ClipStatus = action === "approve" ? "approved" : "rejected";
      if (clip.status === targetStatus || clip.status === "sent" || clip.status === "rendering") return;

      if (state.clock.mode === "example") {
        apply({ type: "clip.updated", seq: -1, t: state.clock.now_t, data: { ...clip, status: targetStatus } });
        setDecisionNotes((prev) => ({ ...prev, [key]: "Mod exemplu: salvat doar pe ecran." }));
        return;
      }

      decideInFlightRef.current.add(key);
      setBusyKeys((prev) => ({ ...prev, [key]: true }));
      setDecisionNotes((prev) => {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      });

      const statusBefore = clip.status;
      try {
        const updated = await (action === "approve" ? approveClip(clip.id) : rejectClip(clip.id));
        const curState = useGrefier.getState().state;
        if (curState?.clock.started_at !== state.clock.started_at) return;
        const curClip = curState.clips.find((c) => c.id === clip.id);
        // WebSocket-ul e autoritar: aplicăm răspunsul HTTP doar dacă WS nu a schimbat deja starea.
        if (curClip && curClip.status === statusBefore) {
          apply({ type: "clip.updated", seq: -1, t: curState.clock.now_t, data: updated });
        }
      } catch (err) {
        const curState = useGrefier.getState().state;
        if (curState?.clock.started_at !== state.clock.started_at) return;
        setDecisionNotes((prev) => ({
          ...prev,
          [key]: err instanceof Error ? err.message : "Eroare la salvare.",
        }));
      } finally {
        decideInFlightRef.current.delete(key);
        setBusyKeys((prev) => {
          const next = { ...prev };
          delete next[key];
          return next;
        });
      }
    },
    [state, apply],
  );

  const handleAsta = useCallback(async () => {
    if (!state) return;
    const nowMs = Date.now();
    if (astaInFlightRef.current || nowMs - astaLastMsRef.current < 400) return;
    astaLastMsRef.current = nowMs;

    const eveningAtClick = state.clock.started_at;
    const t = state.clock.now_t;

    if (state.clock.mode === "example") {
      addLocalMarker(t, "Asta!");
      setAstaNote({ text: "Marcat local (mod exemplu)", tone: "ok" });
      return;
    }

    astaInFlightRef.current = true;
    const ctrl = new AbortController();
    astaAbortRef.current = ctrl;
    try {
      const res = await createMarker({ t, note: "Asta!" }, ctrl.signal);
      if (useGrefier.getState().state?.clock.started_at !== eveningAtClick) return;
      if ("fallback" in res) {
        addLocalMarker(t, "Asta!");
        setAstaNote({ text: "Marcat local!", tone: "ok" });
      } else {
        setAstaNote({ text: "Marcat!", tone: "ok" });
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (useGrefier.getState().state?.clock.started_at !== eveningAtClick) return;
      setAstaNote({
        text: err instanceof Error ? err.message : "Nu pot trimite marcajul.",
        tone: "warn",
      });
    } finally {
      if (astaAbortRef.current === ctrl) astaAbortRef.current = null;
      astaInFlightRef.current = false;
    }
  }, [state, addLocalMarker]);

  useEffect(() => {
    if (!astaNote) return;
    const timer = window.setTimeout(() => setAstaNote(null), 2600);
    return () => window.clearTimeout(timer);
  }, [astaNote]);

  if (needsCodeGate && configuredCode) {
    return (
      <PhoneCodeGate
        expected={configuredCode}
        onUnlock={(code) => {
          setUnlocked(true);
          const next = new URLSearchParams(searchParams);
          next.set("k", code);
          setSearchParams(next, { replace: true });
        }}
      />
    );
  }

  const activeClip = clips[activeIndex] ?? clips[0] ?? null;
  const chatCount = (state?.chat.requests.length ?? 0) + (state?.chat.replies.length ?? 0);
  const linkLabel =
    link !== "open"
      ? "serverul nu răspunde"
      : state?.clock.mode === "live"
        ? "live"
        : "exemplu";
  const linkTone = link !== "open" ? "bad" : state?.clock.mode === "live" ? "ok" : "neutral";

  return (
    <main
      data-testid="space-Telefon"
      className="relative mx-auto h-[100dvh] w-full max-w-[430px] overflow-hidden bg-bg text-ink"
    >
      {/* Overlay compact sus */}
      <header
        data-testid="phone-topbar"
        className="pointer-events-none absolute inset-x-0 top-0 z-30 flex flex-col gap-2 bg-gradient-to-b from-black/85 via-black/45 to-transparent px-3 pb-5 pt-2.5"
      >
        <div className="pointer-events-auto flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Link
              to="/montaj"
              data-testid="phone-back-montaj"
              title="Înapoi la Montaj"
              aria-label="Înapoi la Montaj"
              className="flex size-9 items-center justify-center rounded-full bg-black/60 text-ink-soft ring-1 ring-white/15 hover:text-ink"
            >
              <ArrowLeft className="size-4" />
            </Link>
            <StatusBadge testId="phone-link-badge" tone={linkTone}>
              {linkLabel}
            </StatusBadge>
          </div>

          <div className="flex items-center gap-2">
            <span
              data-testid="phone-counter"
              className="tabular rounded-full bg-black/60 px-2.5 py-1 text-sm font-bold text-ink ring-1 ring-white/15"
            >
              {clips.length > 0 ? `${Math.min(activeIndex + 1, clips.length)} / ${clips.length}` : "0 / 0"}
            </span>
            <button
              type="button"
              data-testid="phone-header-chat-btn"
              onClick={() => setChatOpen(true)}
              aria-label="Deschide chatul"
              className="relative flex size-9 items-center justify-center rounded-full bg-black/60 text-ink ring-1 ring-white/15 hover:text-accent"
            >
              <MessageSquare className="size-4" />
              {chatCount > 0 && (
                <span className="tabular absolute -right-1 -top-1 flex size-4 items-center justify-center rounded-full bg-panel-2 text-[11px] font-bold text-accent ring-1 ring-accent/60">
                  {chatCount}
                </span>
              )}
            </button>
          </div>
        </div>

        {/* Pilulă „Clip nou gata” când intră un clip nou pe alt slide */}
        {newReadyClipId && (
          <div className="pointer-events-auto flex justify-center">
            <button
              type="button"
              data-testid="phone-new-clip-pill"
              onClick={() => scrollToClip(newReadyClipId, "smooth")}
              className="flex items-center gap-1.5 rounded-full bg-panel px-3.5 py-1.5 text-sm font-bold text-accent shadow-lg ring-1 ring-accent/70"
            >
              <Sparkles className="size-4" />
              <span>Clip nou gata</span>
            </button>
          </div>
        )}
      </header>

      {/* Flux vertical snap pe tot ecranul */}
      <div
        ref={feedRef}
        data-testid="phone-feed"
        onScroll={handleScroll}
        className="h-[100dvh] w-full snap-y snap-mandatory overflow-y-auto overscroll-y-contain"
      >
        {clips.length === 0 ? (
          <div
            data-testid="phone-empty"
            className="flex h-[100dvh] flex-col items-center justify-center gap-3 px-6 pb-20 text-center"
          >
            <span className="text-xl font-extrabold text-accent">Grefier</span>
            <p className="text-base font-bold text-ink">Niciun clip încă</p>
            <p className="max-w-xs text-sm text-ink-soft">
              Apasă „Asta!” când se întâmplă ceva bun pe scenă. Clipurile gata apar aici automat.
            </p>
          </div>
        ) : (
          clips.map((clip, i) => {
            const key = `${startedAt}::${clip.id}`;
            return (
              <PhoneSlide
                key={clip.id}
                clip={clip}
                active={i === activeIndex}
                soundOn={soundOn}
                onToggleSound={() => setSoundOn((v) => !v)}
                onDecide={handleDecide}
                busy={!!busyKeys[key]}
                decisionNote={decisionNotes[key] ?? null}
              />
            );
          })
        )}
      </div>

      {/* Confirmare flotantă pentru „Asta!” */}
      {astaNote && (
        <div
          data-testid="phone-asta-note"
          className={cn(
            "pointer-events-none absolute inset-x-3.5 bottom-[74px] z-30 flex justify-center",
          )}
        >
          <span
            className={cn(
              "rounded-full px-3.5 py-1.5 text-sm font-bold shadow-lg ring-1",
              astaNote.tone === "ok"
                ? "bg-[#f97316] text-white ring-[#fdba74]/70"
                : "bg-panel text-warn ring-warn/60",
            )}
          >
            {astaNote.text}
          </span>
        </div>
      )}

      {/* Bara de jos permanentă: butonul mare „Asta!” + câmp compact de chat */}
      <div
        data-testid="phone-dock"
        className="absolute inset-x-0 bottom-0 z-30 flex items-center gap-2 border-t border-rule/80 bg-bg/95 px-3 py-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))] backdrop-blur-xs"
      >
        <button
          type="button"
          data-testid="phone-asta-btn"
          onClick={handleAsta}
          className="flex min-h-12 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-[#f97316] px-4 text-base font-extrabold text-white shadow-md ring-1 ring-inset ring-[#fdba74]/50 active:scale-[0.98]"
        >
          <Flame className="size-5 shrink-0" />
          <span>Asta!</span>
        </button>

        <button
          type="button"
          data-testid="phone-chat-open"
          onClick={() => setChatOpen(true)}
          className="flex min-h-12 min-w-0 flex-1 items-center justify-between gap-2 rounded-xl border border-rule bg-panel px-3.5 text-left text-sm text-ink-soft hover:border-accent/50 hover:text-ink"
        >
          <span className="truncate">Spune-i lui Grefier ce vrei…</span>
          <MessageSquare className="size-4 shrink-0 text-ink-muted" />
        </button>
      </div>

      {/* Sertarul de chat */}
      <PhoneChatDrawer
        open={chatOpen}
        onClose={() => setChatOpen(false)}
        activeClip={activeClip}
        onJumpToClip={(id) => scrollToClip(id, "smooth")}
      />
    </main>
  );
}
