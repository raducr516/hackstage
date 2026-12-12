# Lista de predare — Grefier (HACKSTAGE 2026)

Pregătită în blocul B16 (12 decembrie 2026), conform secțiunii 16 din [`docs/plan de lucru hackathon claude.md`](plan%20de%20lucru%20hackathon%20claude.md) și regulamentului [`docs/hackstage-rules-2026-12-11.txt`](hackstage-rules-2026-12-11.txt) (art. 5.2, 5.5, 8.4, 9.1–9.5).

**Termen regulament:** duminică, 13 decembrie 2026, ora 10:00 (art. 5.5). **Țintă echipă:** trimitere la 09:15, verificare din cont extern la 09:30.

## Stare curentă a bazei verificate

- **Ramura verificată:** `work-b` (`8744b00` + modificări locale B14–B16 necomise), contract `0.12.0` (include A0–A9 + A9T parțial, B0–B16).
- **Diferență față de `origin/work-a` (`e9f5c6d`, tag `aw`, contract `0.13.0`) — de integrat separat:**
  - 8 commituri în plus pe `origin/work-a` (`ec3d14e` AV, `23eff25`..`07f3e4b` A9T complet, `8a6d22a`..`e9f5c6d` AW);
  - adaugă dependența nouă `anthropic>=2.20.0` (`2.20.0` în `uv.lock`) în `pyproject.toml` și `uv.lock`;
  - ridică [`CONTRACT.md`](../CONTRACT.md) la `0.13.0` (`Cut.shot`, `Cut.move`, `clip.judged`, registrul unificat `Cost`).
  - Integrarea în `work-b` / `main`, actualizarea `DECLARATIONS.md` după instalarea `anthropic` și adaptarea interfeței la `0.13.0` se fac separat înainte de eticheta `final`.

## 1. Verificat local în repo (dovezi automate, `work-b`)

- [x] **Igiena repository-ului** (`engine/tests/test_hygiene.py`): niciun fișier video/audio, nicio cheie API, niciun `.env` și niciun răspuns înregistrat în `git ls-files`; `.gitignore` acoperă `data/`, `.env`, `*.mp4`, `*.wav`, `node_modules/`, `.venv/`.
- [x] **Istoricul git începe în timpul concursului** (art. 5.2): primul commit `4201cd4` este din 12 decembrie 2026, ora 10:01:53 (plan și regulament), iar primul cod `4d94115` din 10:15:42.
- [x] **Contractul și exemplele valide** (`engine/tests/test_fixtures.py`, `tools.smoke_server`).
- [x] **Documentele de predare actualizate și linkurile interne verificate**: [`README.md`](../README.md), [`DECLARATIONS.md`](../DECLARATIONS.md), [`docs/predare.md`](predare.md), [`docs/date.md`](date.md), [`docs/demo-scenariu.md`](demo-scenariu.md), [`docs/intrebari-juriu.md`](intrebari-juriu.md), [`docs/prezentare/grefier-juriu.html`](prezentare/grefier-juriu.html), [`docs/prezentare/grefier-juriu.pdf`](prezentare/grefier-juriu.pdf), [`docs/prezentare/grefier-juriu.pptx`](prezentare/grefier-juriu.pptx).

## 2. Integrări și artefacte tehnice rămase înainte de `final`

- [ ] **Integrare `origin/work-a` (`e9f5c6d`, tag `aw`)**: unire în `work-b` / `main`, verificare dependență `anthropic>=2.20.0` în `.venv` și actualizare `DECLARATIONS.md`.
- [ ] **Testul scurt `./smoke` complet** pe mașina cu `ffmpeg-full` (cu `libass`), inclusiv verificarea că niciun test nu face apeluri API.
- [ ] **Cifrele reale (A13)**: generare `docs/cifre.md` și completarea valorilor `[de completat după A13]` în [`README.md`](../README.md) și pe slide-ul 4 din prezentare (`grefier-juriu.html`, `.pdf`, `.pptx`).
- [x] **Capturi B15 generate și legate în `README.md`**: [`01-montaj.png`](demo/01-montaj.png), [`02-detectare.png`](demo/02-detectare.png), [`03-subtitrari.png`](demo/03-subtitrari.png), [`04-livrare.png`](demo/04-livrare.png), [`05-perete.png`](demo/05-perete.png), [`06-cifre.png`](demo/06-cifre.png), [`07-telefon.png`](demo/07-telefon.png) și [`docs/demo/README.md`](demo/README.md) există pe disc și sunt legate din [`README.md`](../README.md) (de inclus în commitul final și de confirmat vizual de echipă, art. 9.5).
- [ ] **Video demo (≤ 2 minute, link privat)**: există doar varianta locală de rezervă din B15 (sintetic, fără sunet, ≤ 2 min, în afara git — vezi [`docs/demo/README.md`](demo/README.md)); rămâne de înregistrat prima repetiție umană (sau de ales varianta de rezervă) și de încărcat la link privat (fără materiale nepermise în afara evenimentului, art. 9.1–9.3).
- [ ] **Eticheta `final` pe `main`** (plan §16, țintă 08:00), cu toate modificările curate și comise.

## 3. Confirmări umane și acces extern (de bifat de echipă)

- [ ] **Completare secțiune Echipă** (nume și roluri) în [`README.md`](../README.md).
- [ ] **Clarificare „Necunoscute” din [`DECLARATIONS.md`](../DECLARATIONS.md)**:
  - licența ponderilor CLIP ViT-L/14 (`openai/clip-vit-large-patch14`) sau decizia de înlocuire;
  - `ffmpeg -version` pe laptopul lui Cristi (verificare opțiuni compilare);
  - sursa exactă și acordul scris pentru filmările `cinestudy` în [`docs/date.md`](date.md).
- [ ] **Revizuire finală de către oameni** a [`README.md`](../README.md), [`DECLARATIONS.md`](../DECLARATIONS.md) și a răspunsurilor din [`docs/intrebari-juriu.md`](intrebari-juriu.md).
- [ ] **Acces de citire la repository-ul privat** acordat conturilor comunicate de Organizator și juriu (art. 5.5).
- [ ] **Link prezentare (≤ 5 pagini)** încărcat și trecut în [`README.md`](../README.md) și formularul de predare.
- [ ] **Link privat video demo (≤ 2 minute)** încărcat și trecut în [`README.md`](../README.md) și formularul de predare.
- [ ] **Verificare din cont extern / străin** (09:30): accesul la repo, linkul prezentării și linkul video-ului demo se deschid fără erori de permisiune.
- [ ] **Trimitere oficială a predării** (țintă 09:15, limită absolută 10:00, art. 5.5) și confirmare de primire.

## 4. Obligații după predare și după eveniment (regulament)

- [ ] **Disponibilitate 12 luni** (art. 5.5 și art. 8.4): repository-ul, prototipul și materialele predate rămân accesibile Organizatorului pe toată Perioada de opțiune (12 luni).
- [ ] **Ștergerea materialelor organizatorului** (art. 9.1–9.3): după anunțarea câștigătorilor, materialele puse la dispoziție de Organizator și clipurile generate din ele se șterg, dacă Organizatorul nu indică altfel.
