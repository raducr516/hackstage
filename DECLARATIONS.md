# Declarații (regulament, art. 5.2)

## Munca făcută în timpul concursului

Tot codul din acest repo s-a scris pe 12–13 decembrie 2026, în timpul HACKSTAGE. Înainte de concurs am avut doar ideea, schițe și documentele din `docs/` (plan, regulament, cercetare). Nu am folosit cod scris înainte de eveniment.

## Ce e generat sau asistat de AI

Codul motorului (`engine/`, `tools/`, `fixtures/`, `profiles/`, `run`, `smoke`) și `CONTRACT.md` le scrie Claude Code (Opus 5.5), în sesiuni conduse de echipă după planul din `docs/`. Interfața din `web/` o scrie al doilea agent Claude Code. Oamenii hotărăsc, verifică și judecă rezultatul; nu scriu cod.

## Biblioteci și componente open-source

| Componenta | Licența | Folosită pentru |
|---|---|---|
| Python 3.11 | PSF | limbajul motorului |
| FastAPI, uvicorn | MIT, BSD-3 | serverul HTTP și WebSocket |
| pydantic | MIT | schemele contractului |
| numpy, scipy, soundfile | BSD | calcul (din blocurile următoare) |
| PyTorch, transformers | BSD-3, Apache-2.0 | modelele (din blocurile următoare) |
| pytest, httpx, websockets | MIT, BSD-3, BSD-3 | teste |
| uv | MIT / Apache-2.0 | mediul Python |
| beat_this 1.1 | MIT (cod și ponderi) | bătăile și începuturile de măsură (A5) |
| einops, rotary-embedding-torch | MIT, MIT | cerute de beat_this |
| torchaudio | BSD-2 | cerut de beat_this |
| soxr (python-soxr) | LGPL-2.1-or-later | cerut de beat_this pentru reeșantionare; folosit ca bibliotecă separată, nemodificată (nu e AGPL și nu e doar pentru uz necomercial) |
| Archivo (SemiBold, ExtraBold) și Archivo Black | SIL Open Font License 1.1 (`assets/fonts/OFL.txt`, `assets/fonts/OFL-ArchivoBlack.txt`) | fonturile stratului de text (A10), luate din depozitele lor publice (Omnibus-Type/Archivo, google/fonts) |
| mlx-whisper (și mlx, numba, tiktoken, cerute de el) | MIT (mlx-whisper, mlx, tiktoken), BSD-2 (numba) | subtitrările pe vorbă (A10), cu modelul din cache-ul local |

Lista se completează în fiecare bloc care adaugă o componentă. Licențele se verifică în blocul B12.

## Seturi de date și modele

Nu antrenăm nimic; folosim ponderi publicate, încărcate doar din cache-ul local:
- CLIP ViT-L/14 (`openai/clip-vit-large-patch14`, MIT): unghiul secvențelor (A4);
- AST antrenat pe AudioSet (`MIT/ast-finetuned-audioset-10-10-0.4593`, BSD-3): muzică, vorbire, urale și aplauze, cântat (A5);
- beat_this `final0` (MIT, cod și ponderi; luate o dată cu încărcătorul lui în cache-ul torch): bătăile (A5). Fără madmom, care are modele doar pentru uz necomercial.

- Whisper large-v3-turbo (`mlx-community/whisper-large-v3-turbo`, MIT): subtitrările pe porțiunile vorbite (A10), doar din cache-ul local.

Urmează, după plan (6.4): RT-DETRv2 R18.

## Instrumente AI

Claude Code (Anthropic) pentru scrierea codului. Aplicația nu face apeluri plătite la Claude (decizia D8 nu are „da”): fazele se aleg pe scorul local.

Redactorul (A6): clientul pentru API-ul Claude (`claude-opus-5-5`, prin SDK-ul `anthropic`, din lista 6.4) e scris, dar nu se cheamă: codul refuză apelul fără decizia D8 și fără cheia din mediu, iar SDK-ul nu e instalat. Textele fazelor (motivul, textul de sus, textul postării) vin din șabloane scrise de noi; fiecare text de postare se termină cu „Montat automat cu AI.” (art. 9.2). Răspunsurile înregistrate stau doar în `~/hackstage-date/redactor/`, nu în git.
