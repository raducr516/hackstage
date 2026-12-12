# continuare aplicatie plan gemini

**Viziune:** „A doua echipă de filmare” (Greffier + Regizor + Editor Social Media) în timp real pentru concerte, cluburi și festivaluri
**Stare:** Plan de arhitectură și execuție (fără cod, conform [HACKSTAGE Art. 5.2](hackstage-rules-2026-12-06.txt)) · **Data:** 9 decembrie 2026  
**Documente de referință:** [IDEI.md](IDEI.md) · [PLAN.md](PLAN.md) · [continuare aplicatie plan codex.md](continuare%20aplicatie%20plan%20codex.md) · [DESIGN.md](../DESIGN.md) · [PRODUCT.md](../PRODUCT.md)

---

## 1. De la montaj post-piesă la „a doua echipă de filmare” în timp real

Astăzi prototipul ([pipeline.py](../src/autodirector/pipeline.py)) lucrează după piesă: o piesă durează ~3 minute, abia după final intră în aplicație, iar procesarea la rece durează ~6 minute (~2,1–2,2× mai lent decât timpul real pe Mac-ul M5 testat: `369,5 s` adunate pe etape pentru `179 s` în [timings.json (179 s)](../out/sld_learn_to_fly/timings.json), respectiv `222 s` pentru `102 s` în [README.md](../README.md)). În plus, deciziile sunt orientate strict pe structura muzicală (stems + beat-uri), ceea ce înseamnă că momentele dintre piese — replicile artistului, glumele cu publicul, momentele de „aura farming” — nu sunt tratate ca material editorial de sine stătător.

Direcția nouă transformă aplicația într-un **greffier + regizor + editor social media care rulează continuu în timp ce concertul merge**:

- **Flux continuu, fără downtime:** camerele selectate din club sau festival și sunetul sălii intră permanent în laptop, într-un buffer circular pe disc; înregistrarea nu se oprește niciodată cât timp sistemul analizează, randează sau publică.
- **Unitatea de montaj devine momentul (nu piesa):** un moment poate fi o glumă între piese, un schimb cu cineva din primul rând, un gest tăcut de „aura farming”, o intrare în lumini/fum, o greșeală rezolvată cu umor, un drop muzical cu reacția sălii sau o tranziție vorbire → piesă.
- **Două moduri pe același motor** (răspunzând întrebării deschise din [IDEI.md](IDEI.md)):
  1. **Modul de bază (Post-Concert / Artist):** utilizatorul încarcă filmarea după show și primește piese, fancam-uri pe membru și — nou — momente virale inclusiv dintre piese, descărcabile separat, cu editor de subtitrări și chat cu regizorul.
  2. **Modul Studio (Live / Cluburi & Festivaluri):** aplicație locală instalată pe laptop (cu orchestrator „agentic” în fundal) care analizează continuu ultimele ~5 minute + memoria concertului, evaluează scorul de viralitate cu Claude și livrează clipuri verticale gata de postat în timp ce show-ul continuă.

| Tip de moment | Exemple concrete pe scenă | Semnale dominante |
|---|---|---|
| Replici & glume între piese | povești, roast amical, dedicații, punchlines de citat | vorbire + pauză de timing + râs/aplauze |
| Interacțiune cu publicul | fan chemat pe scenă, call-and-response, cadouri, steaguri, sala cântă singură | dialog + reacție sală + cameră de public / marginea scenei |
| „Aura farming” & momente vizuale | tăcere tensionată, privit direct în lentilă, urcat pe boxă, strobe/siluetă, mic-drop, expresii meme-able | pose/gest + contrast vizual + tăcere bruscă sau build-up + cadre-cheie |
| Vârfuri muzicale | drop, refren cântat de toată sala, solo scurt, notă lungă, fill exploziv | energie audio + beat/downbeat + reacție sală |
| Neprevăzute / „live magic” | pană tehnică rezolvată cu umor, string rupt, greșeală asumată | întrerupere bruscă de muzică + reacție spontană + râs |

---

## 2. Raportare față de planul lui Codex ([continuare aplicatie plan codex.md](continuare%20aplicatie%20plan%20codex.md))

Planul lui Codex rămâne nemodificat. Mai jos este delimitat explicit ce preluăm din el, ce modificăm/rafinăm pe baza codului și a constrângerilor reale de festival/platformă și ce adăugăm complet nou.

### A. Ce preluăm din planul lui Codex

1. **Unitatea de montaj = „momentul”**, care poate începe în timpul unei piese și se poate încheia în pauza de după ea (sau invers).
2. **Izolarea capturii față de analiză și randare:** câte un proces separat de captură per sursă, scriere în segmente decodabile independent (~2 s), index temporal local și **rezervare (pinning)** a segmentelor unui candidat până la export/respingere, astfel încât bufferul să nu șteargă materialul înainte de randare.
3. **Starea de „candidat deschis” + deduplicare pe ferestre suprapuse:** un moment care abia începe (setup-ul unei glume) rămâne deschis până la poantă și reacția sălii; propunerile din ferestre suprapuse sunt reunite pe timp și eveniment, fără dubluri.
4. **Separarea scorului de viralitate (0–100) de încrederea în observații (`confidence`):** scorul indică prioritatea editorială, încrederea indică dacă e sigur să meargă mai departe sau trebuie trimis la revizuire umană; calibrarea pragului se face ulterior comparând selecțiile cu un editor uman.
5. **Cele 5 diagnostice și îmbunătățiri concrete asupra prototipului actual**, verificate în cod și JSON-uri:
   - separarea randării de livrare față de randarea videoului de diagnostic ([render.py](../src/autodirector/render.py));
   - evaluarea vizibilității reale pe durata planului, inclusiv ocluzia de către alt muzician — exact problema de la `158,42–162,72 s` în [edl.json](../out/sld_learn_to_fly/edl.json) (33% detecție pe toboșar, ascuns de basist), mascată de `99,78%` în [verify.py](../scripts/verify.py) care sare peste cadrele fără detecție;
   - păstrarea replicilor dintre piese chiar fără beat detectat și validarea offline pe un concert înregistrat înainte de live ([director.py](../src/autodirector/director.py));
   - scriere atomică la randare (fișier temporar + validare durată/audio/video înainte de marcare ca livrabil), reparând riscul din [render.py](../src/autodirector/render.py) și [common.py](../src/autodirector/common.py) unde un decodor oprit devreme poate lăsa un MP4 trunchiat;
   - integrarea factorului de mărire (`upscale`, până la `2,415×` în [edl.json](../out/sld_learn_to_fly/edl.json)) în alegerea încadrării (trecere pe plan mediu când prim-planul depășește limita de claritate a camerei).
6. **Idempotență la publicare și degradare grațioasă:** stări explicite per clip, verificare înainte de retry după timeout pentru a evita postările duplicate; prioritate absolută pentru captură când CPU/GPU/rețeaua nu țin pasul; funcționare locală offline cu reluare din coadă când revine internetul.
7. **Separarea profilului de producție față de profilul HACKSTAGE** (Art. 5.2, Art. 9.1, Art. 9.5).

### B. Ce modificăm / corectăm față de ce a propus Codex — și DE CE

| Zonă | Ce propune Codex | Ce modificăm în acest plan |
|---|---|---|
| **1. Cauza latenței (3 min → 6 min)** | Eliminarea videoului de diagnostic din `render.py` (`106,92 s` / `76,82 s`). | **Arhitectură pe două viteze** (Tier 1 continuu ușor vs Tier 2 doar pe clipul candidat) + **VideoToolbox hardware** & **ANE/CoreML**. |
| **2. Fereastra de 5 minute** | Folosește ~5 minute atât ca retenție pe disc, cât și ca fereastră de context. | **3 orizonturi separate:** 3–5 min analiză activă + **15–30 min** ring buffer pe disc + **Show Memory** (~400–600 tokeni) de la minutul 0. |
| **3. „Aura farming” & momente non-verbale** | Jurnal predominant text + eșantionare periodică + opțional câteva cadre individuale. | **4 triggere vizuale locale** ($0 cost) + **Contact Sheets 2×2 / 3×2** event-driven către Claude (când există acord). |
| **4. Realitatea camerelor & audio în festival** | Presupune ISO pe camere + mix de sală și microfon de ambianță „opțional”. | Suport **NDI/SRT over Ethernet**, tratare explicită **PGM deja tăiat (`is_switched` + shot-boundary)** și **microfon de public esențial** (FOH taie sala). |
| **5. Publicarea pe social media** | Integrare directă pe o primă platformă, cu fallback manual. | **Scară pe 3 niveluri:** Instant Mobile Handoff (Ziua 1) → Draft-First API → Opt-in Auto-Post cu **Veto Countdown 30–60 s**. |
| **6. Puntea către HACKSTAGE (12–13 Dec)** | Roadmap unitar de produs pe 5 etape până la „probă de 2h în club”. | Separare strictă între **Pista A (HACKSTAGE: 12 ore + demo live 4 min conform regulamentului)** și **Pista B (Pilot Club & Festival)**. |

