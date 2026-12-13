# Lista de predare — Greffier (HACKSTAGE 2026)

Pregătită în blocul B16 (12 decembrie 2026), conform secțiunii 16 din [`docs/plan de lucru hackathon claude.md`](plan%20de%20lucru%20hackathon%20claude.md) și regulamentului [`docs/hackstage-rules-2026-12-11.txt`](hackstage-rules-2026-12-11.txt) (art. 5.2, 5.5, 8.4, 9.1–9.5).

**Termen regulament:** duminică, 13 decembrie 2026, ora 10:00 (art. 5.5). **Țintă echipă:** trimitere la 09:15, verificare din cont extern la 09:30.

## Integrare din 13 decembrie

- Motorul e la [contractul 0.20.0](../CONTRACT.md), la punctul de control `c16` (blocurile A0–A15, AS și filmările de festival). Interfața B0–B16 a fost scrisă pe contractul 0.14.0 și merge cu motorul de acum; ce nu arată încă e scris în README, la „Limite cunoscute”.
- Demo-ul pornește cu `./demo` și se oprește cu `./demo reset`; pașii sunt în [`docs/demo-scenariu.md`](demo-scenariu.md), secțiunea 0b. Motorul are rutele pentru adăugarea și scoaterea camerelor (A12), iar butonul „Adaugă o cameră” e în Montaj.
- [Site-ul Greffier](../landing/index.html), [PDF-ul cu 7 slide-uri](prezentare/greffier-juriu.pdf) și [varianta PowerPoint cu 5 slide-uri](prezentare/greffier-juriu.pptx) sunt incluse.

## 1. Verificat local în repo (dovezi automate, `work-b`)

- [x] **Igiena repository-ului** (`engine/tests/test_hygiene.py`): niciun fișier video/audio, nicio cheie API, niciun `.env` și niciun răspuns înregistrat în `git ls-files`; `.gitignore` acoperă `data/`, `.env`, `*.mp4`, `*.wav`, `node_modules/`, `.venv/`.
- [x] **Istoricul git începe în timpul concursului** (art. 5.2): primul commit `4201cd4` este din 12 decembrie 2026, ora 10:01:53 (plan și regulament), iar primul cod `4d94115` din 10:15:42.
- [x] **Contractul și exemplele valide** (`engine/tests/test_fixtures.py`, `tools.smoke_server`).
- [x] **Documentele de predare actualizate și linkurile interne verificate**: [`README.md`](../README.md), [`DECLARATIONS.md`](../DECLARATIONS.md), [`docs/predare.md`](predare.md), [`docs/date.md`](date.md), [`docs/demo-scenariu.md`](demo-scenariu.md), [`docs/intrebari-juriu.md`](intrebari-juriu.md), [`docs/prezentare/greffier-juriu.html`](prezentare/greffier-juriu.html), [`docs/prezentare/greffier-juriu.pdf`](prezentare/greffier-juriu.pdf), [`docs/prezentare/greffier-juriu.pptx`](prezentare/greffier-juriu.pptx).

## 2. Integrări și artefacte tehnice rămase înainte de `final`

- [x] **Testul scurt `./smoke` complet** pe mașina cu `ffmpeg-full` (cu `libass`): trecut de două ori la rând la punctul de control `c16` (153 s și 155 s), împreună cu testele rapide (607 trecute), toate fără apeluri API.
- [x] **Cifrele reale (A13)**: [`docs/cifre.md`](cifre.md) e generat, iar [`README.md`](../README.md) are valorile. La 13 dec, 07:50, în depozit nu mai apare nicio valoare lipsă. Slide-urile cu cifre din prezentare le verifică echipa înainte de încărcare.
- [x] **Capturi B15 generate și legate în `README.md`**: [`01-montaj.png`](demo/01-montaj.png), [`02-detectare.png`](demo/02-detectare.png), [`03-subtitrari.png`](demo/03-subtitrari.png), [`04-livrare.png`](demo/04-livrare.png), [`05-perete.png`](demo/05-perete.png), [`06-cifre.png`](demo/06-cifre.png), [`07-telefon.png`](demo/07-telefon.png) și [`docs/demo/README.md`](demo/README.md) există pe disc și sunt legate din [`README.md`](../README.md) (de inclus în commitul final și de confirmat vizual de echipă, art. 9.5).
- [ ] **Video demo (≤ 2 minute, link privat)**: făcut pe 13 dec (1 min 46 s, cu sunet): aplicația rulând pe filmări de festival, de la live până la clipurile din coadă. E în afara git, pe laptopul de lucru. Rămâne de încărcat la un link privat, când hotărăște echipa. Varianta de rezervă din B15 (sintetică, fără sunet) e descrisă în [`docs/demo/README.md`](demo/README.md).
- [x] **Eticheta `final` pe `main`** (plan §16): pusă pe 13 dec, pe punctul de control `c19`, după verificarea privirii de după sfârșitul clipului.

## 3. Confirmări umane și acces extern (de bifat de echipă)

- [ ] **Completare secțiune Echipă** (nume și roluri) în [`README.md`](../README.md).
- [ ] **Clarificare „Necunoscute” din [`DECLARATIONS.md`](../DECLARATIONS.md)**:
  - licența ponderilor CLIP ViT-L/14 (`openai/clip-vit-large-patch14`) sau decizia de înlocuire;
  - `ffmpeg -version` pe laptopul lui Cristi (verificare opțiuni compilare);
  - sursa exactă și acordul scris pentru filmările `cinestudy` în [`docs/date.md`](date.md).
- [ ] **Revizuire finală de către oameni** a [`README.md`](../README.md), [`DECLARATIONS.md`](../DECLARATIONS.md) și a răspunsurilor din [`docs/intrebari-juriu.md`](intrebari-juriu.md).
- [ ] **Acces de citire la repository-ul privat** acordat conturilor comunicate de Organizator și juriu (art. 5.5).
- [ ] **Prezentarea ca PDF** (cerută la predare): [`prezentare/greffier-juriu.pdf`](prezentare/greffier-juriu.pdf) e în depozit (7 pagini; varianta PowerPoint are 5). Se încarcă în formularul de predare, iar linkul se trece în [`README.md`](../README.md).
- [ ] **Link privat video demo (≤ 2 minute)** încărcat și trecut în [`README.md`](../README.md) și formularul de predare.
- [ ] **Exportul conversației AI din timpul construcției** (fișier `.md`, cerut de organizatori pentru puncte în plus): făcut pe laptopul de lucru pentru partea A, fără parole, chei, adrese de e-mail și linkuri de transfer. Nu e în depozit, pentru că pomenește filmările primite de la organizator. Se încarcă odată cu predarea, după ce îl citește un om. Partea B își face exportul ei.
- [ ] **Verificare din cont extern / străin** (09:30): accesul la repo, linkul prezentării și linkul video-ului demo se deschid fără erori de permisiune.
- [ ] **Trimitere oficială a predării** (țintă 09:15, limită absolută 10:00, art. 5.5) și confirmare de primire.

## 4. Obligații după predare și după eveniment (regulament)

- [ ] **Disponibilitate 12 luni** (art. 5.5 și art. 8.4): repository-ul, prototipul și materialele predate rămân accesibile Organizatorului pe toată Perioada de opțiune (12 luni).
- [ ] **Ștergerea materialelor organizatorului** (art. 9.1–9.3): după anunțarea câștigătorilor, materialele puse la dispoziție de Organizator și clipurile generate din ele se șterg, dacă Organizatorul nu indică altfel. Asta include ramura `clipuri-demo`, care ține trei clipuri făcute din filmările de festival.
