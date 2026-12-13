# Greffier

Greffier face clipuri verticale (1080 × 1920) dintr-un concert în timp ce se cântă. Merge universal, de la o singură înregistrare la mai multe camere și mixul de la pupitru: sincronizează sursele pe sunet, detectează fazele care merită (un drop, un refren, o intrare, o reacție a sălii), le montează pe bătăi și măsuri cu reîncadrare pe subiect și cameră virtuală, și le pune în coadă cu scor, motiv și etichetă de drepturi. Producătorul aprobă de pe laptop sau de pe telefon.

Proiect construit pentru **HACKSTAGE 2026** (12–13 decembrie 2026). Tot codul a fost scris în timpul concursului (art. 5.2 din regulament; istoricul git începe pe 12 decembrie 2026, ora 10:01). Lista completă a pachetelor, modelelor, datelor și contribuțiilor AI este în [`DECLARATIONS.md`](DECLARATIONS.md).

## Ce am construit în cele 24 de ore

În `main`, motorul e la versiunea `0.20.0` a [contractului](CONTRACT.md). Interfața B0–B16 a fost scrisă pe versiunea `0.14.0`; ce a adus motorul după aceea e descris în secțiunile 10–13 ale contractului.

- **Captură și sincronizare (`engine/capture`, `engine/sync`)**: proces FFmpeg separat pe fiecare sursă (arhivă fără recodare, copie mică HLS, audio 16 kHz mono), index SQLite WAL pe ceasul serii, verificare la pornire (H.264, sunet, cadre constante) și sincronizare pe sunet cu decalaj și încredere.
- **Analiză și detectare (`engine/signals`, `engine/moments`)**: detectarea tăieturilor și clasificarea unghiurilor cu CLIP ViT-L/14, semnale audio și bătăi/măsuri cu AST + `beat_this`, jurnalul serii, curba de potențial și scorul pe 5 criterii (`25 + 25 + 20 + 15 + 15`) cu încredere separată. Prag de coadă: „gata” la scor ≥ 70 și încredere ≥ 0,6, altfel „de văzut”.
- **Montaj, reîncadrare și randare (`engine/edit`, `engine/render`)**: montaj pe bătăi cu explicație pe fiecare cadru („De ce așa”), reîncadrare pe subiect și cameră virtuală cu RT-DETRv2 R18 și YuNet (`engine/signals/people.py`), randare verticală 1080 × 1920 cu marcaj „Montat automat cu AI” (art. 9.2).
- **Ultimul cuvânt al AI-ului (`engine/judge`)**: după randare, Claude Opus 5.5 primește câteva cadre mici din clip și răspunde la întrebări fixe: fața e întreagă, ochii și gura sunt în imagine, cadrul e clar, cineva cântă. O regulă locală hotărăște din răspunsuri. Un clip refuzat se reface o singură dată, cu alt plan. Dacă nici a doua oară nu trece, ajunge la „de văzut”, cu motivul scris. În aceeași cerere, Claude vede și trei cadre din secundele de după capătul clipului: dacă acesta se oprește în mijlocul unui gest sau al unui schimb cu publicul, clipul e prelungit o singură dată, cu cel mult 6 secunde.
- **Imaginea pe cel care cântă (`engine/edit`)**: pentru fereastra fazei, Claude completează un tabel pe secunde cu cine cântă și ce arată fiecare cameră, iar planificatorul alege camerele după el. Fără Claude, alegerea se face din măsurătorile locale.
- **Texte și subtitrări (`engine/render`)**: două stiluri, subtitrări cu timpi pe cuvinte și textul de sus așezat unde nu acoperă o față.
- **Camere și sunet adăugate în timpul serii (`engine/capture`)**: o filmare trimisă de pe telefon sau de pe laptop se aliniază pe sunet și intră în montaj, iar o cameră poate fi scoasă. Sunetul unui clip vine dintr-o singură înregistrare: intrarea de sunet a serii (fișier sau placă de sunet) ori, când lipsește, camera cu sunetul cel mai curat.
- **Chatul (`engine/chat`)**: o cerere scrisă, de exemplu „fă-l mai scurt” sau „ține-l mai mult pe solist”, dă un clip nou în câteva secunde, iar cel vechi rămâne. Cererile simple se înțeleg prin reguli locale, celelalte prin Claude.
- **Fără oprire (`engine/core/supervisor.py`)**: procesele căzute sunt repornite, iar detectarea își reia fazele de unde rămăsese.
- **Filmări de festival (`engine/edit/reframe.py`, `engine/edit/fill.py`, `engine/render/look.py`)**: un interpret care se mișcă e urmărit în fereastra verticală, imaginea plată (log) e corectată la randare, iar filmările fără sunet comun cu seara (public, dronă) intră ca imagini de umplutură peste sunetul filmării principale.
- **Demo într-o comandă (`tools/demo.py`)**: `./demo` pornește seara la rece, cu modelele încărcate înaintea primului cadru, iar `./demo reset` oprește tot ce a pornit. Fără internet, seara merge mai departe pe răspunsurile înregistrate la repetiție sau pe decizia locală.
- **Interfața web (`web/`)**:
  - **Montaj** (`/montaj`): surse sincronizate cu redare HLS, Program 9:16 cu ghidajele zonelor rezervate TikTok/Instagram, tabelul „De ce așa”, lista clipurilor, cronologia pe canvas (modurile „seara” și „clipul”), „Asta!” și aprobare/respingere din taste (`A`/`R`).
  - **Detectare** (`/detectare`): semnalele ultimelor minute, curba fazei curente și jurnalul serii cu căutare.
  - **Subtitrări** (`/subtitrari`): lista textelor cu timpi, editare pe loc și cele două stiluri alături.
  - **Livrare** (`/livrare`): coada pe stări, etichetele de drepturi (`al nostru`, `cu acord scris`, `material organizator: doar previzualizare` — cu blocarea descărcării, partajării și excludere din kit), kitul serii cu texte de postare și cod QR.
  - **Setări** (`/setari`): profil (`Label` / `UGC`), stil, plafon și mod de cost, starea surselor (decalaj, derivă, goluri) și dialogul „Adaugă o cameră”.
  - **Cifre** (`/cifre`): cifrele din contract și comparația cu harta momentelor reluate.
  - **Perete** (`/perete`): grilă responsive 9:16 pentru proiector, previzualizare video, filtre și mod ecran complet.
  - **Telefon** (`/telefon`): coada ca flux vertical, Aprobă/Respinge, butonul „Asta!”, chat și fluxul „Trimite o filmare”.
  - **Finisaj proiector și taste rapide (B14)**: pornire pe tot ecranul cu `/montaj?proiector=1` (sau `?fullscreen=1`), stări goale și de eroare (`EmptyState`, `ErrorBoundary`), dialog de taste rapide (`?`): `1`–`7` schimbă spațiile de lucru (`Montaj`, `Detectare`, `Subtitrări`, `Livrare`, `Perete`, `Setări`, `Cifre`), `A` / `R` aprobă/respinge, `M` marchează „Asta!”, `J` / `K` clipul următor/anterior, `F` ecran complet, `Esc` închide/iese (oprite automat în câmpuri de text).
