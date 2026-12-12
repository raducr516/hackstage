# Grefier

> **Ciornă (B12, 12 decembrie 2026).** Corectura, linkurile și capturile vin în B15-B16. Ce e între [paranteze drepte] se completează de oameni.

Grefier face clipuri verticale dintr-un concert în timp ce se cântă. Ascultă și privește sursele serii (camerele și mixul de la pupitru), le sincronizează pe sunet, găsește fazele care merită (un drop, un refren, o intrare), le montează pe bătăi și le pune în coadă, cu scor, motiv și eticheta de drepturi. Producătorul le aprobă de pe laptop sau de pe telefon.

Proiect pentru HACKSTAGE 2026 (12-13 decembrie). Tot codul s-a scris în timpul concursului (art. 5.2); vezi [`DECLARATIONS.md`](DECLARATIONS.md).

## Ce face

- **Surse sincronizate**: fiecare cameră e aliniată pe sunetul serii, cu decalajul și încrederea arătate.
- **Detectare**: semnalele sunetului și ale imaginii devin un jurnal al serii și o curbă de potențial; fazele apar cu scor (25 + 25 + 20 + 15 + 15), încredere și motivul într-o propoziție.
- **Montaj pe bătăi**: tăieturile cad pe bătaie, din mai multe unghiuri; „De ce așa” spune de ce fiecare cadru.
- **Coada de clipuri** 1080 × 1920: „gata” la scor de cel puțin 70 și încredere de cel puțin 0,6, altfel „de văzut”. Fiecare clip poartă „montat automat cu AI”.
- **Subtitrări** corectabile pe loc, în două stiluri.
- **Telefonul producătorului**: coada ca flux vertical, Aprobă / Respinge, „Asta!”.
- **Cifre**: cifrele serii și comparația cu momentele reluate de public.

## Cum se pornește

Cerințe: macOS pe Apple Silicon, Python 3.11 cu `uv`, Node 20+, `ffmpeg-full` din Homebrew (cu libass și `h264_videotoolbox`).

```sh
uv sync --extra ml                         # motorul și modelele (din cache-ul local)
./run                                      # serverul pe seara de exemplu, http://127.0.0.1:8701
npm --prefix web install --prefer-offline
npm --prefix web run dev                   # interfața, http://localhost:5173
```

O seară reală: pregătește filmările cu `tools/prepare_media.py`, apoi `GREFIER_MODE=live ./run` și `python -m engine.capture start presets/<seara>.json`. Detalii în `STATE-A.md` și `STATE-B.md`.

Testele: `./smoke` (motorul) și `.venv/bin/python -m pytest web/e2e -q` (interfața, cu Playwright).

## Cum e făcut

- `engine/`: Python, FastAPI și WebSocket; captura și randarea cu FFmpeg; modele locale (CLIP, AST, beat_this). Contractul dintre motor și interfață: [`CONTRACT.md`](CONTRACT.md).
- `web/`: React, Vite, TypeScript, Tailwind, zustand, hls.js. Spațiile Montaj, Detectare, Subtitrări și Cifre, pagina de telefon; Livrare și Setări sunt încă goale (B11).
- Imaginea și sunetul nu pleacă din laptop. Redactorul AI (Claude) e scris, dar oprit; fazele se aleg pe scorul local.

## Cifrele

[Din `docs/cifre.md` (A13), când există: clipuri pe oră, latența (mediana și percentila 90), secunde de captură pierdute, timpul de lucru pe clip, costul pe oră. Pagina Cifre din aplicație le arată pe cele din contract și spune ce lipsește.]

## Echipa

[Numele, rolurile.] Codul l-au scris agenți AI conduși de noi; cine ce a scris: [`DECLARATIONS.md`](DECLARATIONS.md).

## Pentru agenți: de citit întâi

- **Planul de lucru:** `docs/plan de lucru hackathon claude.md`
- **Regulamentul curent:** `docs/hackstage-rules-2026-12-11.txt`
- Planuri/idei de context: `docs/continuare aplicatie plan *.md`, `docs/IDEI.md`, `docs/PLAN.md`, `docs/raport-beach-please.md`
