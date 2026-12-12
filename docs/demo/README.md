# Demo de rezervă și capturi README — Greffier (B15)

> **Simulare pe date sintetice — fără media reale, fără secrete.**
> Nu există încă înregistrarea primei repetiții umane. Acest pachet oferă un demo de rezervă local (sub 2 minute) și capturi curate ale interfeței reale pentru `README.md`, generate exclusiv din date sintetice (`GREFFIER_MODE=example` și clipuri sintetice în `/perete`).

## Ce este generat

1. **Video demo de rezervă (local, în afara git):**
   - `~/Movies/Greffier-B15/greffier-demo-rezerva-b15.mp4`
   - Format: MP4 H.264 (`yuv420p`, `1920 × 1080`, 30 fps, `+faststart`), durată sub 2 minute, fără pistă audio.
   - Include carduri de titlu și subtitrări scurte în română, plus marcaj permanent **„SIMULARE · DATE SINTETICE · FĂRĂ MEDIA REALE”**.
   - **Regulă:** niciun fișier video sau audio nu intră în git; scriptul blochează explicit salvarea MP4-ului în interiorul repository-ului.

2. **Capturi curate pentru `README.md` (în `docs/demo/`):**
   - `docs/demo/01-montaj.png` — Spațiul **Montaj** (`1920 × 1080`): Surse sincronizate, Program 9:16, Faze, De ce așa, Clipuri, Cronologie.
   - `docs/demo/02-detectare.png` — Spațiul **Detectare** (`1920 × 1080`): semnale, vârfuri și jurnal.
   - `docs/demo/03-subtitrari.png` — Spațiul **Subtitrări** (`1920 × 1080`): editare pe loc și cele două stiluri.
   - `docs/demo/04-livrare.png` — Spațiul **Livrare** (`1920 × 1080`): coadă pe stări, drepturi și Kitul serii.
   - `docs/demo/05-perete.png` — **Peretele de clipuri** (`1920 × 1080`): grilă 9:16 cu 12 clipuri sintetice.
   - `docs/demo/06-cifre.png` — Pagina **Cifre** (`1920 × 1080`): indicatori și transparență pe datele lipsă.
   - `docs/demo/07-telefon.png` — **Telefonul producătorului** (`390 × 844`): coadă verticală, Aprobă/Respinge și „Asta!”.

## Cum se re-rulează (inclusiv după finisajul B14)

Scriptul pornește un server FastAPI izolat (`GREFFIER_MODE=example`, `GREFFIER_NO_CALLS=1`) și un server Vite izolat pe porturi libere, folosește un browser Chromium izolat cu `--user-data-dir` temporar și oprește procesele la final. Nu atinge serverele deja pornite.

```sh
# Regenerează atât MP4-ul local, cât și cele 7 capturi PNG
.venv/bin/python web/e2e/record_demo_b15.py

# Doar capturile PNG (rapid, ~10 s)
.venv/bin/python web/e2e/record_demo_b15.py --shots-only

# Altă destinație pentru MP4 (obligatoriu în afara repo-ului)
.venv/bin/python web/e2e/record_demo_b15.py --out ~/Movies/Greffier-B15/greffier-demo-final.mp4

# Verifică artefactele generate (dimensiuni PNG, MP4 <= 120 s, fără media în repo)
.venv/bin/python -m pytest web/e2e/test_demo_b15.py -q
```

## Capturi (interfața reală, date sintetice)

- [01 — Montaj](01-montaj.png)
- [02 — Detectare](02-detectare.png)
- [03 — Subtitrări](03-subtitrari.png)
- [04 — Livrare](04-livrare.png)
- [05 — Perete](05-perete.png)
- [06 — Cifre](06-cifre.png)
- [07 — Telefon](07-telefon.png)

## Publicare (manuală, la predare)

- Nu am publicat nimic automat.
- Pentru predare, încărcați fie înregistrarea primei repetiții umane (când există), fie `~/Movies/Greffier-B15/greffier-demo-rezerva-b15.mp4` în **Google Drive cu acces nominal** (restricționat explicit doar la conturile juriului și ale organizatorului).
- Dacă organizatorul interzice afișarea filmărilor reale în video-ul demo, acest MP4 de rezervă (100% interfață pe date sintetice) respectă deja restricția fără alte tăieturi.

## Limite cunoscute

- **Fără înregistrare umană / fără voce:** video-ul este mut (fără voiceover) și se bazează pe titluri scurte în română.
- **Fără media reale:** monitoarele de camere și player-ele de clipuri arată stările din modul exemplu / date sintetice (nu redau filmări reale de concert).
- **UI în paralel (B14):** dacă B14 schimbă spațierile sau textele după această generare, re-rulați `.venv/bin/python web/e2e/record_demo_b15.py` la final.
