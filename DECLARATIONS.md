# Declarații (regulament, art. 5.2)

Adus la zi în blocul B16 (12 decembrie 2026, pe ramura `work-b` la baza `8744b00`, contract `0.12.0`), din istoricul git, metadatele pachetelor instalate în `.venv`, `uv.lock`, `web/package-lock.json`, `web/node_modules`, metadatele publice ale modelelor și evidența firelor Cloudroom. Ce nu s-a putut demonstra sau verifica este consemnat explicit la „Necunoscute”.

## Munca făcută în timpul concursului

Tot codul din acest repository a fost scris pe 12–13 decembrie 2026, în timpul HACKSTAGE (art. 5.2). Istoricul git începe sâmbătă, 12 decembrie 2026, la 10:01:53 (`4201cd4`, documentele de plan și regulament), iar primul cod apare la 10:15:42 (`4d94115`, A0). Înainte de concurs au existat doar ideea, schițele, cercetarea și planurile din `docs/` (fără cod). Nu am folosit cod scris înainte de eveniment și nu am copiat cod din proiecte mai vechi.

## Ce e generat sau asistat de AI

Oamenii decid direcția, verifică rezultatele, evaluează clipurile și predau; nu scriu cod. Codul, testele și documentele tehnice sunt scrise de agenți AI, în sesiuni conduse de echipă după planul din `docs/`.

Pentru B, sursele sunt evidența firelor din Cloudroom (proiectul „HACKSTAGE B”), commiturile git și `STATE-B.md`. Pentru A, sursele sunt `STATE-A.md` și commiturile git; firele lui A rulează pe alt laptop și nu sunt vizibile din Cloudroom-ul lui Tudor.

| Partea | Cine a scris-o (doar ce e demonstrabil) | Dovezi |
|---|---|---|
| Motorul (`engine/`, `tools/` fără uneltele lui B, `fixtures/`, `profiles/` fără zonele rezervate, `config/`, `run`, `smoke`) și `CONTRACT.md` | Claude Code, model Claude Opus 5.5, sesiuni coordonate de Claude Fable 5.2 | `STATE-A.md` (D6), `Co-Authored-By: Claude Opus 5.5` în commituri; firele lui A neverificate din Cloudroom-ul lui Tudor |
| B0 (`tools/prepare_media.py`, scheletul `web/`) | Claude Code; modelul nu e consemnat | `STATE-B.md`; worktree separat, fără fir în lista Cloudroom |
| B1, B2, reparațiile B1–B2, B3 (`tools/truth.py`, `docs/adevar/`, `docs/date.md`) | Claude Opus 5.5, coordonator Gemini 4 Neon | lista firelor Cloudroom |
| Reparațiile B3, B4–B8 cu reparațiile lor, B9 (Subtitrări) | Gemini 4 Neon (Antigravity), coordonator Gemini 4 Neon | lista firelor Cloudroom; `STATE-B.md` (B9) |
| Reparațiile B9 | Claude Opus 5.5, coordonator Claude Opus 5.5 | lista firelor Cloudroom |
| B10 (Detectare) cu reparațiile; B12 (Cifre, ciorna README, `DECLARATIONS.md` inițial) | Claude Opus 5.5, coordonator Codex (GPT-6.3-Astra); recenzia B12: GPT-6.3-Astra | lista firelor Cloudroom; `Co-Authored-By: Claude Opus 5.5` în `46392d8` și `16b8041` |
| B11 (Livrare, Setări, starea surselor, „Adaugă un unghi”, flux telefon — `b3cf792`) | **model neconfirmat**: commitul nu are `Co-Authored-By`, titlul firului menționează „Opus” (fără a demonstra modelul execuției), iar firul este configurat acum pe Gemini 4 Neon | `git show b3cf792`, evidența Cloudroom |
| B13 (Peretele `/perete`, prezentarea 5 slide-uri, `docs/demo-scenariu.md`, `docs/intrebari-juriu.md` — `8744b00`) | Gemini 4 Neon | confirmat din Cloudroom |
| B14–B16 (inclusiv corectura B16: `README.md`, `DECLARATIONS.md`, `docs/predare.md`) | Gemini 4 Neon (medium), coordonator Codex (GPT-6.3-Astra) | confirmat din Cloudroom |
| Recenziile de cod (`reviews/`, `docs/reviews/`, recenziile B) | Codex (GPT-6.3-Astra), doar citire | antetul recenziilor, evidența Cloudroom |
| Recenziile de design ale capturilor B | Gemini 4 Neon, doar citire | evidența Cloudroom, `STATE-B.md` |
| Planurile de dinainte de concurs (`docs/continuare aplicatie plan *.md`) | Claude, Codex și Gemini, doar text (fără cod) | planul de lucru, secțiunea Surse |

