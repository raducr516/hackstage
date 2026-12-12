# Agentul B: pornirea cu întârziere (12 decembrie, 11:30)

Completează `docs/spec-agent-B.md` și secțiunea 10 din plan. Planul rămâne sursa de adevăr; aici se schimbă doar orele de până la C1 și ce se taie ca B să ajungă la timp.

## Unde suntem la 11:16

- A a terminat A0 (10:30), A1 (11:05) și A2, pe `origin/work-a`. Contractul e la `0.3.0`. A lucrează cu un coordonator Fable 5.2 care pornește subagenți Opus 5.5 (D6 din `STATE-A.md`).
- B n-a pornit. `work-b` nu există, `web/` nu există, `STATE-B.md` e gol.
- A1 așteaptă deja unealta de pregătire: o filmare care nu e H.264, fără sunet sau cu număr variabil de cadre e refuzată cu trimitere la `tools/` (B0).
- A1 dă deja ce îi trebuie lui B2: `GET /api/state`, `/ws` cu `segment.added`, `source.updated`, `journal.appended`, `clock`, și lista HLS a copiei mici la `/media/sources/<id>/proxy.m3u8`. Portul lui A e 8701.
- Întârzierea vine din internetul slab al sălii.

## Două laptopuri

A rulează pe laptopul lui Cristi, B pe laptopul lui Tudor. Planul presupunea un singur laptop, deci se schimbă trei lucruri.

**Legătura dintre ele.** Singurul drum comun e git, prin GitHub. Pachetele sunt mici, deci merge și pe internetul slab. B aduce `origin/work-a` la începutul fiecărui bloc, ca în plan.

**Serverul lui A.** B nu se poate lega la `127.0.0.1:8701`, fiindcă acel server e pe alt laptop. Până la C1, B lucrează pe un server pornit pe laptopul lui, din codul lui A, în mod exemplu. Modul exemplu redă `fixtures/events.json` pe `/ws`, deci interfața vede date care se mișcă. Pentru B2 pe date vii sunt două căi:
1. Ambele laptopuri pe hotspotul nostru. Cristi pornește serverul lui A cu `GREFFIER_HOST=0.0.0.0 ./run` (variabila există deja în `run`, nu trebuie schimbat nimic în `engine/`) și spune adresa IP a laptopului lui. B se leagă la `http://<ip-cristi>:8701`. Adresa serverului e o setare a interfeței (variabilă de mediu Vite), cu `127.0.0.1:8701` implicit.
2. Dacă prima cale nu merge, B2 se verifică la C1 pe laptopul lui Cristi: acolo se aduce `work-b` și se pornește interfața lângă serverul lui A.

**Filmările.** Sunt doar pe laptopul lui Cristi. Nu se copiază prin internet. Unealta de pregătire și probele se rulează acolo, după ce Cristi aduce `work-b`. Dacă B are nevoie de o filmare pentru testul uneltei, o primește prin AirDrop sau stick, în `~/hackstage-date/` pe laptopul lui Tudor. Testul uneltei se poate face și pe o filmare generată cu ffmpeg.

## Laptopul lui Tudor, verificat la 11:20

- Node 22, npm, pnpm, uv: există. Cache-ul npm (4,2 GB) și cel uv (3,3 GB) sunt încălzite. Chromium pentru Playwright e în cache.
- `torch` nu e în cache-ul uv. `./run` face `uv sync --extra ml` dacă lipsește `.venv`, adică descarcă torch pe internetul slab. B face întâi `uv sync` simplu, fără `--extra ml`, ca `.venv` să existe. Modul exemplu nu are nevoie de torch.
- `ffmpeg-full` lipsește; există ffmpeg-ul obișnuit, cu `libx264`, `h264_videotoolbox` și `aac`. Pentru unealta de pregătire e destul: ea doar convertește, nu scrie text pe imagine. Unealta ia ffmpeg-ul din `GREFFIER_FFMPEG`, cu ffmpeg-ul de pe PATH ca rezervă.
- Schițele (`model-1-montaj.png`, „Radar”, „Telefonul producătorului”) nu sunt în `docs/`. Cine le are le copiază acolo înainte de B1. Fără ele, B1 urmează doar descrierea din fișă și spec.

