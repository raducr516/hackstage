# Grefier

Grefier face clipuri verticale (1080 × 1920) dintr-un concert în timp ce se cântă. Merge universal, de la o singură înregistrare la mai multe camere și mixul de la pupitru: sincronizează sursele pe sunet, detectează fazele care merită (un drop, un refren, o intrare, o reacție a sălii), le montează pe bătăi și măsuri cu reîncadrare pe subiect și cameră virtuală, și le pune în coadă cu scor, motiv și etichetă de drepturi. Producătorul aprobă de pe laptop sau de pe telefon.

Proiect construit pentru **HACKSTAGE 2026** (12–13 decembrie 2026). Tot codul a fost scris în timpul concursului (art. 5.2 din regulament; istoricul git începe pe 12 decembrie 2026, ora 10:01). Lista completă a pachetelor, modelelor, datelor și contribuțiilor AI este în [`DECLARATIONS.md`](DECLARATIONS.md).

## Ce am construit în cele 24 de ore

Starea de mai jos reflectă ramura `work-b` (contract `0.12.0`, cu blocurile motorului A0–A9 + A9T unite și blocurile interfeței B0–B16):

- **Captură și sincronizare (`engine/capture`, `engine/sync`)**: proces FFmpeg separat pe fiecare sursă (arhivă fără recodare, copie mică HLS, audio 16 kHz mono), index SQLite WAL pe ceasul serii, verificare la pornire (H.264, sunet, cadre constante) și sincronizare pe sunet cu decalaj și încredere.
- **Analiză și detectare (`engine/signals`, `engine/moments`)**: detectarea tăieturilor și clasificarea unghiurilor cu CLIP ViT-L/14, semnale audio și bătăi/măsuri cu AST + `beat_this`, jurnalul serii, curba de potențial și scorul pe 5 criterii (`25 + 25 + 20 + 15 + 15`) cu încredere separată. Prag de coadă: „gata” la scor ≥ 70 și încredere ≥ 0,6, altfel „de văzut”.
- **Montaj, reîncadrare și randare (`engine/edit`, `engine/render`)**: montaj pe bătăi cu explicație pe fiecare cadru („De ce așa”), reîncadrare pe subiect și cameră virtuală cu RT-DETRv2 R18 și YuNet (`engine/signals/people.py`), randare verticală 1080 × 1920 cu marcaj „Montat automat cu AI” (art. 9.2).
- **Interfața web (`web/`)**:
  - **Montaj** (`/montaj`): surse sincronizate cu redare HLS, Program 9:16 cu ghidajele zonelor rezervate TikTok/Instagram, tabelul „De ce așa”, lista clipurilor, cronologia pe canvas (modurile „seara” și „clipul”), „Asta!” și aprobare/respingere din taste (`A`/`R`).
  - **Detectare** (`/detectare`): semnalele ultimelor minute, curba fazei curente și jurnalul serii cu căutare.
  - **Subtitrări** (`/subtitrari`): lista textelor cu timpi, editare pe loc și cele două stiluri alături.
  - **Livrare** (`/livrare`): coada pe stări, etichetele de drepturi (`al nostru`, `cu acord scris`, `material organizator: doar previzualizare` — cu blocarea descărcării, partajării și excludere din kit), kitul serii cu texte de postare și cod QR.
  - **Setări** (`/setari`): profil (`Label` / `UGC`), stil, plafon și mod de cost, starea surselor (decalaj, derivă, goluri) și dialogul „Adaugă un unghi”.
  - **Cifre** (`/cifre`): cifrele din contract și comparația cu harta momentelor reluate.
  - **Perete** (`/perete`): grilă responsive 9:16 pentru proiector, previzualizare video, filtre și mod ecran complet.
  - **Telefon** (`/telefon`): coada ca flux vertical, Aprobă/Respinge, butonul „Asta!”, chat și fluxul „Trimite o filmare”.
  - **Finisaj proiector și taste rapide (B14)**: pornire pe tot ecranul cu `/montaj?proiector=1` (sau `?fullscreen=1`), stări goale și de eroare (`EmptyState`, `ErrorBoundary`), dialog de taste rapide (`?`): `1`–`7` schimbă spațiile de lucru (`Montaj`, `Detectare`, `Subtitrări`, `Livrare`, `Perete`, `Setări`, `Cifre`), `A` / `R` aprobă/respinge, `M` marchează „Asta!”, `J` / `K` clipul următor/anterior, `F` ecran complet, `Esc` închide/iese (oprite automat în câmpuri de text).
- **Unelte și materiale**: pregătire filmări (`tools/prepare_media.py`), validare fișiere de adevăr (`tools/truth.py`, `docs/adevar/`), prezentare în 5 slide-uri, scenariul de 4 minute și lista de predare.

## Cum se pornește

Cerințe: macOS pe Apple Silicon, Python 3.11 cu `uv`, Node 20+, `ffmpeg-full` din Homebrew (cu `libass` și `h264_videotoolbox`, implicit `/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg` sau prin `GREFIER_FFMPEG`).

```sh
uv sync --extra ml                         # motorul și modelele (din cache-ul local)
./run                                      # serverul în mod exemplu, http://127.0.0.1:8701
npm --prefix web install --prefer-offline
npm --prefix web run dev                   # interfața, http://localhost:5173
```

Pentru proiector (1920 × 1080, mod ecran complet): deschide `http://localhost:5173/montaj?proiector=1` (tasta `F` comută ecranul complet, tasta `?` afișează lista tastelor rapide).

O seară reală dintr-un preset:

```sh
.venv/bin/python -m tools.prepare_media <filmare> --out-name <nume>   # dacă filmarea cere conversie
./run presets/<preset>.json --speed 4                                  # captură + analiză + server live
```