Autorul git al commiturilor este membrul echipei pe al cărui laptop a rulat sesiunea (Tudor Gavriliu sau Radu Cristian), nu agentul. În checkout-ul local al lui Tudor există modificări necomise din firele Codex „fix phone qr login” și „enable dev server” (pagina de telefon, `Program.tsx`, `state.ts`, `vite.config.ts`, `phoneServer.ts`), aflate în afara commiturilor și a acestui bloc.

### AI în aplicație (art. 9.2, 9.4, 9.5)

- **Pe ramura `work-b` (`8744b00`)**: pachetul `anthropic` nu este în `pyproject.toml`, `uv.lock` sau `.venv`. Clientul Redactorului (`engine/moments/editor.py`, `claude-opus-5-5`) este prezent în cod, dar refuză apelurile fără `GREFIER_D8=da` și `ANTHROPIC_API_KEY`; pe această ramură, aplicația funcționează local sau pe răspunsuri înregistrate (`~/hackstage-date/redactor/`, în afara git), fără să trimită imagini sau sunet către servicii externe.
- **Decizia D8 și diferența de pe `origin/work-a` (`e9f5c6d`, tag `aw`, contract `0.13.0`, încă neunit în `work-b`)**: în `STATE-A.md` (12 decembrie, 16:38–16:43), echipa a aprobat D8 = „da” (Claude Opus 5.5 prin API, cheia doar în `.env` ignorat de git, plafon 60 $ total și 6 $ pe oră). Pe `origin/work-a` (`e9f5c6d`), s-a adăugat `anthropic>=2.20.0` (versiunea `2.20.0` în `uv.lock`) pentru analiza camerelor și verificarea de ultim cuvânt pe cadre mici ale clipului (A9T/AV/AW). **Testele și `./smoke` nu apelează niciodată API-ul** (`GREFIER_NO_CALLS=1`, `GREFIER_EDITOR=recorded`).
- **Transparență și marcaj AI (art. 9.2, Regulamentul UE 2024/1689)**: fiecare clip randat și fiecare text de postare poartă mențiunea „Montat automat cu AI”. Aplicația nu generează voci, fețe sau asemănări ale unor persoane reale (fără deepfake).
- **Date personale (art. 9.5)**: nu introducem date personale ale unor persoane reale în instrumente AI; exemplele din `fixtures/` și `docs/adevar/exemplu.*.json` sunt fictive, iar capturile de verificare evită fețele din public în prim-plan.

## Modele

Nu antrenăm modele. Ponderile publicate se încarcă exclusiv din cache-ul local (`local_files_only=True`). Toate cele cinci modele de mai jos sunt prezente în codul `work-b` (`8744b00`, după unirea A9 în `5d6db0b`):