## Pregătirea, 11:20-11:30 (Tudor)

Pașii 1-3 sunt făcuți la 11:30: `~/hackstage-b` există pe `work-b` (din `origin/work-a`, la A2), are setările și skill-urile copiate, `uv sync` a rulat fără torch în 7 s, iar `./run` răspunde pe 8701 în mod exemplu, cu contractul 0.3.0.


1. Dosarul lui B: worktree nou `~/hackstage-b` pe ramura `work-b`, pornit din `origin/work-a`.
2. Copiază acolo `.claude/settings.local.json` și `.claude/skills/` din `~/hackstage` (nu sunt în git), plus acest fișier și `docs/spec-agent-B.md`.
3. În `~/hackstage-b`: `uv sync`, fără extra. Apoi `./run` pornește serverul în mod exemplu pe 8701.
4. Îi spui lui Cristi: B vrea serverul lui A pe rețea până la 13:00, și minutele din care se taie probele.
5. Pornești sesiunea B0 în `~/hackstage-b`, cu mesajul de mai jos.

## Orarul nou până la C1

| Ora | Bloc | Ce intră | Ce se taie |
|---|---|---|---|
| 11:30-12:10 | B0 redus | `web/` cu Vite, React, TypeScript, Tailwind, shadcn/ui; rutele goale; tema; bara de sus pe exemple; unealta de pregătire în `tools/` (prioritară, A1 o cere) | probele trec la oameni sau la sfârșitul lui B3, dacă filmarea nu e pe mașina lui B; panourile redimensionabile trec în B1 |
| 12:10-13:00 | B1 redus | Surse sincronizate, Program (9:16, scor, cele cinci părți, Aprobă / Respinge), Clipurile serii, tabelul „De ce așa”, depozitul de stare cu tipurile din `CONTRACT.md` (acum 0.3.0), hls.js | o singură captură Playwright, la 1920 × 1080; 1440 × 900 trece în B7 |
| 13:00-13:15 | B2 redus | legat la serverul lui A, pe hotspot sau la masă pe laptopul lui Cristi: monitoarele redau `proxy_url`, insigna de sincronizare, butonul „Taie ultimele 20 s” (dacă A2 a dat ruta), bara de sus pe date vii | meniul „Seară nouă”: seara se pornește din terminal la C1; intră în B5 dacă rămâne timp |
| 13:15-13:30 | C1 | | |

De la 13:30 orarul revine la plan, cu o singură mutare: B3 se scurtează la 13:30-14:15, iar B4 primește 14:15-16:30. Restul (B5 la 16:30 și mai departe) rămâne la orele din plan.

## Ce nu se schimbă

- Un bloc, o sesiune; testul „Gata când” întâi; commit și push pe `work-b` la final (plan 7.1).
- B nu atinge `engine/`, `presets/`, `CONTRACT.md`; în `tools/` scrie doar unealta de pregătire.
- Ora de oprire de 15 minute rămâne, dar în blocurile reduse de mai sus nu se mai adaugă: la ora din tabel B predă ce are.

## Mesajul de pornire pentru B0 redus

> Ești agentul B. Execută blocul **B0** din `docs/plan de lucru hackathon claude.md`, după `docs/spec-agent-B.md` și `docs/plan-B-recuperare.md` (varianta redusă, 11:30-12:10). Întâi citește secțiunile 3, 6 și 7 din plan, fișa B0, `STATE-A.md`, `STATE-B.md` și `CONTRACT.md`. B rulează pe alt laptop decât A și nu are filmările: lucrează pe serverul local în mod exemplu, iar unealta o testezi pe o filmare generată cu ffmpeg. Nu rula `uv sync --extra ml` (internetul e slab). Fă întâi unealta de pregătire din `tools/`, fiindcă A1 o cere deja, apoi scheletul `web/`. Lucrează pas cu pas, fără subagenți. La 12:10 rulează testele, scrie `STATE-B.md`, fă commit și push pe `work-b`, apoi oprește-te.