**Argumentarea detaliată pentru fiecare modificare:**

1. **De ce nu ajunge să scoatem `debug.mp4` din `render.py`:** în [timings.json (179 s)](../out/sld_learn_to_fly/timings.json), rularea la rece consumă ~370 s pe 179 s: `render` reprezintă doar ~29% (`106,92 s`), în timp ce **`detect` (`119,16 s`) + `instruments` (`51,09 s`) + `identities` (`47,07 s`) mănâncă `217,3 s` (~59%)**. Chiar tăind `render` la jumătate, pipeline-ul rămâne ~1,5× mai lent decât timpul real pe o singură cameră — imposibil pentru 2–4 camere live. Trecerea la **Tier 1 continuu ușor** (YOLO/Pose 2–4 fps pe ANE + MLX Whisper, fără RT-DETRv2 greu, fără OWLv2, fără DINOv2 global, fără Demucs continuu) + **Tier 2 doar pe cele 15–35 s ale clipului ales** cu `h264_videotoolbox` hardware rezolvă blocajul de la rădăcină, nu doar simptomul din randare.
2. **De ce decuplăm fereastra de 5 minute în 3 orizonturi:** (a) umorul de concert trăiește din **callback-uri / running gags** — dacă artistul face o glumă la minutul 10 cu un fan și revine la poantă la minutul 50, un context de doar 5 minute face ca Claude să nu înțeleagă de ce râde toată sala și să dea scor mic unui moment viral; **Show Memory** rezolvă asta cu ~400–600 tokeni; (b) dacă operatorul cere în chat *„taie momentul de acum 12 minute”*, un buffer pe disc de doar 5 min l-a șters deja — la 2 camere 1080p @ 12 Mbps, 30 de minute pe SSD ocupă doar **~5,4 GB**, un cost minuscul pentru o plasă de siguranță reală.
3. **De ce „aura farming” cere triggere vizuale locale + Contact Sheets (nu doar text sau cadre individuale):** un moment de „aura” (privit fix în lentilă, tăcere bruscă în strobe, expresie meme-able, gest sincron cu sala) nu lasă urme în transcript și nu se vede din `motion=high`. În același timp, să trimiți 10–14 imagini individuale la fiecare 30 s arde bugetul: în [calls.jsonl](../out/sld_learn_to_fly/hosted_vlm/calls.jsonl), 14 imagini au costat `~14.300` input tokens (`~$0,085`/apel → ~$10/oră la 120 apeluri!). Un **Contact Sheet 2×2 / 3×2** costă cât **o singură imagine (~1.000–1.500 tokeni)**, se trimite doar pe trigger (cost $0 în liniște) și îi arată lui Claude secvența completă `before → peak → reaction`.
4. **De ce tratăm explicit PGM-ul tăiat, NDI/SRT și facem microfonul de sală obligatoriu:** (a) un laptop nu are 6 intrări SDI fără un rack Thunderbolt scump, dar aproape orice regie (ATEM/vMix/OBS) scoate **NDI/SRT pe un singur cablu Ethernet** sau oferă PGM + 1–2 ISO; (b) pe un **PGM deja switch-uit**, tăieturile regizorului uman fac ca trackerul și [camera.py](../src/autodirector/camera.py) să creadă că subiectul „s-a teleportat”, generând pan-uri violente sau tăieturi la 0,2 s după o tăietură existentă — fără `is_switched` + shot-boundary detection montajul iese stricat; (c) mixul de consolă FOH are noise-gate pe microfoanele de scenă și **taie râsul și urletele publicului** — fără microfon de sală ratezi reacțiile și clipul sună „mort/de studio”.
5. **De ce publicarea are nevoie de 3 niveluri (nu direct API din prima):** TikTok blochează aplicațiile neauditate la *Inbox/Drafts* sau *Private*, iar Instagram Graph API necesită Meta App Review (săptămâni) + cont Business/Creator + hosting HTTPS public de unde Meta trage MP4-ul (nu acceptă simplu un fișier local). **Nivel 1 (Mobile Companion prin QR/push)** livrează din prima seară fără blocaje administrative și lasă social media managerul să pună trending sounds/tag-uri în 10 s; **Nivel 2 (Draft-First API)** elimină riscul de PR; **Nivel 3 (Auto-Post cu Veto Countdown 30–60 s)** oferă automatizare reală cu buton roșu de oprire.
6. **De ce separăm Pista A (HACKSTAGE) de Pista B (Pilot Club/Festival):** peste 3 zile aveți **12 ore efective** la HACKSTAGE, cu reguli eliminatorii ([Art. 5.2](hackstage-rules-2026-12-06.txt), Art. 9.1, 9.5, 10.2, 4.6, 5.8). Amestecarea roadmap-ului de festival pe săptămâni cu livrabilul de 12 ore riscă să vă lase la ora 20:00 cu infrastructură multi-cam neterminată și fără un demo cap-coadă conform regulamentului.

### C. Ce adăugăm complet nou față de planul lui Codex — și DE CE

7. **Arhitectura Desktop Daemon (orchestrator agentic headless) + Consolă locală + Mobile Companion**
   - *De ce:* în [IDEI.md](IDEI.md), Cristi a observat direct că Modul Studio nu mai poate fi o aplicație web (acces la captură video/audio, NDI/SRT, GPU/Media Engine, disc local rapid) și trebuie să ruleze headless în fundal. Decuplarea daemonului de UI garantează că un refresh/crash în interfață nu oprește niciodată captura, iar managerul de lângă scenă poate aproba clipuri de pe telefon.
8. **Template & Brand Engine determinist (design stabilit de noi, NU generat de AI) + Safe Zones + Badge AI (Art. 9.2)**
   - *De ce:* în [IDEI.md](IDEI.md) este **singura decizie marcată explicit „decis”**, iar Codex a atins-o într-o singură propoziție. Fără **Safe Zones** reale (zona butoanelor din dreapta și descrierea de jos pe TikTok/Reels/Shorts), subtitrările sunt acoperite de UI-ul platformei; iar marcarea conținutului montat cu AI este obligatorie legal (Art. 9.2 / EU AI Act).
