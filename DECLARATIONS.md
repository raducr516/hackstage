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

Lista se completează în fiecare bloc care adaugă o componentă. Licențele se verifică în blocul B12.

## Seturi de date și modele

Încă niciunul în cod. Planul (6.4) le numește pe cele care urmează: CLIP ViT-L/14, AST pe AudioSet, beat_this, RT-DETRv2 R18, Whisper large-v3-turbo.

## Instrumente AI

Claude Code (Anthropic) pentru scrierea codului. Aplicația nu face apeluri plătite la Claude (decizia D8 nu are „da”): fazele se aleg pe scorul local.