| Model | Folosit pentru | Licența | Sursa licenței (verificată pe 12 dec 2026) |
|---|---|---|---|
| CLIP ViT-L/14, `openai/clip-vit-large-patch14` (revizia `32bd642`) | clasificarea unghiului secvențelor (A4) | **nedeclarată pentru ponderi** | metadatele Hugging Face nu au câmp `license`; codul `github.com/openai/CLIP` e MIT, ceea ce nu acoperă automat ponderile (vezi „Necunoscute”) |
| AST pe AudioSet, `MIT/ast-finetuned-audioset-10-10-0.4593` (revizia `f826b80`) | muzică, vorbire, urale/aplauze, cântat (A5) | BSD-3-Clause | metadatele Hugging Face (`license: bsd-3-clause`) |
| `beat_this`, punctul de control `final0` | bătăi și începuturi de măsură (A5) | MIT (cod și ponderi) | `github.com/CPJKU/beat_this` (MIT); ponderile vin de la `cloud.cp.jku.at` prin încărcătorul pachetului |
| RT-DETRv2 R18, `PekingU/rtdetr_v2_r18vd` (revizia `5650961`) | detecția persoanelor (`engine/signals/people.py`, A9) | Apache-2.0 | metadatele Hugging Face (`license: apache-2.0`) |
| YuNet, `face_detection_yunet_2023mar.onnx` | detecția fețelor și gurii (`engine/signals/people.py`, A9) | MIT (Shiqi Yu) | `opencv/opencv_zoo` (`models/face_detection_yunet/LICENSE`); fișier local în `~/.cache/grefier/models/` |

Din blocul A10 (tag `am`, unit în `main` la punctul de control C6) se adaugă al șaselea model: Whisper large-v3-turbo (`mlx-community/whisper-large-v3-turbo`, MIT), pentru subtitrările pe porțiunile vorbite, încărcat tot doar din cache-ul local și doar când clipul are vorbire.

Nu folosim niciun model local de limbaj sau imagine-text (renunțat la 16:38, `STATE-A.md`), nici MediaPipe, madmom (doar necomercial), Ultralytics YOLO (AGPL-3.0) sau Demucs.

## Programe folosite ca proces separat

| Program | Licența | Observații |
|---|---|---|
| FFmpeg (`ffmpeg-full` din Homebrew) | GPL-3.0-or-later (formula Homebrew) | captură, tăiere, randare; chemat ca proces separat, nu legat în cod. Pe laptopul lui Tudor este instalat doar `ffmpeg` 9.0.2 (GPL-3.0-or-later); versiunea și opțiunile de pe laptopul lui Cristi nu sunt verificate de aici |
| Chrome headless (prin Playwright) | BSD-3-Clause (Chromium) | doar pentru teste și capturi; nu intră în aplicație |
| LibreOffice (`soffice`) | MPL-2.0 | folosit doar local în B13 pentru verificarea exportului PPTX; nu intră în aplicație |

## Pachetele Python (`work-b`, `8744b00`)

Din metadatele pachetelor instalate în `.venv` (67 de pachete, Python 3.11), în concordanță exactă cu `uv.lock` (88 de intrări: 67 instalate pe Mac, 20 doar pentru Linux/Windows și intrarea virtuală `grefier`). Licența provine din `License-Expression`, apoi `License`, apoi clasificatori.

Directe (`pyproject.toml`):

| Pachet | Versiunea | Licența | Pentru |
|---|---|---|---|
| fastapi | 0.168.0 | MIT | serverul HTTP și WebSocket |
| uvicorn (cu uvloop, httptools, watchfiles, websockets) | 0.56.0 | BSD-3-Clause | serverul |
| pydantic | 2.14.4 | MIT | schemele contractului |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | calcul numeric |
| scipy | 1.17.1 | BSD-3-Clause (bundle OpenBLAS/LAPACK BSD-3-Clause și `libquadmath` LGPL-2.1-or-later dinamic) | procesare semnale |
| soundfile | 0.14.0 | BSD-3-Clause | citirea sunetului |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | `cv2.FaceDetectorYN` (YuNet, A9) |
| torch | 2.15.0 | Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND Zlib | rulare modele |
| torchaudio | 2.11.1 | BSD (clasificator) | cerut de `beat_this` |
| transformers | 5.27.1 | Apache-2.0 | CLIP, AST și RT-DETRv2 |
| beat-this | 1.1.0 | MIT | detecția bătăilor |
| pytest | 9.2.0 | MIT | teste |
| httpx | 0.29.0 | BSD-3-Clause | teste |
| playwright | 1.66.0 | Apache-2.0 | teste interfață |

