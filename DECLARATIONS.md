# Declarații (regulament, art. 5.2)

Adus la zi în blocul B12 (12 decembrie 2026, după-amiaza: primul commit B12 la 16:48, reparațiile după recenzie imediat după, ora României), din metadatele pachetelor instalate, din `uv.lock`, din `web/package-lock.json` și din metadatele publice ale modelelor. Ce nu s-a putut verifica e scris la „Necunoscute”, la final.

## Munca făcută în timpul concursului

Tot codul din acest repo s-a scris pe 12–13 decembrie 2026, în timpul HACKSTAGE. Înainte de concurs am avut doar ideea, schițe și documentele din `docs/` (plan, regulament, cercetare). Nu am folosit cod scris înainte de eveniment și nu am copiat cod din proiectele noastre mai vechi.

## Ce e generat sau asistat de AI

Oamenii hotărăsc, verifică și judecă rezultatul; nu scriu cod. Codul, testele și documentele tehnice sunt scrise de agenți AI, în sesiuni conduse de echipă după planul din `docs/`.

Pentru B, sursa e lista firelor din Cloudroom (proiectul „HACKSTAGE B”: modelul și firul părinte al fiecăruia) și `STATE-B.md`. Pentru A, sursa e `STATE-A.md`; firele lui A nu sunt vizibile de pe laptopul lui Tudor.

| Partea | Cine a scris-o | De unde știm |
|---|---|---|
| Motorul (`engine/`, `tools/` în afară de uneltele lui B, `fixtures/`, `profiles/` în afară de zonele rezervate, `config/`, `run`, `smoke`) și `CONTRACT.md` | Claude Code, model Claude Opus 5.5, câte o sesiune pe bloc, pornite de o sesiune coordonator pe Claude Fable 5.2 | `STATE-A.md` (D6), commiturile cu `Co-Authored-By: Claude Opus 5.5`; neverificat din firele lui A |
| B0 (unealta de pregătire `tools/prepare_media.py`, scheletul `web/`) | Claude Code; modelul nu e notat | `STATE-B.md`; sesiunea a rulat într-un worktree separat, nu apare în lista firelor |
| B1, B2, reparațiile B1-B2, B3 (fișierul de adevăr, `tools/truth.py`, `docs/adevar/`, `docs/date.md`) | Claude Opus 5.5, fire pornite de un coordonator Gemini 4 Neon | lista firelor Cloudroom |
| Reparațiile B3, B4-B8 cu reparațiile lor, B9 (Subtitrări) | Gemini 4 Neon (Antigravity), fire pornite de același coordonator Gemini 4 Neon | lista firelor Cloudroom; `STATE-B.md`, secțiunea B9 |
| Reparațiile B9 | Claude Opus 5.5, pornit de un coordonator Claude Opus 5.5 | lista firelor Cloudroom |
| B10 (Detectare) cu reparațiile, B12 (Cifre, acest fișier, ciorna README) | Claude Opus 5.5, fire pornite de un coordonator Codex, model GPT-6.3-Astra; recenzia B12 e tot a acestui coordonator | lista firelor Cloudroom |
| B11 (Livrare, Setări) | **nefăcut**: spațiile Livrare și Setări sunt încă goale | `web/src/App.tsx` |
| Recenziile de cod (`reviews/`, `docs/reviews/`, recenziile B) | Codex, model GPT-6.3-Astra, doar citire; textul lor e păstrat neschimbat | antetul fiecărei recenzii, lista firelor |
| Recenziile de design ale capturilor B | Gemini 4 Neon, doar citire | lista firelor, `STATE-B.md` |
| Planurile de dinainte de concurs (`docs/continuare aplicatie plan *.md`) | Claude, Codex și Gemini, ca text; nu conțin cod | planul de lucru, secțiunea despre surse |

Autorul git al commiturilor e omul pe al cărui laptop a rulat sesiunea (Tudor Gavriliu sau Radu Cristian), nu agentul. Firele Codex „fix phone qr login” și „enable dev server” au lăsat în checkout-ul lui Tudor modificări necomise (pagina de telefon, `vite.config.ts`); ele nu sunt în niciun commit la data acestui fișier.

### În aplicație

Aplicația nu face apeluri plătite la Claude (decizia D8 nu are „da”): fazele se aleg pe scorul local. Redactorul (A6): clientul pentru API-ul Claude (`claude-opus-5-5`, prin SDK-ul `anthropic`) e scris, dar nu se cheamă: codul refuză apelul fără decizia D8 și fără cheia din mediu, iar SDK-ul nu e instalat. Textele fazelor (motivul, textul de sus, textul postării) vin din șabloane scrise de noi; fiecare text de postare se termină cu „Montat automat cu AI.” (art. 9.2). Răspunsurile înregistrate stau doar în `~/hackstage-date/redactor/`, nu în git.