- **Unelte și materiale**: pregătire filmări (`tools/prepare_media.py`), validare fișiere de adevăr (`tools/truth.py`, `docs/adevar/`), prezentarea în 7 slide-uri și varianta PowerPoint în 5 slide-uri, scenariul de 4 minute și lista de predare.

## Cum se pornește

Cerințe: macOS pe Apple Silicon, Python 3.11 cu `uv`, Node 20+, `ffmpeg-full` din Homebrew (cu `libass` și `h264_videotoolbox`, implicit `/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg` sau prin `GREFFIER_FFMPEG`).

Cerințele sunt pentru laptopul pe care rulează motorul. Interfața se deschide în orice browser, de pe orice calculator sau telefon din aceeași rețea.

**Cheia Claude nu e în depozit.** Calitatea clipurilor arătate la demo vine cu Claude Opus 5.5: el se uită la cadrele camerelor, scrie textul și își dă ultimul cuvânt pe fiecare clip. Pe alt laptop, fără o cheie proprie în `.env`, aplicația merge mai departe doar cu măsurătorile ei locale, iar clipurile ies mai slabe. Cum se pune cheia: [`docs/filmari-de-test.md`](docs/filmari-de-test.md), secțiunea 4.

```sh
uv sync --extra ml                         # motorul și modelele (din cache-ul local)
./run                                      # serverul în mod exemplu, http://127.0.0.1:8701
npm --prefix web install --prefer-offline
npm --prefix web run dev                   # interfața, http://localhost:5173
```

Pentru proiector (1920 × 1080, mod ecran complet): deschide `http://localhost:5173/montaj?proiector=1` (tasta `F` comută ecranul complet, tasta `?` afișează lista tastelor rapide).