Filmările de test (patru camere și mixul de sunet), unde se pun și cum se pornește demo-ul pe ele, cu sau fără cheie Claude: [`docs/filmari-de-test.md`](docs/filmari-de-test.md).

Testele:

```sh
./smoke                                    # motorul și verificările C1 (fără apeluri API)
.venv/bin/python -m pytest web/e2e -q      # interfața, cu Playwright
npm --prefix web run build                 # verificare TypeScript + bundle producție
```

## Cum e făcut

- `engine/`: Python 3.11, FastAPI, WebSocket, SQLite WAL, FFmpeg; modele locale încărcate doar din cache (`local_files_only=True`: CLIP ViT-L/14, AST, `beat_this`, RT-DETRv2 R18, YuNet). Contractul motor–interfață: [`CONTRACT.md`](CONTRACT.md) (`0.12.0` pe `work-b`; `0.13.0` pe `origin/work-a`, de integrat separat — vezi [`docs/predare.md`](docs/predare.md)).
- `web/`: React 19, Vite, TypeScript, Tailwind CSS, Zustand, `hls.js`, `react-resizable-panels`, `lucide-react`, fontul Archivo local.
- Datele de test și etichetele de drepturi: [`docs/date.md`](docs/date.md). Niciun fișier video/audio, nicio cheie și niciun răspuns înregistrat nu intră în git (verificat de `engine/tests/test_hygiene.py`).
- Pe `work-b`, imaginea și sunetul nu pleacă din laptop; starea deciziei D8 și a integrării API-ului Claude de pe `origin/work-a` sunt detaliate în [`DECLARATIONS.md`](DECLARATIONS.md).

## Cifrele

Măsurate până acum pe motor și interfață (`STATE-A.md`, `STATE-B.md`):

- **Captură (A1, Apple M5)**: 3 surse reale 720p24 la viteză reală (x1) — 50 % dintr-un nucleu (vârf 66 %, ~5 % din mașină), 0,000 s goluri pe proba de 3 minute la x4; 3 camere + mix la x1 — 61 % (vârf 74 %).
- **Detecție oameni (A9, Apple M5 MPS)**: RT-DETRv2 R18 la 25–29 ms pe cadru (intrare 512 × 512 din copia mică 640 × 360).
- **Teste automate**: igienă repo (`engine/tests/test_hygiene.py`), validare contract și exemple (`engine/tests/test_fixtures.py`), server exemplu (`tools.smoke_server`) și suitele Playwright (`web/e2e`).

Cifrele probei lungi de 60 de minute (A13, `docs/cifre.md`):

- Clipuri pe oră: `[de completat după A13]`
- Latența de la sfârșitul fazei la clip gata (mediană / p90): `[de completat după A13]`
- Secunde de captură pierdute: `[de completat după A13]`
- Cost AI pe oră: `[de completat după A13]`
- Suprapunere cu primele 3 momente reluate de public: `[de completat după A13 — harta reală nu a venit cu filmările]`

## Limite cunoscute

- **Rute motor planificate (A10–A13)**: pe `work-b` (`0.12.0`), rutele de scriere din Setări (`POST /api/profiles/<id>`, `POST /api/cost`), încărcarea de unghiuri/telefon (`POST /api/uploads`, `PUT /api/uploads/<id>/file`, A12), stilurile/subtitrările live (A10) și chatul live (A11) nu sunt încă active pe server. Interfața tratează explicit lipsa lor (mesaje oneste, fără succese fictive).
- **Integrare `origin/work-a` (`e9f5c6d`, contract `0.13.0`)**: ramura motorului are în plus A9T/AV/AW și dependența `anthropic>=2.20.0`, de integrat separat înainte de eticheta `final` (vezi [`docs/predare.md`](docs/predare.md)).
- **Material de probă**: filmările `cinestudy` au ~3–4 minute pe piesă și nu includ hartă „cele mai reluate momente”; nu există încă o probă continuă de 60 de minute.
- **Mediu local**: rularea completă a `./smoke` (inclusiv randarea cu subtitrări) necesită `ffmpeg-full` cu `libass`.
- **Reîncadrare (A9)**: cadrele fără față vizibilă (inclusiv detaliul de mâini pe instrument) sunt filtrate de regula de vizibilitate a feței; pe transmisia montată de regie nu se aplică camera virtuală.

## Materiale de demo și predare

- **Prezentarea aplicației (9 slide-uri, PDF, starea de sâmbătă seara)**: [`docs/prezentare/grefier-aplicatia.pdf`](docs/prezentare/grefier-aplicatia.pdf): ce face, cum lucrează, unde intră Claude, un clip real cadru cu cadru, cifrele măsurate, ce merge și ce urmează.
- **Prezentare (5 slide-uri, 16:9)**: [`docs/prezentare/grefier-juriu.html`](docs/prezentare/grefier-juriu.html) · [`docs/prezentare/grefier-juriu.pdf`](docs/prezentare/grefier-juriu.pdf) · [`docs/prezentare/grefier-juriu.pptx`](docs/prezentare/grefier-juriu.pptx)
- **Link public/privat prezentare**: `[de completat de oameni]`
- **Video demo (link privat pentru juriu/organizator)**: `[de completat de oameni — încărcare privată pending]`
- **Demo local de rezervă (B15, sintetic, fără sunet, ≤ 2 min)**: generat local în afara git (`~/Movies/Grefier-B15/grefier-demo-rezerva-b15.mp4`, doar interfață pe date sintetice, fără media reale); detalii și comandă de regenerare în [`docs/demo/README.md`](docs/demo/README.md).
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