9. **Editor inline de subtitrări + Chat cu regizorul în Studio**
   - *De ce:* ambele sunt cerute explicit în [IDEI.md](IDEI.md#L29-L32) și lipsesc din planul lui Codex. În concerte reale din România (ecou, muzică în fundal, română + argou/engleză, nume de piese/orașe), ASR-ul local **va greși** 1–2 cuvinte pe clip — fără corectură inline + re-burn în <5 s, clipul nu se poate posta. Iar chat-ul permite atât re-cut instant (*„începe cu 2 s mai devreme”*), cât și căutare în Jurnalul Greffierului (*„dă-mi momentul când a vorbit despre București”*).
10. **Optimizarea apelurilor Claude (Event-driven + Heartbeat, Anthropic Prompt Caching, Model Routing pe 2 niveluri + plafon hard $/oră)**
    - *De ce:* în [IDEI.md](IDEI.md#L45), Cristi a semnalat expres riscul de cost API. Apelarea Opus la fiecare 20–30 s fără caching și fără triaj pe un festival de 8 ore/zi × 4 zile ajunge la sute de dolari. Event-driven + Prompt Caching + routing (Haiku/Sonnet la triaj, Opus doar la candidații buni) reduc costul de **3–6×** și scad latența, păstrând calitatea deciziei finale.
11. **Smart Hook / Cold Open (opțional per profil de client)**
    - *De ce:* pe TikTok/Reels peste jumătate din retenție se decide în primele 2 secunde, iar pe scenă artiștii încep des o glumă cu 3 s de ezitări (*„ăăă… stați așa…”*). Tăierea ezitărilor + opțiunea unui teaser de 1,5–2 s din climax la început cresc masiv șansa de viralitate — dar rămâne **opt-in** per profil (un label sobru nu vrea cold-open, un creator da).
12. **Alocarea explicită pe acceleratoare Apple Silicon (Media Engine vs ANE vs MPS vs CPU) + Contract JSON strict**
    - *De ce:* dacă pui decodarea, vision-ul, ASR-ul și encodarea pe CPU/MPS ca în prototip, etapele se blochează reciproc pe aceeași coadă; distribuirea lor pe motoare fizic separate face fezabil sub-real-time pe un singur laptop. Iar contractul JSON validat determinist previne orice blocaj al pipeline-ului live dacă modelul halucinează un timestamp sau o cameră.

---

## 3. Audit tehnic al restului aplicației (ce merită modificat în modulele existente și de ce)

Dincolo de cele 5 puncte identificate deja de Codex în `render.py`, `director.py`, `common.py` și `verify.py`, inspecția completă a restului codului și a fișierelor din `out/` a scos la iveală **8 probleme structurale concrete** care trebuie corectate în implementarea nouă (Modul de bază + Modul Studio):

| Modul | Problemă concretă verificată în cod / date | De ce contează și ce modificăm |
|---|---|---|
| **[reid.py](../src/autodirector/reid.py#L211-L227)** | **Bug real la linia 214:** `end = fs[i + 1] if i + 1 < len(fs) else N`. Dacă ultimul checkpoint ambiguu al unui muzician primește verdict „foreign”, bucla îi șterge box-urile până la finalul piesei (`N`) cât timp nu întâlnește un `None` (așa a dispărut `bass 0 s` în a doua piesă!). În plus, decodează din nou tot videoul 4K la 2 fps (`47,07 s` cu `identities`). | Limităm ștergerea strict la fereastra de ambiguitate (cât timp există o persoană în proximitate), niciodată până la `N`; în live nu re-decodăm 4K pentru Re-ID. |
| **[roles.py](../src/autodirector/roles.py#L292-L297)** + **[reid.py](../src/autodirector/reid.py#L135)** | **Duplicate majore nerezolvate:** în [roles.json (Learn to Fly)](../out/sld_learn_to_fly/roles.json#L76-L97) și [roles.json (Man! I Feel)](../out/sld_man_i_feel/roles.json#L76-L97), toboșarul apare ca **două identități (`P4` și `P5`)** — Claude chiar notează *„Duplicate of P4”*. Deoarece ambele au `present_frac ≥ 0,30`, `reid.py` nu le fuzionează, iar `conf_for()` penalizează `confidence` pe baza `runner_up_score` (`0,87` vs `0,713` → `confidence` scade la `0,592`!). | Adăugăm **fuziune a identităților cu suprapunere mare (`IoU`) sau semnalate duplicat** înainte de `link_roles()`. Eliminăm și filtrul `min_presence=0,30` în Modul Studio, care altfel aruncă invitații speciali / fanii urcați pe scenă 30 s. |
| **[roles.py](../src/autodirector/roles.py#L155-L210)** | **`AudioVisualSync` (`av_sync`, pondere 0,3) are contribuție 0% pe ambele piese reale:** în ambele `roles.json`, la **toate** rolurile apare `"used": "no: uninformative"` (corelații `r` între `-0,093` și `+0,063`). | `absdiff` pe tot corpul măsoară mișcarea generală pe beat, nu instrumentul cântat. Fie trecem la **pose keypoints** (mâini/antebrațe/cap), fie scoatem complet `av_sync` din bucla live. |
| **[identities.py](../src/autodirector/identities.py#L237-L290)** + **[vision.py](../src/autodirector/vision.py#L19-L34)** | **Dependență 100% de ancore OWLv2 + histograme HSV:** (1) un artist pop/rap fără instrumente, un moment între piese fără chitară sau un fan urcat pe scenă nu primește nicio identitate; (2) histogramele HSV pe 3 benzi se strică complet sub lumini RGB/stroboscop de club. | Tracking online generic de persoane + pose ca bază (instrumentele devin doar atribut opțional) și descriptor vizual invariant la lumină (embedding ușor tip OSNet/MobileNet-ReID în loc de HSV brut). |
| **[audio.py](../src/autodirector/audio.py#L104-L115)** + **[sections.json](../out/sld_learn_to_fly/sections.json#L1-L113)** | **Secțiuni slabe + normalizare necauzală:** într-o piesă rock de 3 min cu 3 refrene clare, `sections()` marchează **un singur `chorus_like: true` de 6,9 s**. Mai grav, `p90` și z-score-ul pe întreg clipul nu pot rula în live și sunt stricate de orice pauză vorbită (care trage media în jos și face `beat_this` să inventeze beat-uri în pauze). | Introducem clasificator audio de stare (`music` / `speech` / `crowd_reaction` / `silence`) + **normalizare cauzală pe fereastră mobilă**; beat tracking rulează strict pe segmentele `music`. |
| **[director.py](../src/autodirector/director.py#L112-L114)**, **[director.py](../src/autodirector/director.py#L315)** + **[camera.py](../src/autodirector/camera.py#L74)** + **[render.py](../src/autodirector/render.py#L75-L87)** | (1) Bucla `for b in beats:` nu poate tăia fără beat-uri; (2) `chorus_like` forțează invariabil `wide` (care în `render.py` e **letterbox cu ~68% din ecran blurat**, mortal pe TikTok); (3) `detect_fills()` taie *pe* prima lovitură, nu anticipat; (4) `camera.py` îngheață `crop_h` pe mediană — dacă artistul aleargă spre cameră („aura”), îi taie capul. | Moduri de regie per tip de moment (`music_beat_grid` / `speech_semantic` / `visual_hold`), tăieturi anticipate cu 1 beat la fill/drop, **full-bleed pan / split-screen 2-up** în locul letterbox-ului static și **zoom lent amortizat + head-priority clamping**. |
| **[hosted.py](../src/autodirector/hosted.py#L39-L170)** | Hardcodat pe roluri statice, fără Prompt Caching, fără model routing, fără `privacy_mode` configurabil și fără plafon de cheltuială per oră/sesiune. | Generalizăm clientul Claude cu Prompt Caching (`cache_control`), routing Triage/Director, plafon `max_usd_per_hour`, audit `privacy_mode` în `request.json` și replay determinist din cache ($0 cost la teste). |
| **[viewer/server.py](../viewer/server.py#L48-L69)**, **[viewer/web/app.js](../viewer/web/app.js#L118-L145)**, **[build_export.py](../viewer/tools/build_export.py#L113-L170)** + **[tests/](../tests/test_director.py)** | Viewer-ul e read-only cu polling la 5 s, ghicește scrierea după `mtime < 20 s` (lipsă `run.json` atomic, notată și în [viewer/README.md](../viewer/README.md#L88-L101)), încarcă JSON-uri monolitice (`identities.json` are **98.079 linii** la 3 min → blochează browserul pe un concert de 2 ore), iar `build_export.py` folosește `replace_once()` fragil pe JS. Testele acoperă doar muzică sintetică cu beat constant. | Consola Studio folosește **WebSocket incremental (fereastră de 5 min + coada de clipuri)**, acțiuni de scriere (approve/subtitrare/chat), aliniere cu tokenii din [DESIGN.md](../DESIGN.md) și teste noi pentru pauze fără beat, ocluzie, scriere atomică, deduplicare candidați, tăieturi PGM și idempotență la publicare. |

---

## 4. Arhitectura sistemului (Zero Downtime, Două Viteze)

### Principiul de bază: decuplare totală și procesare pe două viteze

În locul unui singur pipeline greu care rulează pe tot concertul, separăm **captura** (critică, nu se oprește), **observarea continuă ușoară — Tier 1** (rulează non-stop pe proxy) și **montajul de precizie — Tier 2** (rulează **doar** pe cele 15–45 de secunde ale unui clip ales).

```mermaid
flowchart LR
  subgraph INGEST["1. Ingest izolat (Zero Downtime)"]
    C1["Camere ISO / NDI / SRT / SDI-HDMI"] --> W1["Capture Workers (1 proces / sursă)"]
    A1["Audio FOH + Mic Sală"] --> W1
    W1 --> RB["Ring Buffer pe disc (15-30 min, segmente ~2s + pinning)"]
    W1 --> PX["Proxy Stream (640p/720p + WAV 16kHz)"]
  end

  subgraph GREFFIER["2. Tier 1 — Greffier continuu (Local, ușor)"]
    PX --> ASR["Streaming ASR + VAD (MLX Whisper, word timestamps)"]
    PX --> AUD["Audio Events (muzică, râs, aplauze, tăcere, z-score)"]
    PX --> VIS["Fast Vision 2-4 fps (YOLO + Pose + Shot Cuts + Visual Novelty)"]
    ASR --> LOG["Jurnalul Greffierului (timeline unificat + Show Memory)"]
    AUD --> LOG
    VIS --> LOG
  end

  subgraph CLAUDE["3. Orchestrator & Claude Editorial (API)"]
    LOG --> TRG["Event Triggers + Heartbeat 45-60s"]
    TRG -->|"Prefix cache + 5 min jurnal + Show Memory (+ Contact Sheet opțional)"| TRI["Fast Triage (Sonnet/Haiku)"]
    TRI -->|"Candidat OPEN / interesant"| DIR["Deep Director (Opus/Sonnet, JSON strict)"]
    DIR --> SM["Candidate State Machine (dedup, OPEN → LOCKED)"]
  end

  subgraph MONTAJ["4. Tier 2 — Montaj de precizie (doar pe clip)"]
    SM -->|"Rezervă segmente"| T2["Tracking fin + Reframing / Multi-cam EDL + Audio blend"]
    RB --> T2
    T2 --> TPL["Template & Brand Engine determinist + Subtitrări + Safe Zones"]
    TPL --> RND["Hardware Render (VideoToolbox) + scriere atomică + ffprobe"]
  end

  subgraph LIVRARE["5. Coadă, Editare Rapidă & Publicare"]
    RND --> Q["Consolă Studio (Desktop) & Mobile Companion"]
    Q <-->|"Re-cut rapid / Edit subtitrări"| TPL
    Q --> PUB["Publicare 3 niveluri (Handoff / Draft API / Auto-Post cu Veto)"]
  end
```

### Formă de aplicație și izolare împotriva căderilor

- **Aplicație locală (Desktop Daemon + UI):** nucleul rulează ca un daemon local pe laptop (Python/Rust + worker pool de procese OS independente + SQLite WAL pentru starea cozii și jurnal), expunând WebSocket/HTTP local către:
  1. **Consola de Control Studio** (fereastră desktop nativă tip Tauri/Electron sau browser local dedicat, respectând limbajul vizual din [DESIGN.md](../DESIGN.md): cutting room întunecat, burn-in timecode, tally `#ff5b3a` doar pentru on-air / trimitere, grease pencil `#f2d24b` doar pentru note provizorii/simulări);
  2. **Mobile Companion** (pagină web ușoară pe LAN/link securizat cu QR) pentru managerul sau social media person-ul de lângă scenă (previzualizare 9:16, corectură rapidă de subtitrare, 1-click approve / reject / share).
- **Regulile de „fără downtime”:**
  1. **Captura are prioritate absolută** (proces separat per cameră, niciodată blocat de Python GIL, Claude sau randare).
  2. **Backpressure controlat:** dacă analiza Tier 1 întârzie >10 s față de prezent, sare la cadrele curente și lasă un marcaj în jurnal — segmentele brute rămân oricum pe disc în Ring Buffer (15–30 min), deci operatorul poate tăia orice moment ratat și manual/prin chat.
  3. **Auto-restart per worker (supervisor):** dacă pică ASR-ul, vision-ul sau un render worker, procesul repornește singur fără să întrerupă ingest-ul sau celelalte cozi.
  4. **Izolarea resurselor:** cel mult 1–2 joburi de randare concurente, cu prioritate de proces (`nice`) sub workerii de captură.

---

## 5. Ingest Multi-Cameră & Audio: Club vs Festival

„Toate camerele se duc automat în laptop” trebuie proiectat pentru modul real în care funcționează tehnic cluburile și festivalurile:

### Matricea de conectare realistă

| Scenariu | Cum vin semnalele în realitate | Ce intră în laptop | Recomandare operațională |
|---|---|---|---|
| **Club mic / mediu (1–2 camere)** | 1 cameră fixă 4K pe trepied + opțional un al doilea unghi (stage/telefon) + mixer FOH | 1× HDMI/USB-C capture (4K/1080p) + opțional 1× NDI/SRT pe cablu/LAN + interfață audio 2–4 canale | Cel mai curat setup de pilot; virtual camera pe 4K + al doilea unghi real |
| **Festival mediu / club cu regie video** | Switcher video (ATEM / vMix / OBS) + 3–6 camere | **2–4 fluxuri NDI sau SRT pe un singur cablu Ethernet (1GbE/10GbE)** — nu cere 6 plăci HDMI | **Traseul preferat pentru multi-cam**: un singur cablu de rețea dedicat către regie |
| **Festival mare / car TV (OB Van)** | 6–12 camere pe SDI în mixerul de transmisie; acces fizic limitat | **1× Clean Feed / PGM** (deja tăiat de regizor) + ideal **1× ISO Wide** sau **1–2 ISO cheie** (SDI/NDI) | Operatorul selectează la setup doar camerele utile; nu ingerăm inutil 12 fluxuri brute |

### Detalii critice de producție (adesea omise)

1. **Setup salvat per sală & selecția camerelor:** înainte de show, tehnicianul bifează sursele active, le etichetează rolul (`CAM_WIDE`, `CAM_STAGE_CLOSE`, `CAM_CROWD`, `CAM_HANDHELD`, `CAM_PGM`) și bifează **`is_switched=true`** pentru orice feed deja tăiat de regia umană (PGM). Configurația se salvează per venue și se reconectează automat la următoarea pornire.
2. **Protecție pentru fluxuri PGM (`is_switched=true`):** pe un PGM, regizorul uman face tăieturi frecvente. Detectorul nostru de **shot-boundary (histogram/SSIM diff)** resetează trackerul și camera virtuală instant la fiecare tăietură a PGM-ului, prevenind pan-urile violente între două cadre diferite și interzicând tăieturile noastre la <0,5 s de o tăietură existentă.
3. **Sincronizarea timpului:** fiecare segment de ~2 s (fMP4 / MKV cu keyframe aliniat la capăt) primește `(cam_id, show_clock_start, show_clock_end, pts_offset)`. Dacă există timecode comun (SMPTE/LTC/NDI PTP), se folosește direct; altfel, un impuls audio/vizual la proba de sunet fixează decalajul, iar corelația periodică pe pista audio de referință corectează drift-ul de ceas. O cameră picată și reconectată trece prin auto-resync înainte de a reintra în montaj.
4. **Audio dual-track (FOH + Sală/Public):**
   - **Pista A (FOH / consolă):** curată pentru voce și muzică → intră în ASR și analiză muzicală.
   - **Pista B (Mic de ambianță / public):** indispensabilă deoarece mixul FOH folosește noise-gate și taie reacția sălii. Pista B alimentează detectorul de râs/aplauze/urlete **și** este mixată automat în montajul final (+3..6 dB ducked în pauzele dintre piese și la punchline), astfel încât clipul să transmită atmosfera reală a sălii.
5. **Proba de sunet (Pre-Flight Check):** test automat de 60 s care verifică semnalul fiecărei camere, sincronul audio-video, spațiul liber pe SSD (afișând explicit câte ore de înregistrare încap), sarcina CPU/GPU și conexiunea la API.

---

## 6. Greffierul, Memoria de Concert și Claude ca Redactor (inclusiv „Aura Farming”)

### 6.1 Jurnalul Greffierului (Timeline unificat)

Tier 1 scrie continuu linii compacte cu timestamp comun (`MM:SS.d`), inteligibile atât pentru om (căutabile live), cât și pentru Claude:

- `[14:02.3] SPEECH (conf 0.91): "Băi, cine are tricoul ăla galben în față? Vino încoace!"` *(plus word-level timestamps salvate separat pentru subtitrări)*
- `[14:05.1] CROWD: laughter=0.84, cheer=0.72 (+3.4σ vs baseline sală)`
- `[14:05.4] AUDIO_STATE: speech_pause (muzică=off, nivel=-28 dB → dramatic silence)`
- `[14:06.0] VISUAL [CAM_STAGE_CLOSE]: P1 center-large (h=62%), look_at_lens=true, hands_raised=true, visual_novelty=2.9σ`
- `[14:06.2] VISUAL [CAM_CROWD]: crowd_hands_up=0.78, motion_spike=high`

### 6.2 Memoria pe 2 niveluri (Rezolvarea callback-urilor / running gags)

- **Nivel 1 — Fereastra detaliată (ultimele 3–5 minute):** jurnalul complet cu replici, reacții, stare vizuală pe camere, plus lista candidaților `OPEN` și a momentelor deja tăiate (`event_id`, interval) pentru anti-duplicare.
- **Nivel 2 — Show Memory (rezumat compact de la minutul 0 până la `now - 5 min`, ~400–600 tokeni):** actualizat o dată la 5 minute (setlist cântat, glume recurente/personaje din public menționate, invitați speciali, energia medie a serii). Astfel, dacă artistul revine la minutul 55 la gluma cu „tricoul galben” din minutul 14, Claude înțelege imediat contextul și scorul de viralitate crește pe bune.

### 6.3 Cum prindem „Aura Farming” și momentele fără cuvinte

Momentele vizuale de social media (tăcere dramatică, privit în cameră, siluetă în lumini, gest viral sincron cu sala) scapă unui sistem bazat doar pe transcript. Combinăm **4 triggere vizuale locale** cu **Contact Sheets multimodale**:

1. **Dramatic Silence / Drop Contrast:** scădere bruscă a muzicii (>12 dB) urmată de tăcere tensionată sau explozie a sălii.
2. **Pose & Stage Dominance (YOLO-Pose pe ANE/MPS la 2–4 fps):** mâini ridicate, săritură, îngenunchere, microfon întins spre public, poziție statică dominantă în timp ce luminile/scena au variație mare de contrast (strobe/flash).
3. **Look-at-Lens / Proximity Hook:** pe o cameră de scenă/handheld, un subiect ocupă >40% din înălțimea cadrului orientat frontal spre cameră — semnal puternic de „aura / TikTok hook”.
4. **Visual Novelty Embedding Spike:** embedding ușor local (ex. MobileCLIP/SigLIP pe ANE la 1 fps) care măsoară distanța față de ultimele 60 s; o abatere >2,5σ semnalează vizual „ceva neobișnuit/iconic tocmai s-a întâmplat”.

Când apare un trigger vizual (sau un candidat important în producție, acolo unde există acord pentru imagini), aplicația compune un **Contact Sheet 2×2 sau 3×2** (cadre-cheie etichetate cu `CAM_ID` și timestamp, acoperind `before → peak → reaction`) și îl trimite lui Claude ca o **singură imagine** (~1.000–1.500 tokeni), oferind înțelegere vizuală reală la o fracțiune din costul cadrelor individuale.

> **Comutator de confidențialitate (`privacy_mode`):**
> - `strict_text_only` (implicit în profilul HACKSTAGE / fără consimțământ scris): către Claude pleacă **exclusiv** jurnalul text anonimizat (fără imagini, fără audio brut, fără nume personale reale).
> - `consented_frames` (Modul Studio cu contract/acord artist & venue, sau demo pe echipa noastră): activează Contact Sheets către Claude.

### 6.4 Orchestrare Claude: Event-Driven + Prompt Caching + Model Routing

În loc să apelăm cel mai scump model la fiecare 15–30 s indiferent dacă se întâmplă ceva:

1. **Trigger hibrid:** apel imediat (1–3 s) când detectorul local vede un eveniment (replică + reacție sală, vârf crowd >2σ, trigger vizual/aura, sau candidat `OPEN` de închis) **+** un **heartbeat rar (la 45–60 s)** pentru momente subtile/lente ratate de declanșatoare.
2. **Prompt Caching (`cache_control: ephemeral`):** system prompt-ul, profilul clientului, topologia camerelor și `Show Memory` stau în prefixul cache-uit → reducere majoră de cost și TTFT (time-to-first-token).
3. **Model Routing pe 2 niveluri:**
   - **Fast Triage (Haiku / Sonnet):** scanează fereastra nouă și actualizează candidații `OPEN` (latență mică, cost redus).
   - **Deep Director (Opus / Sonnet, `structured_output` JSON strict):** apelat **doar** când un candidat depășește pragul de interes (ex. triage ≥ 65), ca să stabilească exact limitele, planul de camere, cold-open-ul, scorul detaliat și textul de postare.

### 6.5 Ciclul de viață al unui candidat (State Machine)

`DETECTED` → `OPEN` *(așteaptă punchline/reacție, max 45 s; ferestrele suprapuse fac merge pe același `event_id`)* → `LOCKED` *(limite finale + segmente rezervate în Ring Buffer)* → `RENDERING` → `READY_FOR_REVIEW` → `APPROVED` / `RE_EDITING` / `REJECTED` → `PUBLISHING` → `PUBLISHED` / `FAILED`.

### 6.6 Scorul de Viralitate (0–100) și Contractul JSON

Scorul de viralitate este o **prioritate editorială explicabilă** (nu o predicție calibrată pe vizualizări reale — lucru comunicat cinstit inclusiv juriului, până la calibrarea pe date reale din concerte). Ponderile implicite sunt configurabile per profil de client:

| Dimensiune | Puncte (default) | Ce evaluează |
|---|---:|---|
| Hook în primele 2 s | 25 | Cât de repede prinde atenția (replică, gest, tăcere tăioasă sau cold-open) |
| Poantă / Forța momentului („Aura” / Payoff) | 25 | Puterea replicii, gestului, expresiei sau vârfului muzical |
| Autonomie fără context | 20 | Înțelege un necunoscut pe TikTok în 3 secunde ce se întâmplă? |
| Reacția observabilă | 15 | Râs, urlete, tăcere șocată, cântat în cor (nu penalizează momentele tăcute intense!) |
| Calitate tehnică & încadrare | 15 | Claritate audio/vizuală, subiect vizibil fără ocluzie, upscale în limite |

**Încrederea (`confidence`, `0.0–1.0`) se păstrează separat** (reflectă calitatea ASR, vizibilitatea subiectului și acordul semnalelor). Un clip cu scor `88`, dar `confidence: 0.45` merge automat la revizuire, niciodată la auto-post.

**Contract minimal JSON returnat de Deep Director (schemă validată strict înainte de randare):**

```json
{
  "event_id": "evt_0014",
  "status": "ready",
  "moment_type": "banter | crowd | aura_visual | music_peak | unexpected",
  "clip_range_s": [841.8, 864.2],
  "climax_s": 856.5,
  "cold_open_range_s": null,
  "virality_score": 86,
  "score_breakdown": {"hook": 22, "payoff": 24, "standalone": 18, "reaction": 12, "technical": 10},
  "confidence": 0.88,
  "reason_ro": "Artistul oprește trupa, răspunde unui fan din față, toboșarul dă accentul și sala izbucnește în râs.",
  "evidence": [{"t": 842.0, "signal": "speech"}, {"t": 856.5, "signal": "drum_hit+crowd_laugh"}],
  "camera_plan": [
    {"start": 841.8, "end": 855.9, "cam": "CAM_STAGE_CLOSE", "subject": "vocals", "framing": "medium"},
    {"start": 855.9, "end": 858.0, "cam": "CAM_WIDE", "subject": "drums", "framing": "medium"},
    {"start": 858.0, "end": 864.2, "cam": "CAM_CROWD", "subject": "crowd", "framing": "wide"}
  ],
  "hook_overlay_text": "Nu s-a așteptat la răspunsul ăsta",
  "caption_draft": "Când publicul din primul rând preia concertul... #live",
  "safety_flags": []
}
```

Aplicația validează determinist fiecare propunere (camere existente, intervale prezente în Ring Buffer, vizibilitate reală a subiectului, verificare brand-safety) înainte de a porni randarea.

---

## 7. Montaj Vertical, Design Determinist (Nu AI) și Unelte Rapide de Editare

### 7.1 Montaj adaptat tipului de moment (integrând îmbunătățirile din prototip)

- **Replică / Dialog / Glumă:** tăieturile urmăresc sensul, nu beat-ul (care lipsește în pauze): intrare curată pe primul cuvânt util (tăind pauzele moarte și ezitările), cutaway pe celălalt participant sau pe `CAM_CROWD` exact la reacție, păstrând pista audio continuă fără întreruperi.
- **Aura / Moment vizual:** hold stabil pe subiect/expresie, cameră virtuală amortizată fără micro-vibrații; dacă subiectul e acoperit sau detecția scade (problema de la `158,42 s` în [edl.json](../out/sld_learn_to_fly/edl.json)), se comută pe o cameră cu vedere liberă sau pe plan larg.
- **Vârf muzical:** aplicăm lecțiile dovedite din prototip ([director.py](../src/autodirector/director.py), [camera.py](../src/autodirector/camera.py)): tăieturi pe beat/downbeat, tăieturi anticipate cu 1–2 beat-uri înainte de fill/drop (posibil pentru că montăm din buffer la câteva secunde după eveniment!).
- **Buget de rezoluție (îmbunătățirea #5 din Codex):** dacă un prim-plan dintr-o cameră cere upscale peste limita setată per cameră (ex. `> 1,8×`, față de `2,415×` în prototip), sistemul alege automat planul mediu sau trece pe o cameră mai apropiată (`CAM_STAGE_CLOSE`).
- **Smart Hook / Cold Open (opțional per client):** dacă e activat în profil, poate pune 1,5–2 s din `cold_open_range_s` (climax/reacție) la început cu o tranziție audio curată, apoi momentul complet.
- **Scriere atomică + validare (îmbunătățirea #4 din Codex):** randarea scrie în `clip.tmp.mp4`, verifică prin `ffprobe` existența pistei video+audio și durata (±1 cadru față de intervalul cerut) și abia apoi redenumește atomic în fișier livrabil.

### 7.2 Template & Brand Engine determinist (Decis în [IDEI.md](IDEI.md))

**Aspectul clipurilor NU este generat de AI.** Folosim un motor determinist de șabloane (JSON + overlay grafic predictibil prin FFmpeg/ASS/SVG/Skia), cu preset-uri de pornire pe care fiecare client le personalizează:

| Strat al profilului de client | Ce se configurează |
|---|---|
| **Editorial** | Ponderile scorului de viralitate (ex. mai mult umor/crowd vs mai mult aura/muzică), durate țintă (`15–35 s` TikTok/Reels), activare/dezactivare Cold Open |
| **Brand Safety** | Listă de interdicții (înjurături / beep automat, fețe de minori în prim-plan din public, subiecte sensibile, logo-uri concurente) |
| **Kit vizual determinist** | Fonturi, paletă, poziționare subtitrări word-by-word highlight, animații fixe, siglă/watermark, intro/outro opțional |
| **Safe Zones (obligatoriu)** | Margini protejate pentru UI-ul TikTok / Instagram Reels / YouTube Shorts (zona de dreapta cu butoane și treimea inferioară cu descrierea rămân libere de text) |
| **Transparență AI (Art. 9.2)** | Marcaj subtil, consecvent („Montat automat cu AI”) pe clip și/sau în metadata/descriere, conform Regulamentului (UE) 2024/1689 |

Preset-uri incluse din start: **`Creator / Club Raw`** (ritm rapid, subtitrări dinamice, hook text sus), **`Festival Mainstage`** (accent pe reacție public + aura + logo festival), **`Label Clean`** (sobrietate, subtitrări curate, fără cold-open).

### 7.3 Unelte rapide de editare (cerute în [IDEI.md](IDEI.md))

1. **Editor inline de subtitrări (intervenție în <10 s):** ASR-ul în concert cu ecou și română/engleză mixtă va greși nume proprii, argou sau glume. În coada de clipuri, operatorul editează direct cuvântul greșit în text și apasă *Aplică* → re-burn pe MP4-ul deja decupat (sau din segmente) în **2–5 secunde**, fără re-analiză.
2. **Chat cu regizorul (re-cut & căutare live):**
   - Pe un clip din coadă: *„începe cu 2 s mai devreme”*, *„pune mai mult pe public la final”*, *„fă-l mai scurt, 15 s”*, *„schimbă pe profilul Label Clean”* → Claude rescrie doar EDL-ul acelui moment și randarea rulează în câteva secunde.
   - Pe întregul concert (căutare în Jurnalul Greffierului): *„dă-mi momentul când a vorbit despre primul lui concert”* → sare direct pe timestamp-ul din Ring Buffer (sau arhiva concertului) și propune tăietura.

---

## 8. Publicare în timp real: scară pragmatică pe 3 niveluri

Integrarea directă cu TikTok și Instagram are blocaje administrative reale (TikTok restricționează aplicațiile neauditate la *Inbox/Drafts* sau *Private*; Instagram Graph API cere cont Business/Creator + Meta App Review + URL HTTPS public de unde Meta descarcă MP4-ul). Pentru ca produsul să funcționeze din prima seară fără să fie blocat de aprobări externe, livrarea are 3 niveluri:

| Nivel | Cum funcționează | Când se folosește |
|---|---|---|
| **Nivel 1 — Instant Mobile Handoff** *(Ziua 1)* | Clipul apare în Consola Studio și trimite notificare/link pe **Mobile Companion** (QR / LAN / bot privat Telegram-WhatsApp) cu MP4 + caption copy-paste → social media managerul îl postează prin Share Sheet în 10 s (păstrând și trending sounds/tagging nativ) | **HACKSTAGE + primele seri de club** (zero dependență de App Review) |
| **Nivel 2 — Draft-First API** *(Pilot)* | Upload automat în **TikTok Inbox (Drafts)** și/sau **YouTube Shorts (Unlisted/Public)** cu idempotență strictă (`idempotency_key = event_id`, verificare stare înainte de retry) | Pilot de club/festival — artistul/managerul dă doar *Publish* dintr-un tap |
| **Nivel 3 — Full Auto-Post Opt-in** *(Producție)* | Activabil explicit per concert și per cont, după App Review, doar pentru clipuri peste prag mare (ex. `score ≥ 85` și `confidence ≥ 0.85`), zero `safety_flags` și **Veto Countdown de 30–60 s** (*„Se postează în 45 s — apasă Anulează”*) | Festivaluri cu volum mare și acord editorial prealabil |

---

## 9. Buget de performanță (de la 2,2× mai lent la Sub-Real-Time) și Costuri API

### 9.1 De ce durează azi ~6 minute o piesă de 3 minute (date măsurate în prototip)

Din [timings.json (179 s)](../out/sld_learn_to_fly/timings.json) și [timings.json (102 s)](../out/sld_man_i_feel/timings.json) pe Mac M5 (secunde de calcul per minut de filmare, 1 cameră 4K):

| Etapă în prototip | Măsurat (s / min filmare) | De ce e lentă azi | Ce facem în Modul Studio (Live) |
|---|---:|---|---|
| `detect` (RT-DETRv2-R50, 7,5 fps, batch 1) | **34,5 – 39,9 s** | Model greu rulat pe 7,5 fps continuu | Înlocuim în Tier 1 cu **YOLO-n/s + Pose pe CoreML/ANE la 2–4 fps** pe proxy 640p |
| `render` (4K CPU decode + `libx264` + `debug.mp4`) | **35,8 – 45,2 s** | Decodează toată piesa 4K pe CPU și scrie 2 MP4 simultan | Fără `debug.mp4` în livrare + **randăm DOAR clipurile (15–35 s)**, nu tot concertul + **VideoToolbox hardware** |
| `instruments` (OWLv2 la 2 s) | **15,7 – 17,1 s** | Open-vocabulary VLM pe tot clipul | **Eliminat din bucla live** (opțional doar în modul post-piesă) |
| `identities` (Viterbi + DINOv2 re-ID) | **15,8 – 18,8 s** | Tracking global + re-ID greu pe toată piesa | Tracking online ușor în Tier 1; tracking fin doar pe fereastra clipului în Tier 2 |
| `stems` (`htdemucs_6s`) | **5,6 – 5,7 s** | Separare 6-stem pe toată durata | **Eliminat din bucla continuă**; opțional în Tier 2 doar pe clipurile muzicale |
| `ingest` + `activity` + `beats` + `sections` + `track` | **8,0 – 9,6 s** | Re-encode proxy + analiză batch | Ingest hardware continuu + DSP audio ușor streaming |
| **Total prototip (rece, fără hosted)** | **~124 – 128 s / min (~2,1–2,2× lent cu hosted)** | — | — |

### 9.2 Buget țintă pentru Bucla Live pe Apple Silicon (de măsurat în testul T1)

> *Valorile de mai jos sunt **ținte de inginerie nemăsurate încă**, nu benchmark-uri. Cheia e separarea sarcinilor pe motoare hardware diferite, ca să nu concureze pe aceeași coadă:*

| Motor hardware | Sarcină în Bucla Live (2 camere 1080p) | Țintă încărcare / minut |
|---|---|---|
| **Media Engine (VideoToolbox)** | Ingest segmente + proxy + randare hardware 1–2 clipuri de 25 s/min | < 10–15% capacitate Media Engine (0% CPU greu) |
| **Neural Engine / MPS (CoreML + MLX)** | Streaming ASR (MLX Whisper) + YOLO/Pose 2–4 fps + visual novelty 1 fps | ~18–28 s GPU/ANE per minut de concert |
| **CPU** | Audio DSP (VAD, RMS/z-score sală, crowd events), orchestrator, SQLite, muxing | < 25–35% CPU |
| **Cloud (Anthropic API)** | Triage + Deep Director (event-driven + heartbeat) | Asincron, nu blochează laptopul |

**Buget de disc:** 2 camere 1080p @ 12 Mbps = ~180 MB/min → **buffer circular 30 min = ~5,4 GB** (4 camere @ 20 Mbps = ~600 MB/min → buffer 15 min = ~9 GB, 30 min = ~18 GB), plus 5–10 GB rezervați pentru candidați blocați și clipuri randate.

**Ținte de latență pentru pilot (2 camere 1080p, clipuri 15–35 s):**
- Jurnal Greffier (vorbire + evenimente): **< 10–15 s** față de live;
- Decizie Claude după închiderea momentului: **< 15–25 s**;
- Randare verticală cu subtitrări și șablon (VideoToolbox): **< 10–15 s**;
- **Total end-to-end (de la finalul momentului până la clip gata în coadă):** **≤ 45–60 s** pentru ≥ 95% dintre clipuri (și **0 secunde lipsă** din sursele sănătoase).

### 9.3 Estimare de cost Claude API pe oră de concert

Bazat pe prețurile de listă deja consemnate în [hosted.py](../src/autodirector/hosted.py) (`claude-opus-5-5`: `$4 / $20` per MTok; `claude-sonnet-5-5`: `$2 / $10` per MTok; plus `Haiku` ca opțiune de triaj — *prețurile reale se verifică înainte de concurs*). Presupunere: ~80 apeluri de triaj event-driven+heartbeat/oră + ~15 apeluri Deep Director/oră, cu **Prompt Caching** activ pe prefixul sistem+profil+Show Memory:

| Configurație | Doar text (`strict_text_only`) | Cu Contact Sheet pe candidați (`consented_frames`) |
|---|---|---|
| **Hibrid recomandat** (Sonnet/Haiku Triage + Opus Deep Director, cu caching) | **~$0,60 – $1,50 / oră** | **~$1,00 – $2,20 / oră** |
| **Doar Opus pe toate apelurile** (fără routing, cu caching) | ~$2,00 – $3,50 / oră | ~$3,00 – $5,00 / oră |

**Mecanisme obligatorii de control cost:** (1) plafon hard configurabil (`max_usd_per_hour`, la atingere trece pe scoring local + selecție manuală), (2) jurnal complet de tokeni/cost în `calls.jsonl` (modelul existent din [hosted.py](../src/autodirector/hosted.py)), (3) **mod replay** pe răspunsuri Claude salvate pentru dezvoltare și teste automate cu cost `$0`.

---

## 10. Plan de execuție pe două piste: HACKSTAGE (12–13 Dec) vs Producție

### 10.1 Conformitate HACKSTAGE ([hackstage-rules-2026-12-06.txt](hackstage-rules-2026-12-06.txt))

| Articol | Obligație | Cum o respectăm |
|---|---|---|
| **Art. 5.2** | Tot codul se scrie în timpul evenimentului (12 dec., 10:00–22:00); codul anterior nu se reutilizează | Pornim dintr-un folder gol; aducem doar planul, schițele și cifrele de test. Ținem din prima oră lista de biblioteci, modele, date și unelte AI + ce parte e asistată de AI |
| **Art. 9.1** | Fără muzică, imagini, voci sau nume de artiști/terți fără permisiune | Nu folosim YouTube și nici filmarea CC0 cu coveruri din prototip; demo-ul folosește **echipa noastră live** (sau material furnizat de organizator / trupă cu acord scris) |
| **Art. 9.5** | Fără date personale ale unor oameni reali trimise în AI fără temei legal | Mod implicit `strict_text_only`; în demo-ul live pe noi, toți cei filmați sunt membrii echipei cu acord explicit |
| **Art. 9.2** | Marcarea conținutului generat/modificat cu AI (EU AI Act) | Badge determinist „Montat automat cu AI” integrat în șablonul fiecărui clip și în caption |
| **Art. 4.6 & 5.8** | Declararea hardware-ului adus + fără echipamente străine în rețeaua sălii fără acord | Declarăm camera/telefonul, trepiedul, placa de captură și microfonul la confirmare; conectare **direct pe cablu** în laptop, fără rețeaua sălii |
| **Art. 10.2** | Fără filmarea altor participanți/juriului fără acord | Camera stă fixată exclusiv pe echipa noastră |
| **Art. 8.4** | Opțiune exclusivă 12 luni a organizatorului (1.000 € brut) pe codul scris la concurs | Cunoscut și asumat de echipă; codul prototipului anterior rămâne separat |

### 10.2 Demo-ul live de 4 minute pe scenă (13 Decembrie)

**Scenariu:** Camera fixă + microfonul pe cablu filmează **chiar echipa noastră** de când urcăm pe scenă (zero terți în cadru → 100% legal). Pe ecranul mare rulăm Consola Studio:
- **0:00–1:30:** Explicăm problema (3 min piesă → 6 min procesare după, pierdem tot ce e viral între piese) în timp ce juriul vede pe ecran fluxul live și **Jurnalul Greffierului** curgând în timp real. Inserăm intenționat 2 momente: o replică/glumă cu schimb rapid între doi membri + un moment vizual scurt de „aura”/gest tăcut.
- **1:30–2:45:** Apare cartonașul candidat `OPEN` → `LOCKED` cu **Scorul de Viralitate defalcat + motivul lui Claude**, în timp ce captura live merge fără nicio pauză.
- **2:45–3:30:** **Clipul vertical editat din primele 90 de secunde ale prezentării noastre apare gata în coadă** (cu subtitrări cuvânt-cu-cuvânt, safe zones și badge AI). Arătăm live: (a) **corectură rapidă pe un cuvânt din subtitrare** sau **schimbarea profilului** (`Label Clean` → `Creator`), (b) **Mobile Companion** pe telefon gata de share.
- **3:30–4:00:** Arătăm viziunea pe 2 moduri (Artist Post-Show + Studio Festival Multi-Cam) și cifrele reale măsurate (latență, cost/oră).

**Plasă de siguranță pe 3 niveluri:** (1) clipuri generate live la repetiția generală din seara de 12 dec. (tot cu noi), (2) replay-ul acelui flux „ca și cum ar fi live” dacă pică camera/microfonul pe scenă, (3) înregistrare video cap-coadă a demo-ului.

### 10.3 Teste de fezabilitate înainte de sâmbătă (codul de test se aruncă — păstrăm doar cifrele)

| Test | Întrebarea | Criteriu de trecere |
|---|---|---|
| **T1. Încărcare paralelă** | Poate Mac-ul să captureze + MLX Whisper + YOLO/Pose 3 fps + VideoToolbox render simultan? | Jurnalul rămâne la ≤ 15 s în urmă timp de 10 min, 0 cadre pierdute la captură |
| **T2. ASR în română cu zgomot** | Recunoaște MLX Whisper replici românești + argou englez pe fundal de muzică/sală? | Un om înțelege poanta citind doar transcriptul |
| **T3. Randare hardware** | Cât durează decupaj + subtitrare + șablon pentru un clip de 25 s cu `h264_videotoolbox`? | ≤ 15 s (țintă ideală ≤ 10 s) |
| **T4. Calitatea selecției Claude** | Pe o sesiune înregistrată cu noi, coincide top 5 Claude cu ce aleg 3 oameni din echipă? | ≥ 3 din primele 5 momente coincid; fără poante tăiate la mijloc |
| **T5. Stabilitate intrare pe cablu** | Ține camera/placa de captură + microfonul 30 min continuu pe laptop? | 0 deconectări / desincronizări |

### 10.4 Pista A — Planul de 12 ore la HACKSTAGE (12 Decembrie, 10:00–22:00)

Împărțire paralelă pe roluri (în primele 15 minute se îngheață pe hârtie formatul Jurnalului, schema JSON a Momentului și structura Ring Buffer-ului):
- **Rol A (Ingest & Greffier):** captură pe segmente + Ring Buffer + MLX Whisper + audio events + YOLO/Pose + Jurnal live.
- **Rol B (Claude Orchestrator & Montaj):** Event triggers + Prompt Caching + Claude Director + State Machine + VideoToolbox render + Template Engine (2 preset-uri) + scriere atomică.
- **Rol C (UI, Editare & Demo — sau împărțit A+B dacă suntem 2):** Consola Studio ([DESIGN.md](../DESIGN.md)), Mobile Companion (QR), editor inline de subtitrări, chat re-cut, lista de declarații Art. 5.2 și prezentarea.

| Interval | Livrabil | Ce vede juriul la masă |
|---|---|---|
| **10:00–10:45** | Repo gol, mediu + modele open-source verificate, contracte JSON înghețate, cameră+mic pe cablu testate | Arhitectura curată, zero cod pre-scris |
| **10:45–12:45** | **Coloana vertebrală:** Ring Buffer live + Jurnal Greffier (vorbire + energie audio) vizibil live în consolă | Greffierul scrie în direct pe ecran |
| **12:45–15:00** | **Creierul:** trigger-e vizuale/audio + Claude Director cu Scor de Viralitate + State Machine + buton manual „Taie acum” | Cartonașe de momente cu scor defalcat și motiv |
| **15:00–17:00** | **Montajul:** decupaj din Ring Buffer + tracking subiect + VideoToolbox 9:16 + subtitrări + marcaj AI + coadă | Primul clip vertical produs automat în timp real |
| **17:00–19:00** | **Diferențiatorii:** 2 șabloane de brand, editor inline subtitrări, Mobile Companion (QR), comutare profil / re-cut simplu | Clipuri cu aspect de brand + editare în 5 secunde |
| **19:00–20:15** | *Stretch (doar dacă suntem la zi):* a doua cameră, căutare în jurnal prin chat, tăieturi pe beat pentru muzică | Multi-cam / „dă-mi momentul când…” |
| **20:15–21:15** | Repetiție generală end-to-end cu setup-ul de scenă, bugfix, înregistrare backup + clipuri de rezervă | Demo-ul complet |
| **21:15–22:00** | Code freeze, completare declarații Art. 5.2 (biblioteci, modele, unelte AI), 3 repetiții cronometrate (4 min) | Gata de predare |

- **Ordinea de tăiere dacă rămânem în urmă:** (1) a doua cameră, (2) tăieturi pe beat live, (3) chat de căutare în jurnal, (4) Contact Sheets vizuale, (5) tracking complex (rămâne încadrare stabilizată pe omul principal).
- **Nu se taie niciodată:** Ring Buffer fără downtime, Jurnalul live al Greffierului, drumul automat `moment → Claude scor → clip 9:16 cu subtitrări → coadă`, badge-ul AI (Art. 9.2), video-ul de rezervă și declarația Art. 5.2.

### 10.5 Pista B — Roadmap Post-Hackathon (Pilot Club & Festival)

Extinde cele 5 etape de validare din planul lui Codex cu noile componente:

| Etapă | Ce se livrează | Probă de acceptare |
|---|---|---|
| **1. Captură & Ring Buffer multi-sursă** | 2+ surse (HDMI/SDI + NDI/SRT + replay file la 1×), segmente ~2 s, buffer 15–30 min cu pinning, audio FOH + Sală | În timp ce se randează 2 clipuri de 25 s, captura nu pierde niciun cadru și segmentele noi formează clipul următor fără erori la îmbinări |
| **2. Greffier multimodal & Claude Director** | Jurnal complet + Show Memory + 4 triggere vizuale + Contact Sheets + Model Routing + Prompt Caching (teste deterministe pe răspunsuri salvate) | Pe un concert autorizat și adnotat: prinde separat o glumă între piese, un moment „aura” tăcut, un callback la o glumă anterioară, un vârf muzical și ignoră un interval banal |
| **3. Regie multicameră & PGM-safe** | Configurație salvată per sală, shot-boundary pe PGM, verificare ocluzie & upscale budget, blend audio sală | Apel artist + reacție sală ies într-un singur clip din 2 unghiuri; deconectarea unei camere nu oprește montajul; sincronul rămâne stabil de la minutul 0 la 120 |
| **4. Editor rapid, Șabloane & Publicare** | Template Engine per client, editor inline subtitrări, Chat re-cut <5 s, Mobile Companion + Draft-First API (TikTok Inbox / YT Shorts) cu idempotență | Un clip editat la subtitrare se re-randează în <5 s și ajunge o singură dată ca draft după timeout simulat |
| **5. Probă de 2 ore în club (Soak Test)** | Rulare paralelă cu regia sălii timp de 2 ore + fault injection (pică internetul, pică o cameră, render lent, restart worker) | ≥ 95% dintre clipuri gata în ≤ 60 s; 0 secunde pierdute pe surse sănătoase; raport complet cu recall/precision față de un editor uman și cost exact $/oră |

---

## 11. Decizii deschise pentru echipă (de stabilit înainte de 12 Decembrie)

1. **Poziționare la pitch:** Prezentăm aplicația ca **un singur produs cu 2 moduri** (Artist Post-Show pentru volum/Jackpot + Studio Live ca „second film crew” pentru festivaluri — recomandarea acestui plan) sau strict Modul Studio?
2. **Demo pe scenă:** Confirmăm demo-ul live filmat pe echipa noastră (100% conform Art. 9.1 / 9.5 / 10.2) + întrebăm organizatorii dacă pun la dispoziție un flux/material cu artiști Global Records?
3. **Privacy la demo:** Trimitem doar text (`strict_text_only`) sau activăm Contact Sheets (`consented_frames`) pe noi înșine pentru a demonstra live și detecția de „aura farming”?
4. **Hardware & declarare (Art. 4.6):** Ce laptop rulează daemon-ul (Mac-ul M5), ce cameră/telefon + placă de captură + microfon aducem și declarăm la confirmare?
5. **Model & buget API pentru concurs:** Mergem pe hibrid (Sonnet/Haiku Triage + Opus Director) cu plafon hard (ex. $15–20 pentru toată ziua + demo)?
6. **Împărțirea rolurilor:** Cine preia Rol A (Ingest + Greffier), Rol B (Claude + Montaj) și Rol C (UI + Șabloane + Demo)?

---

## 12. Părere sinceră: cât de inovativă e aplicația, unde sunt riscurile și ce face diferența

O evaluare fără cosmetizare (perspectivă de produs și de juriu, nu marketing): **ideea e foarte puternică — genul de proiect care chiar poate câștiga HACKSTAGE și poate evolua într-un produs real, nu doar un wrapper de API.**

### Ce este cu adevărat inovativ (avantaj real față de ce există azi)

1. **Un teritoriu aproape gol între două piețe existente:**
   - Tool-urile de *auto-clipping* cu scor de viralitate (OpusClip, Vizard, Munch) sunt construite pentru **podcasturi și streameri la birou** — sunt oarbe la muzică live, la instrumente, la dinamica unei scene și la reacția unei săli.
   - Camerele cu *auto-tracking* (OBSBOT, Insta360, Veo pentru sport) urmăresc o față sau o minge, dar **nu au creier editorial** — nu știu ce e o glumă, ce e „aura farming” sau care instrument conduce piesa.
   - Combinația dintre **analiza muzicală („ce auzi decide ce vezi”)** și **greffierul live (umor, crowd, aura, neprevăzute)** nu e rezolvată cap-coadă de nimeni la nivel de club/festival.
2. **Valoarea comercială a celor ~60 de secunde:**
   - Azi la festivaluri ai videografi + editor pe laptop în backstage care scoate 2 Reel-uri abia a doua zi dimineață, când valul emoțional al serii a trecut.
   - Un clip gata în **~1 minut, cât timp miile de oameni sunt încă în fața scenei cu telefonul în mână**, schimbă complet distribuția: artistul/festivalul îl poate posta în aceeași seară, iar publicul din sală îl preia imediat pe Story. Pentru un label (precum Global Records) sau un festival, asta înseamnă reach organic mult mai mare cu o fracțiune din costul unei echipe suplimentare de montaj.
3. **Maturitate rară de produs în alegerile deja făcute:**
   - Aveți deja un prototip funcțional cu tăieturi pe beat și decizii explicabile ([viewer/README.md](../viewer/README.md), [DESIGN.md](../DESIGN.md)), iar decizia marcată **decis** în [IDEI.md](IDEI.md) — **design determinist făcut de voi, NU generat de AI** — vă ferește de aspectul ieftin de „AI slop” al majorității generatoarelor de clipuri.

### Riscurile reale (ce poate strica ideea dacă nu e păzit)

- **Capcana „Virality Score”:** o cifră `88/100` pare gimmick dacă clipul vertical rezultat taie poanta la mijloc, greșește cuvântul cheie în subtitrare sau e un cadru blurat (`upscale 2,4×`). Atât juriul, cât și artiștii vor judeca aplicația 90% după **cât de bine arată și sună clipul pe telefon**, nu după dashboard.
- **Competiția reală nu e alt software, ci „videograful cu iPhone-ul / Sony FX3 de lângă scenă”:** o singură cameră fixă departe de scenă nu bate estetic un operator mobil. De aceea direcția de **Modul Studio conectat la camerele deja existente din club/festival** (NDI/SRT/PGM/stage cam) este cheia care transformă aplicația dintr-un demo interesant într-un produs pe care un festival sau un label chiar plătește.
- **Riscul de supradimensionare în 12 ore:** tentația la HACKSTAGE va fi să încercați să construiți și multi-cam, și 5 platforme de publicare, și analiză muzicală completă. În 12 ore, **un singur flux rock-solid care scoate un clip vertical curat și rapid bate de departe 5 funcții pe jumătate terminate**.

### Verdict pentru HACKSTAGE (12–13 Decembrie)

- **Poziționare:** extrem de memorabilă — analogia **„greffierului care și montează, și postează cât procesul încă merge”** se înțelege în 10 secunde și lovește direct atât criteriile mari de jurizare (Impact 30%, Funcționalitate 25%, Originalitate 20%, Aplicabilitate 15%), cât și tema **Jackpot** a organizatorilor.
- **Pariul câștigător:** dacă în cele 4 minute de pe scenă nu arătați doar slide-uri, ci **sistemul chiar filmează live echipa, transcrie în direct și scoate până în minutul 3 un clip vertical bun, cu subtitrări curate și șablon de brand, din ce tocmai s-a întâmplat în fața juriului**, aveți cel mai puternic tip de demo posibil la un hackathon.