Seara de demo (patru camere și mixul de la pupitru, la viteză reală; pașii sunt în [`docs/demo-scenariu.md`](docs/demo-scenariu.md)):

```sh
./demo                                     # pornește seara; scrie un rând când e live (cere GREFFIER_D8=da și cheia în .env)
./demo --offline                           # fără internet și fără cheie, pe răspunsurile de la repetiție
./demo reset                               # oprește tot ce a pornit demo-ul și curăță seara
```

O seară reală dintr-un preset:

```sh
.venv/bin/python -m tools.prepare_media <filmare> --out-name <nume>   # dacă filmarea cere conversie
./run presets/<preset>.json --speed 4                                  # captură + analiză + server live
```

Filmările de test (patru camere și mixul de sunet), unde se pun și cum se pornește demo-ul pe ele, cu sau fără cheie Claude: [`docs/filmari-de-test.md`](docs/filmari-de-test.md). Tot acolo, la secțiunea 5, sunt pașii pentru o seară din filmările tale.

Testele:

```sh
./smoke                                    # motorul și verificările C1 (fără apeluri API)
.venv/bin/python -m pytest web/e2e -q      # interfața, cu Playwright
npm --prefix web run build                 # verificare TypeScript + bundle producție
```

## Cum e făcut

- `engine/`: Python 3.11, FastAPI, WebSocket, SQLite WAL, FFmpeg; modele locale încărcate doar din cache (`local_files_only=True`: CLIP ViT-L/14, AST, `beat_this`, RT-DETRv2 R18, YuNet). Contractul motor–interfață: [`CONTRACT.md`](CONTRACT.md).
- `web/`: React 19, Vite, TypeScript, Tailwind CSS, Zustand, `hls.js`, `react-resizable-panels`, `lucide-react`, fontul Archivo local.
- Datele de test și etichetele de drepturi: [`docs/date.md`](docs/date.md). Niciun fișier video/audio, nicio cheie și niciun răspuns înregistrat nu intră în git (verificat de `engine/tests/test_hygiene.py`).
- Greffier poate rula local. Cu API-ul Claude activat, motorul poate trimite cadre mici pentru analiză. Vezi [modurile de rulare](docs/filmari-de-test.md) și [declarațiile](DECLARATIONS.md).

## Cifrele

Măsurate până acum pe motor și interfață (`STATE-A.md`, `STATE-B.md`):

- **Captură (A1, Apple M5)**: 3 surse reale 720p24 la viteză reală (x1) — 50 % dintr-un nucleu (vârf 66 %, ~5 % din mașină), 0,000 s goluri pe proba de 3 minute la x4; 3 camere + mix la x1 — 61 % (vârf 74 %).
- **Detecție oameni (A9, Apple M5 MPS)**: RT-DETRv2 R18 la 25–29 ms pe cadru (intrare 512 × 512 din copia mică 640 × 360).
- **Teste automate**: igienă repo (`engine/tests/test_hygiene.py`), validare contract și exemple (`engine/tests/test_fixtures.py`), server exemplu (`tools.smoke_server`) și suitele Playwright (`web/e2e`).

Cifrele probei lungi (A13, [`docs/cifre.md`](docs/cifre.md)): 65,9 minute la viteză reală, două piese reluate pe rând, cu apelurile la Claude pornite.

- Clipuri pe oră: 41,0 (45 de clipuri în toată proba)
- Latența de la sfârșitul fazei la clip gata (mediană / p90): 61,5 s / 76,5 s
- Secunde de captură pierdute: 0,00 s (0 segmente lipsă, 0 reporniri de procese)
- Cost AI pe oră: 8,96 $ (9,85 $ pe toată proba, 0,22 $ pe clip)
- Suprapunere cu primele 3 momente reluate de public: nemăsurată, fiindcă harta reală a reluărilor nu a venit cu filmările

## Limite cunoscute