Către un serviciu extern nu pleacă imagine sau sunet. Modelele de mai jos rulează local, din cache.

## Modele

Nu antrenăm nimic. Ponderile publicate se încarcă doar din cache-ul local (`local_files_only=True`).

| Model | Folosit pentru | Licența | Sursa licenței (verificată pe 12 dec 2026) |
|---|---|---|---|
| CLIP ViT-L/14, `openai/clip-vit-large-patch14` (revizia `32bd642`) | unghiul secvențelor (A4) | **nedeclarată pentru ponderi** | metadatele Hugging Face nu au câmp de licență; doar codul din `github.com/openai/CLIP` e MIT, iar asta nu spune nimic despre ponderi. Vezi „Necunoscute” |
| AST pe AudioSet, `MIT/ast-finetuned-audioset-10-10-0.4593` (revizia `f826b80`) | muzică, vorbire, urale și aplauze, cântat (A5) | BSD-3-Clause | metadatele Hugging Face (`license: bsd-3-clause`) |
| beat_this, punctul de control `final0` | bătăile și începuturile de măsură (A5) | MIT, cod și ponderi | `github.com/CPJKU/beat_this` (MIT); ponderile vin de la `cloud.cp.jku.at`, prin încărcătorul pachetului |

Pe `work-b` (commitul acestui fișier) nu sunt în cod RT-DETRv2 și Whisper. Whisper large-v3-turbo nu e nici pe `origin/work-a`.

### A9, doar pe `origin/work-a` (`ff69aa4`, eticheta `a9`), încă neunit în `work-b`

Verificat din `git diff work-b...origin/work-a` și din sursele lor publice; nu e instalat pe laptopul lui Tudor.

| Componenta | Folosită pentru | Licența | Sursa |
|---|---|---|---|
| RT-DETRv2 R18, `PekingU/rtdetr_v2_r18vd` (revizia `5650961`) | oamenii din imagine (`engine/signals/people.py`) | Apache-2.0 | metadatele Hugging Face (`license: apache-2.0`) |
| YuNet, `face_detection_yunet_2023mar.onnx` | fețele și gura (cine cântă) | MIT (Shiqi Yu) | `opencv/opencv_zoo`, `models/face_detection_yunet/LICENSE`; fișierul stă în `~/.cache/grefier/models/` (sha256 în `STATE-A.md` de pe `work-a`) |
| opencv-python-headless 5.1.0.95 | doar `cv2.FaceDetectorYN` | Apache-2.0 | PyPI (clasificatorul și câmpul `license`); intră în `pyproject.toml` și `uv.lock` pe `work-a` |

Niciuna nu e nepotrivită. MediaPipe nu e folosit (după `STATE-A.md` de pe `work-a`). După unirea A9 în `work-b`, tabelul se mută în listele de mai sus. Fără madmom (modele doar pentru uz necomercial), fără Ultralytics YOLO (AGPL-3.0), fără Demucs.

## Programe folosite ca proces separat

| Program | Licența | Observații |
|---|---|---|
| FFmpeg, `ffmpeg-full` din Homebrew | GPL-3.0-or-later (formula Homebrew) | captură, tăiere, randare; chemat ca program separat, nu legat în cod. Pe laptopul lui Tudor e doar `ffmpeg` 9.0.2 (GPL-3.0-or-later, `--enable-gpl --enable-version3`); versiunea de pe laptopul lui Cristi nu e verificată de aici |
| Chrome headless (adus de Playwright) | BSD-3-Clause (Chromium) | doar pentru teste și capturi; nu intră în aplicație |

## Pachetele Python

Din metadatele pachetelor instalate în `.venv` (66 de pachete, Python 3.11), cu aceleași versiuni ca în `uv.lock`. Licența e `License-Expression`, altfel `License`, altfel clasificatorul.

Directe (`pyproject.toml`):

| Pachet | Versiunea | Licența | Pentru |
|---|---|---|---|
| fastapi | 0.168.0 | MIT | serverul HTTP și WebSocket |
| uvicorn (cu uvloop, httptools, watchfiles, websockets) | 0.56.0 | BSD-3-Clause | serverul |
| pydantic | 2.14.4 | MIT | schemele contractului |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | calcul |
| scipy | 1.17.1 | BSD | calcul |
| soundfile | 0.14.0 | BSD-3-Clause | citirea sunetului |
| torch | 2.15.0 | Apache-2.0 AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND Zlib (din metadate; planul spunea BSD-3) | modelele |
| torchaudio | 2.11.1 | BSD (clasificator) | cerut de beat_this |
| transformers | 5.27.1 | Apache-2.0 | CLIP și AST |
| beat-this | 1.1.0 | MIT | bătăile |
| pytest | 9.2.0 | MIT | teste |
| httpx | 0.29.0 | BSD-3-Clause | teste |
| playwright | 1.66.0 | Apache-2.0 | testele interfeței |