Indirecte, grupate după licență:
- **MIT**: annotated-doc, annotated-types, anyio, cffi (MIT-0), einops, filelock, h11, httptools, iniconfig, markdown-it-py, mdurl, pluggy, pydantic_core, PyYAML, rich, rotary-embedding-torch, setuptools, tomlkit, truststore, typer, typing-inspection, uvloop, watchfiles, greenlet (MIT AND PSF-2.0).
- **BSD**: click, fsspec, httpcore, httpcore2, httpx2, idna, Jinja2, MarkupSafe, mpmath, networkx, pycparser, Pygments, python-dotenv, starlette, sympy, websockets.
- **Apache-2.0**: hf-xet, huggingface_hub, kernels, opentelemetry-api, packaging, regex (Apache-2.0 AND CNRI-Python), safetensors, tokenizers.
- **ISC**: shellingham.
- **PSF-2.0**: typing_extensions.
- **MPL-2.0**: certifi, tqdm (MPL-2.0 AND MIT).
- **LGPL-2.1-or-later**: soxr.

Licențe cu obligații (folosite nemodificate, ca biblioteci separate):
- **soxr** (LGPL-2.1-or-later, adus de `beat_this`) și **libquadmath** (LGPL-2.1-or-later, legat dinamic în wheel-ul `scipy`): nemodificate, nu sunt legate static.
- **certifi**, **tqdm** (MPL-2.0): copyleft doar la nivel de fișier; nemodificate.

Nicio licență GPL, AGPL sau „doar necomercial” printre pachetele Python instalate. Cele 20 de pachete din `uv.lock` neinstalate pe Mac sunt doar pentru Linux/Windows (`triton`, `cuda-*`, `nvidia-*` proprietar NVIDIA, `colorama`) și nu se folosesc.

**Diferență de integrat de pe `origin/work-a` (`e9f5c6d`, tag `aw`)**: adaugă dependența directă `anthropic>=2.20.0` (versiunea `2.20.0` în `uv.lock`, încă neunită și neinstalată pe `work-b`). După unire, metadatele și dependențele tranzitive ale `anthropic` se verifică în `.venv` și se adaugă în tabelul de mai sus.

**Adăugate de motor și unite în `main` la punctele de control C4–C6 (tag `am`, 12 decembrie, 19:41)**, după metadatele din `.venv`: `anthropic` 2.20.0 (Apache-2.0), acum instalat; `mlx-whisper` 0.4.3 (MIT) cu `mlx` 0.32.5 (MIT), `numba` 0.68.1 (BSD), `llvmlite` 0.50.0 (BSD-2-Clause și Apache-2.0 cu excepția LLVM) și `tiktoken` 0.14.0 (MIT), pentru subtitrări. Fonturile stratului de text de pe clip: Archivo (SemiBold, ExtraBold) și Archivo Black, SIL Open Font License 1.1, cu textele licenței în `assets/fonts/OFL.txt` și `assets/fonts/OFL-ArchivoBlack.txt`. Dependențele tranzitive ale acestor pachete nu sunt încă trecute în tabelul de mai sus.

## Pachetele npm (`web/`)

Verificat din `web/node_modules` și `web/package-lock.json`: 202 pachete instalate din cele 249 din lockfile (47 sunt opționale pentru alte sisteme — ex. binare `esbuild`, `rollup`, `lightningcss` pentru Linux/Windows — și nu se instalează pe Mac). Nicio dependență npm nu a fost adăugată în B11, B13 sau B16.

Directe (`web/package.json`):