- **Interfața e în urma motorului.** Interfața a fost scrisă pe contractul 0.14.0 și adusă la zi doar în parte: arată scorul pe maximele fazei, eticheta „de la repetiție” pe clipurile de rezervă, „fără internet” lângă cost și „umplutură” pe filmările fără sunet comun cu seara. Sunetul serii, adăugarea unei intrări de sunet, imaginea corectată și ora filmării unei surse merg prin API, dar nu au încă loc în interfață.
- **Filmări de festival.** Pe filmări făcute din mână, clipul iese bine cât interpretul rămâne în cadru. Rămân greșeli pe care le prinde doar judecătorul, iar uneori nici el: interpretul care iese din cadru la sfârșitul filmării, cadrul în contralumină, oameni din echipă sau paznici prinși în imaginile cu publicul.
- **Motorul rulează doar pe macOS, pe Apple Silicon.** Randarea folosește codorul `h264_videotoolbox`, captura de pe dispozitive folosește `avfoundation`, iar pornirea și oprirea proceselor sunt scrise pentru macOS (`run`, `demo` și `smoke` sunt scripturi de shell). Pe Windows nu a fost încercat.
- **Postarea** pe TikTok, Instagram și YouTube Shorts nu e construită. Kitul serii dă fișierele și textele de postare.
- **Intrarea de sunet de pe un dispozitiv** (placă de sunet) e verificată doar prin teste: pe laptopul de lucru, macOS nu a dat procesului acces la microfon. Intrarea de sunet din fișier e verificată pe filmările de test.
- **Material de probă**: filmările `cinestudy` au ~3–4 minute pe piesă, așa că proba lungă de 65,9 minute reia două piese pe rând. Harta „cele mai reluate momente” nu a venit cu filmările.
- **Mediu local**: rularea completă a `./smoke` (inclusiv randarea cu subtitrări) necesită `ffmpeg-full` cu `libass`.
- **Reîncadrare (A9)**: cadrele fără față vizibilă (inclusiv detaliul de mâini pe instrument) sunt filtrate de regula de vizibilitate a feței; pe transmisia montată de regie nu se aplică camera virtuală.

## Materiale de demo și predare

- **Prezentare (HTML și PDF cu 7 slide-uri, versiune PowerPoint cu 5 slide-uri)**: [`docs/prezentare/greffier-juriu.html`](docs/prezentare/greffier-juriu.html) · [`docs/prezentare/greffier-juriu.pdf`](docs/prezentare/greffier-juriu.pdf) · [`docs/prezentare/greffier-juriu.pptx`](docs/prezentare/greffier-juriu.pptx)
- **Site de prezentare** — [Greffier](landing/index.html)
- **Link public/privat prezentare**: `[de completat de oameni]`
- **Video demo (link privat pentru juriu/organizator)**: `[de completat de oameni — încărcare privată pending]`
- **Clipuri făcute de aplicație**: patru clipuri de probă (trei din filmări de festival, unul din demo-ul de studio) sunt pe ramura [`clipuri-demo`](https://github.com/raducr516/hackstage/tree/clipuri-demo), lângă o notă despre filmările originale. Acestea nu sunt în depozit: sunt mari și nu știam dacă avem voie să le facem publice.
- **Demo local de rezervă (B15, sintetic, fără sunet, ≤ 2 min)**: generat local în afara git (`~/Movies/Greffier-B15/greffier-demo-rezerva-b15.mp4`, doar interfață pe date sintetice, fără media reale); detalii și comandă de regenerare în [`docs/demo/README.md`](docs/demo/README.md).
- **Capturi aplicație (B15, date sintetice)**:
  - [Montaj](docs/demo/01-montaj.png) · [Detectare](docs/demo/02-detectare.png) · [Subtitrări](docs/demo/03-subtitrari.png) · [Livrare](docs/demo/04-livrare.png) · [Perete](docs/demo/05-perete.png) · [Cifre](docs/demo/06-cifre.png) · [Telefon](docs/demo/07-telefon.png)
- **Scenariul demonstrației (4 minute)**: [`docs/demo-scenariu.md`](docs/demo-scenariu.md)
- **Întrebări probabile ale juriului**: [`docs/intrebari-juriu.md`](docs/intrebari-juriu.md)
- **Lista de predare**: [`docs/predare.md`](docs/predare.md)

## Echipa

`[Numele și rolurile membrilor echipei — de completat de oameni.]` Codul, testele și documentele tehnice au fost scrise de agenți AI conduși de echipă; detalii verificabile în [`DECLARATIONS.md`](DECLARATIONS.md).

## Documente de referință în repo

- Planul de lucru: [`docs/plan de lucru hackathon claude.md`](docs/plan%20de%20lucru%20hackathon%20claude.md)
- Regulamentul curent: [`docs/hackstage-rules-2026-12-11.txt`](docs/hackstage-rules-2026-12-11.txt)
- Contractul API și WebSocket: [`CONTRACT.md`](CONTRACT.md)
- Datele și drepturile materialelor: [`docs/date.md`](docs/date.md)
- Declarațiile (art. 5.2): [`DECLARATIONS.md`](DECLARATIONS.md)