Indirecte, după licență: MIT (annotated-doc, annotated-types, anyio, cffi MIT-0, einops, filelock, h11, httptools, iniconfig, markdown-it-py, mdurl, pluggy, pydantic_core, PyYAML, rich, rotary-embedding-torch, setuptools, tomlkit, truststore, typer, typing-inspection, uvloop, watchfiles, greenlet MIT AND PSF-2.0); BSD (click, fsspec, httpcore, httpcore2, httpx2, idna, Jinja2, MarkupSafe, mpmath, networkx, pycparser, Pygments, python-dotenv, starlette, sympy, websockets); Apache-2.0 (hf-xet, huggingface_hub, kernels, opentelemetry-api, packaging, regex Apache-2.0 AND CNRI-Python, safetensors, tokenizers); ISC (shellingham); PSF-2.0 (typing_extensions); MPL-2.0 (certifi; tqdm MPL-2.0 AND MIT); LGPL-2.1-or-later (soxr).

Licențe cu obligații, toate folosite ca biblioteci separate, nemodificate:
- **soxr** (LGPL-2.1-or-later), cerut de beat_this pentru reeșantionare. Se poate înlocui de utilizator; nu îl modificăm și nu îl legăm static.
- **certifi**, **tqdm** (MPL-2.0): copyleft doar pe fișierele lor; nemodificate.

Nicio licență GPL sau AGPL și nicio licență „doar necomercial” printre pachetele Python instalate.

`uv.lock` mai are 21 de pachete care nu se instalează pe Mac (doar pe Linux sau Windows): `triton`, `cuda-*`, `nvidia-*` (licența NVIDIA, proprietară), `colorama`. Nu le folosim.

## Pachetele npm (`web/`)

Din `package.json` al fiecărui pachet din `web/node_modules`: 202 pachete instalate, din cele 249 din `package-lock.json`. Celelalte 47 sunt opționale, pentru alte sisteme (de exemplu binarele esbuild, rollup și lightningcss pentru Linux și Windows), și nu se instalează pe Mac.

Directe:

| Pachet | Versiunea | Licența |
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

Toate, după licență: MIT 157, Apache-2.0 18, ISC 12, BSD-2-Clause 6, BSD-3-Clause 2, BlueOak-1.0.0 2, MPL-2.0 2, OFL-1.1 1, Python-2.0 1, CC-BY-4.0 1.

Licențe de semnalat, niciuna nepotrivită:
- **lightningcss** (MPL-2.0), adus de Tailwind; rulează doar la construire, nemodificat.
- **caniuse-lite** (CC-BY-4.0), doar la dezvoltare; cere atribuire: datele vin de la caniuse.com (Alexis Deveria).
- **argparse** (Python-2.0), **minimatch**, **graceful-fs** (BlueOak-1.0.0): permisive.
- **Archivo** (OFL-1.1): fontul poate fi inclus în aplicație; nu se vinde separat și nu se redenumește.

Din lista 6.4 a planului **nu folosim** shadcn/ui, Watermelon UI și Magic UI (există doar `web/components.json`, fără nicio componentă copiată) și nici Tauri.

## Date

Filmările, probele și drepturile lor sunt în `docs/date.md`. Nicio filmare, niciun sunet și niciun răspuns înregistrat nu intră în git. Exemplele din `fixtures/` și `docs/adevar/exemplu.*.json` sunt inventate și spun asta în ele.

## Necunoscute (de lămurit înainte de predare)

1. **CLIP ViT-L/14**: licența ponderilor nu apare în metadatele Hugging Face (câmpul `license` și etichetele `license:*` lipsesc); textul paginii modelului nu l-am citit. Licența MIT a codului OpenAI nu acoperă automat ponderile. De lămurit de A înainte de predare (sau de înlocuit modelul).
2. **ffmpeg-full** pe laptopul lui Cristi: versiunea și opțiunile de compilare (`--enable-nonfree` ar face binarul nedistribuibil; noi nu îl distribuim). De verificat cu `ffmpeg -version`.
3. **Sursa și acordul scris pentru filmările cinestudy**: „de completat de Cristi” în `docs/date.md`.
4. **B0**: modelul sesiunii nu e notat nicăieri. Tot în lista firelor apare un fir Codex (GPT-6.3-Astra) „B10 detectare înaintea orarului”; nu am verificat dacă a scris cod care a ajuns în commiturile B10.
5. **Harta „cele mai reluate momente”** nu a venit cu filmările; comparația cu publicul din pagina Cifre nu are încă date reale.
6. Lista pachetelor e de pe laptopul lui Tudor. Pe laptopul lui Cristi, `uv sync` din același `uv.lock` dă aceleași versiuni, dar nu am verificat acolo.