| Pachet | Versiunea instalată | Licența |
|---|---|---|
| react, react-dom | 19.3.1 | MIT |
| react-router-dom | 7.18.7 | MIT |
| react-resizable-panels | 4.27.2 | MIT |
| zustand | 5.1.0 | MIT |
| hls.js | 1.7.5 | Apache-2.0 |
| lucide-react | 1.55.0 | ISC |
| tailwindcss, @tailwindcss/vite | 4.3.5, 4.3.3 | MIT |
| clsx, tailwind-merge | 2.1.1, 3.7.1 | MIT |
| class-variance-authority | 0.7.1 | Apache-2.0 |
| @fontsource-variable/archivo (fontul Archivo) | 5.3.1 | OFL-1.1 |
| vite, @vitejs/plugin-react | 6.4.6, 4.7.0 | MIT |
| typescript | 5.8.3 | Apache-2.0 |
| eslint, typescript-eslint și pluginurile | 9.39.5, 8.71.2 | MIT |
| @rollup/rollup-darwin-arm64 | 4.67.5 | MIT |

Distribuția tuturor pachetelor instalate (202): MIT 157, Apache-2.0 18, ISC 12, BSD-2-Clause 6, BSD-3-Clause 2, BlueOak-1.0.0 2, MPL-2.0 2, OFL-1.1 1, Python-2.0 1, CC-BY-4.0 1.

Licențe de semnalat (niciuna nepotrivită):
- **lightningcss** (MPL-2.0, adus de Tailwind): doar la construire, nemodificat.
- **caniuse-lite** (CC-BY-4.0, doar la dezvoltare): atribuire — date de la `caniuse.com` (Alexis Deveria).
- **argparse** (Python-2.0), **minimatch** și **graceful-fs** (BlueOak-1.0.0): permisive.
- **Archivo** (OFL-1.1): font inclus în aplicație; nu se vinde separat și nu se redenumește.

Nu folosim shadcn/ui (există doar `web/components.json`, fără componente copiate), Watermelon UI, Magic UI sau Tauri.

## Date

Filmările de lucru, probele și etichetele lor de drepturi sunt documentate în [`docs/date.md`](docs/date.md). Nicio filmare, niciun sunet și niciun răspuns înregistrat nu intră în git (verificat de `engine/tests/test_hygiene.py`). Exemplele din `fixtures/` și `docs/adevar/exemplu.*.json` sunt fictive și marcate ca atare. Materialele organizatorului și conținutul derivat se șterg după eveniment dacă organizatorul nu indică altfel (art. 9.1–9.3).

## Necunoscute (de lămurit înainte de predare)

1. **CLIP ViT-L/14**: licența ponderilor nu este declarată în metadatele Hugging Face (câmpul `license` lipsește); MIT-ul codului OpenAI nu acoperă automat ponderile. De lămurit sau de înlocuit înainte de predare.
2. **`ffmpeg-full` pe laptopul lui Cristi**: versiunea și opțiunile de compilare (`--enable-nonfree`) nu sunt verificate de pe acest laptop (de verificat cu `ffmpeg -version`; nu distribuim binarul).
3. **Sursa filmărilor `cinestudy`**: cinestudy permite oricui să le folosească, cu menționarea sursei dacă sunt publicate (spus de Cristi pe 12 dec; trecut în [`docs/date.md`](docs/date.md)). Durata exactă și frecvența mixului rămân de completat acolo.
4. **Atribuire AI parțial neconfirmabilă**: B0 (model nenotat), firul Codex „B10 detectare înaintea orarului” (neverificat dacă a produs cod în commiturile B10) și B11 (`b3cf792`, fără `Co-Authored-By`; titlul menționează „Opus”, dar configurarea curentă a firului în Cloudroom este Gemini 4 Neon).
5. **Integrarea `origin/work-a` (`e9f5c6d`)**: adaugă `anthropic>=2.20.0` (neinstalat pe `work-b`); licența și dependențele tranzitive se verifică în `.venv` după unire.
6. **Harta „cele mai reluate momente”**: nu a venit cu filmările; comparația din pagina Cifre nu are încă date reale.
7. **Mediu Cristi**: lista pachetelor Python este verificată din `.venv` și `uv.lock` de pe laptopul lui Tudor; pe laptopul lui Cristi `uv sync` din același `uv.lock` produce aceleași versiuni, dar nu a fost verificat direct acolo.
