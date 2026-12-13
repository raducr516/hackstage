# Datele: filmările, probele, fișierele de adevăr

Ținut la zi de B (plan, fișa B3), de câte ori sosește o filmare. Din el se scrie partea de date din `DECLARATIONS.md`. Filmările nu intră în git: stau în `~/hackstage-date/` pe laptopul lui Cristi (`GREFFIER_MEDIA`). Pe laptopul lui Tudor dosarul nu există.

Scris pe 12 decembrie 2026, la 13:35, din `STATE-A.md`, `presets/` și `docs/`, fără acces la filmări. Ce scrie „de completat de Cristi” nu se știe de pe laptopul lui Tudor. Pe 13 decembrie, la 08:00, valorile măsurabile au fost completate de pe laptopul cu filmările; tot atunci a fost adăugat rândul despre filmările de festival.

## Filmările

| Fișier (în `~/hackstage-date/`) | Ce e | Sursa | Durată | Rezoluție, ritm | Sunet | Eticheta de drepturi |
|---|---|---|---|---|---|---|
| `cinestudy/BYAM cam 1_1.mp4` | „Before You Accuse Me”, camera 1 (larg); la sfârșit are un cartonaș (~234 s) | filmări cinestudy; după spusele lui Cristi (12 dec, 21:25), cinestudy permite oricui să le folosească, cu menționarea sursei dacă sunt publicate | 241,7 s (măsurat pe 13 dec) | H.264 1280×720, 23,976 c/s constant | AAC stereo, același mix ca WAV-ul (corelație 0,987) | `written_consent` („cu acord scris”), hotărât de oameni la 11:27 |
| `cinestudy/BYAM cam 2_1.mp4` | BYAM, camera 2 (apropiat) | idem | ~240 s | H.264 1280×720, 23,976 c/s | AAC stereo, mixul | `written_consent` |
| `cinestudy/BYAM cam 3_1.mp4` | BYAM, camera 3 (apropiat) | idem | ~240 s | H.264 1280×720, 23,976 c/s | AAC stereo, mixul | `written_consent` |
| `cinestudy/BYAM cam 4_1.mp4` | BYAM, camera 4 (apropiat / larg) | idem | ~240 s | H.264 1280×720, 23,976 c/s | AAC stereo, mixul | `written_consent` |
| `cinestudy/Before You Accuse Me (Mix).wav` | BYAM, mixul de sunet; referința sincronizării | idem | ~240 s | doar sunet | WAV, 48 kHz, 16 biți, stereo (măsurat pe 13 dec; 240,2 s) | `written_consent` |
| `cinestudy/` „Camino Fuente”, 4 camere + mix WAV | a doua piesă, aceeași formă ca BYAM | idem | ~195 s | H.264 1280×720, 23,976 c/s | AAC stereo; mix WAV | `written_consent`, ca BYAM: vin din același pachet `cinestudy` |
| filmări de festival (în afara depozitului, într-un dosar separat) | filmări de la un festival, primite de echipă în noaptea de 12 spre 13 decembrie: un artist pe scenă, publicul și imagini din dronă, luate separat, la momente diferite | tratate ca material al organizatorului | între 3 și 77 s fiecare | 4K, 50 c/s: o cameră de cinema cu imagine plată, o cameră ținută vertical, o dronă | sunetul camerei; drona nu are sunet | `organizer_preview` |

Decalajele camerelor BYAM față de mix (A3, pe eșantion): cam1 +3,7084 s, cam2 +5,1682 s, cam3 +6,7948 s, cam4 +4,1672 s. Camerele poartă același sunet mixat, nu microfoane proprii, deci materialul nu are surse sonore cu adevărat separate (important pentru A12).

Filmările de festival sunt folosite doar pe laptopul de lucru. Clipurile făcute din ele poartă eticheta „Folosit doar la HACKSTAGE” și nu se pot descărca din interfață. Din ele, în depozit sunt doar trei clipuri scurte făcute de aplicație, pe ramura separată `clipuri-demo`, puse acolo pentru juriu. Filmările originale, cadrele și numele fișierelor nu intră în depozit. Demo-ul și testele din depozit merg pe filmările `cinestudy`.

Hărți „cele mai reluate momente”: **nu au venit odată cu filmările** (nimic în `STATE-A.md` sau `docs/`). A13 a notat lipsa în `README.md`, la „Limite cunoscute”.

## Probele

| Fișier | Ce e | Cum se face | Durată | Drepturi | Adevăr |
|---|---|---|---|---|---|
| `proba-montata-provizorie.mp4` | proba de 3 minute folosită acum de `./smoke` și A4: 34 de secvențe din cele 4 camere BYAM, peste mixul de la 30 s | `.venv/bin/python -m tools.make_edited_probe` (lista: `presets/proba-montata-provizorie.json`) | 180,0 s, 4316 cadre | `written_consent` | `proba-montata-provizorie.adevar.json`, făcut de aceeași unealtă; copie în repo: `docs/adevar/exemplu.adevar.json` (doar tăieturile sunt adevărate) |
| `proba-3min.mp4` | proba de 3 minute a oamenilor, cu foaia scrisă de mână | `tools.prepare_media ... --length 180 --out-name proba-3min` (vezi `STATE-B.md`) | 180 s | nu a fost făcută: foaia scrisă de mână nu a mai venit, iar testele au mers pe proba montată provizorie | nu are |
| `proba-10min.mp4` | proba de 10 minute (A11, A13) | ca mai sus, `--length 600` | 600 s | nu a fost făcută: proba lungă a fost seara cu listă de redare (`presets/proba-lunga.json`, 65,9 minute) | nu are |
| `proba-3min-provizorie.mp4` | proba veche dintr-o cameră (A3); nu mai e folosită | `./smoke` din `BYAM cam 1_1.mp4`, 30–210 s | 180 s | `written_consent` | nu are |
| `extras-c1/` | extrasele de 30 s ale testului scurt C1 | se refac singure din probă | 2 × 30 s | ca proba | nu e nevoie |

Proba lungă (A13): piesele au doar ~4 minute, așa că proba lungă a reluat pe rând cele două piese `cinestudy` (`presets/proba-lunga.json`, 65,9 minute), cu aceleași drepturi ca ele. O filmare lungă dintr-o singură bucată nu a existat.

## Fișierele de adevăr

- Formatul tăieturilor: `greffier-truth/1`, `CONTRACT.md` §9. B3 adaugă chei opționale (permise de contract): `tempo_bpm`, `tempo_note`, `phases` (`start_s`, `peak_s`, `end_s`, `kind`, `strength` 1-3, `note`), `crowd_peaks` (`t_s`, `note`).
- Momentele reluate: `greffier-replayed/1`, cu `url`, `accessed`, `duration_s` și `intervals` de `{start_s, end_s, intensity 0..1}`, în ordine, fără suprapuneri. Numele: `<filmare>.reluate.json`.
- Toți timpii sunt de la începutul fișierului video.
- Verificarea: `.venv/bin/python -m tools.truth check <fișier>`. Șablonul și exemplele: `docs/adevar/`.

## Alte date din repo

- `fixtures/`: o seară de exemplu inventată, generată de `tools/make_fixtures.py`. Nu conține media.
- `docs/PLAN.md` pomenește o filmare de test din pregătire (archive.org, „sounds-like-dolores-2023-08-03”, CC0). **Nu o folosim** la HACKSTAGE: piesele sunt coveruri (art. 9.1).
