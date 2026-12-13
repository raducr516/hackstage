# Ultimul cuvânt (blocul AV)

Blocul AV, 12 decembrie, 16:25–17:30, ramura `work-v`. Pachetul `engine/judge/`.

## Ce face

Aplicația montează singură, iar înainte ca un clip terminat să plece mai departe, Claude se uită la el. Pachetul `engine/judge` primește clipul randat și montajul lui (cadrele cu timpii lor) și dă un verdict:

- bun: nu s-a văzut nimic greșit. Observațiile orientative, dacă sunt, apar în motiv;
- de refăcut: cel puțin un defect cu greutatea întreagă. `replace_cuts` dă cadrele de înlocuit (cu tot ce s-a găsit în ele, inclusiv observațiile orientative), iar `reasons` spune de ce, în română, pentru ecran;
- necontrolat: clipul nu s-a putut verifica. Cauzele: lipsește cheia, apelurile sunt oprite, D8 nu e „da”, plafonul e atins, timpul s-a terminat, Claude a refuzat, răspunsul e stricat sau a apărut orice altă eroare. Cine cheamă funcția lasă clipul să treacă. Funcția nu aruncă niciodată excepții.

Intrarea are o singură funcție:

```python
from engine.judge import judge_clip, voice_from_signals, warm_up
verdict = judge_clip(clip_dir_or_file, edit_dict, voice=[True, None, ...], conn=conn)
```

`clip` e dosarul clipului (se judecă `clean.mp4`, fără stratul de text, iar dacă lipsește, `final.mp4`) sau un fișier. Textul ars pe imagine („montat automat cu AI”) încurca modelul la proba coordonatorului, de aceea se judecă varianta curată. `edit` e un `Edit` din contract, ca dict. `voice` spune, pe fiecare cadru, dacă se aude o voce care cântă (`None` înseamnă necunoscut). `voice_from_signals(conn, edit)` îl scoate din semnalul AST `singing` al sursei de sunet; pragul e 0,1, din `config/judge.json`. Pe BYAM, valorile sunt 0,10–0,23 când se cântă și sub 0,02 când nu.

### Cum se uită

1. Cadrele. Pe fiecare cadru al montajului se ia întâi mijlocul, la cel puțin 0,4 s de margini (sau la un sfert din cadru, dacă acesta e scurt). Cadrele de cel puțin 4 s primesc încă o imagine, la o treime și la două treimi. Imaginile se scot cu ffmpeg, într-o singură trecere, la 360 × 640 JPEG.
2. O singură cerere pe clip. Toate imaginile pleacă într-un mesaj, în ordinea cadrelor, fiecare cu eticheta „Frame i (cut k)”. Din laptop pleacă doar imaginile mici ale clipului terminat: fără sunet, fără fișierele sursă, fără nume de fișiere (un test verifică asta).
3. Întrebări închise, pe fiecare imagine, cu răspuns JSON impus prin schemă (structured outputs): `slate`, `person`, `face_visible` (ochi, nas și gură în imagine), `head_cut`, `face_split`, `headless_torso`, `shows` (unul din `face`, `hands_on_instrument`, `instrument`, `several_people`, `whole_person`, `clothing_or_body`, `hair`, `background`, `slate`) și `singing`. Părerea de ansamblu a modelului nu se cere și nu se folosește.
4. Regula (`engine/judge/rules.py`) hotărăște defectele:
   - clachetă sau alt obiect de filmare → „în imagine e o clachetă sau alt obiect de filmare”;
   - o față întreagă în imagine → bine (cu excepția de la ultimul punct);
   - doar haine, corp sau păr, sau un trunchi fără cap → „în cadru se văd doar haine, corp sau păr, fără față”;
   - mai mulți oameni: bine, dacă nu e niciun cap tăiat de margine;
   - cap tăiat de margine, sau o față care nu e întreagă → „omul din cadru are capul tăiat de marginea imaginii”;
   - mâini pe instrument, instrument, om întreg → bine;
   - nimeni, doar fundal → „în cadru nu e nimeni, doar fundal”;
   - orientativ (greutate 0,5): prim-plan cu gura închisă cât `voice` spune că se cântă → „prim-plan pe un om cu gura închisă cât se cântă (orientativ)”.
   `face_split` se întreabă, dar nu intră în regulă: pe setul etichetat a semnalat și prim-planuri bune.
5. Sunetul, fără model (`engine/judge/sound.py`): (a) clipul începe înainte de muzică, adică prima secundă e cu peste 18 dB sub nivelul median al clipului; (b) sunet saturat (peste 0,2 % din eșantioane la ±0,999) sau aproape liniște (sub −50 dBFS).
6. Verdictul. Orice defect cu greutatea ≥ 1, din imagine sau din sunet, dă „de refăcut”. Dacă nu e niciunul, dar bugetul nu a ajuns pentru câte o imagine din fiecare cadru, verdictul e „necontrolat”. Altfel e „bun”.

### Bugetul de timp

Implicit 25 s (`budget_s`). Înainte de cerere se estimează durata: `estimate_base_s + estimate_frame_s × n` (8 s + 0,5 s pe imagine, valori puse cu marjă față de ce am măsurat mai jos), plus 1,5 s pentru scos imaginile. Cât timp estimarea nu încape în buget, se iau mai puține imagini: întâi câte una pe cadru, de la cele mai lungi cadre, apoi cele în plus. Cererea primește ca limită de timp exact cât a rămas din buget și nu se reîncearcă (`max_retries=0`). Peste limită, verdictul e „necontrolat”.

### Păstrarea modelului „cald”

`shared_backend` ține un singur client pe proces (o conexiune HTTP deschisă între clipuri). `warm_up(cfg)` verifică întrerupătoarele și face clientul la pornire, fără să trimită vreo cerere, pentru că o cerere de încălzire ar costa bani. Cererea are partea fixă (instrucțiunile) marcată pentru cache: de la a doua cerere, 972 de tokeni se citesc din cache.

### Același clip, același verdict

Verdictul (în afară de „necontrolat”) se scrie lângă clip, în `judge-<primele 16 caractere din sha256>.json`, cu răspunsurile date pe fiecare imagine. La o nouă chemare pentru același fișier nu mai pleacă nicio cerere: regula se aplică din nou pe răspunsurile păstrate, așa că verdictul e același, iar `voice` și pragurile de acum se aplică. Răspunsurile păstrate se folosesc doar dacă întrebările sunt aceleași (`QUESTIONS_VERSION`) și mărimea imaginii e aceeași. Fără asta, două cereri pe același clip nu dau mereu aceleași răspunsuri: la clip-0002, cadrul 7 a primit o dată și „cap tăiat”, o dată nu.

### Configurația

`config/judge.json` (sau `GREFFIER_JUDGE_CONFIG`): `backend`, `model` (`claude-opus-5-5`), `effort` (`low`), `max_tokens`, mărimea imaginii, bugetul și estimările, `max_frames` (16), marginile, `long_cut_s`, `max_frames_per_cut`, greutățile defectelor, `redo_min_weight`, `voice_min_singing` și pragurile de sunet.

### Cheia, întrerupătoarele, plafonul

Pachetul le ia prin import de la Redactor (A6), fără un mecanism al lui:

- `engine.moments.editor.live_allowed()`: `GREFFIER_NO_CALLS=1` oprește orice apel (îl pun `./smoke` și testele, prin `force_offline`). Fără `GREFFIER_D8=da` sau fără `ANTHROPIC_API_KEY`, nu pleacă nicio cerere și verdictul e „necontrolat”;
- cheia se citește din mediu. Dacă lipsește acolo, se ia din `.env`, din rădăcina copiei (ignorat de git), doar `ANTHROPIC_API_KEY` și `GREFFIER_D8`, și niciodată când `GREFFIER_NO_CALLS` e pus. Cheia nu se afișează și nu se scrie nicăieri;
- prețurile (`editor.cost_usd`), plafonul (`editor.CAP_TOTAL_USD` 60 $, `CAP_HOUR_USD` 6 $), verificarea răspunsului (`editor.parse_response`: întâi `stop_reason`, apoi refuzul, iar orice altceva decât `end_turn` e respins) și beta-ul de rezervă la refuz (`server-side-fallback-2026-07-01`, `fallbacks: "default"`);
- costul (`engine/judge/ledger.py`): cu baza serii, fiecare cerere e un rând în `editor_calls`, cu `made_by = 'judge'` și `n` negativ. Așa, `spent()` al Redactorului adună și costul acestor cereri sub același plafon, iar numerotarea Redactorului (`MAX(n)`) și numărul apelurilor lui nu se schimbă. Fără bază (uneltele), cererile se trec în `data/judge/ledger.jsonl`. `GREFFIER_JUDGE_MAX_REQUESTS` limitează numărul de cereri din fișier; așa am ținut limita de 60 a blocului.

Cererea urmează skillul `claude-api` (citit la 16:45): `client.beta.messages.create`, `output_config.effort` pus explicit, fără parametrul `thinking` (pe acest model gândirea e mereu pornită), fără `temperature`/`top_p`/`top_k`, fără unelte, `output_config.format` cu schemă JSON, `stop_reason` verificat înainte de conținut.

## Uneltele

- `.venv/bin/python -m tools.judge_clip <dosarul clipului> [--edit edit.json] [--db …/greffier.db] [--store DIR] [--json]` judecă un clip și tipărește tabelul verdictului. Montajul îl ia din baza serii de lângă dosarul `clips/`, citită dintr-o copie și niciodată scrisă. Pe un dosar care nu se poate scrie (copia stabilă), dați `--store`. Exemplu: `GREFFIER_D8=da .venv/bin/python -m tools.judge_clip ~/hackstage/data/evening/clips/clip-0001 --store data/judge/verdicts`.
- `.venv/bin/python -m tools.judge_measure [--size 360x640] [--group 17]` trimite setul etichetat în grupuri de câte 17 imagini (o cerere pe grup, ca la un clip) și dă cele trei cifre. `--rescore data/judge/measure-360x640.json` aplică regula de acum pe răspunsurile păstrate, fără nicio cerere.
- `.venv/bin/python -m tools.judge_truth make|sheets` reface imaginile setului etichetat din filmări și planșele mici.

## Setul etichetat

`~/hackstage-date/judge-truth/` (în afara git): `frames/` are 69 de ferestre verticale 9:16, de 540 × 960, tăiate intenționat în locuri bune și rele din cele 4 camere BYAM, cele 4 camere Camino Fuente și proba montată provizorie: centrate, decentrate, pe o față, pe o cămașă, pe fundal, plus primele secunde ale camerelor BYAM, unde se ține clacheta. `labels.json` are etichetele (`format: greffier-judge-truth/1`). Le-am pus după planșe mici: 11 clachete, 22 de capete tăiate sau doar haine/păr, 30 de cadre bune, 5 goale și unul nehotărât, lăsat în afara cifrelor.

După prima măsurătoare am corectat trei etichete, la o privire pe imaginea mare: `c1-0001.0-20` (omul tăiat de marginea dreaptă, cu capul în afara cadrului), `b1-0060.0-50` și `p-0080.0-50` (fața solistului tăiată de marginea dreaptă). În planșa mică le notasem „bune”. Toate trei sunt corectate în direcția în care le judecase și modelul; cifrele cu etichetele inițiale sunt și ele mai jos. Clacheta `b4-0000.5-50` e complet nefocalizată; nici cu ochiul nu se recunoaște fără context.

## Cifrele

Toate cu `claude-opus-5-5`, effort `low`, 12 decembrie, 16:45–17:15.

### Setul etichetat, regula finală (`--rescore`)

| mărimea | clachete semnalate ca clachetă | clachete respinse (orice defect) | cap tăiat / doar haine semnalate | cadre bune respinse | cadre goale semnalate | secunde pe cerere de 17 imagini | tokeni de intrare pe 68 de imagini |
|---|---|---|---|---|---|---|---|
| 360 × 640 (aleasă) | 10/11 | 11/11 | 20/22 = 91 % | 2/30 = 7 % | 2/5 | 7,8–9,9 | 21 488 |
| 270 × 480 | 10/11 | 11/11 | 20/22 = 91 % | 2/30 = 7 % | 3/5 | 8,1–12,0 | 13 396 |
| 540 × 960 | 10/11 | 11/11 | 19/22 = 86 % | 3/30 = 10 % | 3/5 | 7,7–8,9 | 48 756 |

- Cu etichetele inițiale (fără cele trei corecturi), la 360 × 640: capete tăiate / haine 17/19 = 89 %, cadre bune respinse 5/33 = 15 %.
- Clacheta nefocalizată e respinsă ca „nimeni, doar fundal”, nu ca clachetă. Cer „Gata când”: fiecare clachetă semnalată. Ca respingere, cerința e îndeplinită (11/11). Ca recunoaștere a clachetei, 10/11.
- Ratările constante, la toate mărimile: `c3-0050.0-50` (jumătate de față la marginea dreaptă; modelul spune că ochii, nasul și gura se văd), `b3-0090.0-20` (o fâșie de umăr lângă microfon; modelul spune „instrument”). Bune respinse: `c3-0050.0-75` (un prim-plan cu ceafa tăiată) și `p-0050.0-50` (plan larg).
- De ce 360 × 640: aceeași exactitate ca 270 × 480 și mai bună decât 540 × 960. Timpul e același la toate mărimile, fiindcă e dat de răspunsul scris, nu de imagini. 270 × 480 costă cu ~35 % mai puțini tokeni de intrare, dar 360 × 640 lasă mai mulți pixeli pentru fețele mici din planurile largi. Diferența de cost pe clip e de ~0,005 $.
- Prima variantă a întrebărilor (fără `headless_torso` și `face_split`, cu altă regulă) a dat 10/11 clachete, 15/19 capete și 7/33 de cadre bune respinse. Răspunsurile ei sunt în `data/judge/measure-360x640-v1.json`.
- Atenție: 69 de imagini din două filmări de studio ale aceleiași echipe sunt un indiciu, nu o măsurătoare. Regula a fost reglată pe același set pe care e măsurată.

### Cele două clipuri văzute de oameni (`~/hackstage/data/evening/clips/`, citite fără să fie scrise)

| clip | verdict | cadre de înlocuit și de ce | imagini | cererea | în total |
|---|---|---|---|---|---|
| clip-0001 (18,8 s) | de refăcut | 1 (cam1, 0–4 s): clachetă; 2 (cam3, 4–12 s) și 4 (cam3, 14–18,8 s): prim-plan cu gura închisă cât se cântă (orientativ); sunetul: clipul începe înainte de muzică (prima secundă −55 dB, față de −33 dB mediana) | 7 | 4,8 s | 5,7 s |
| clip-0002 (17,6 s) | de refăcut | 1 și 6 (cam1, plan larg): fața solistului tăiată de marginea dreaptă; 2 (cam3): doar păr, fără față; 7 (cam4): cămașă și bărbie, cap tăiat | 8 | 4,1 s | 5,0 s |

Am verificat cu ochiul planșele imaginilor judecate (clacheta în cadrul 1 al clipului 1; prim-planurile cam3 cu gura închisă cât cântă celălalt; creștetul, cămașa cu bărbia și fața tăiată în clipul 2). A doua chemare pe fiecare clip a dat același verdict, din ce era păstrat, în 0,08 s, fără nicio cerere.

### Timpul, căderile, costul

- Un clip de ~18–19 s, judecat în 5,0–5,7 s (bugetul e 25 s). Cererea durează 4,1–4,8 s; restul sunt scosul imaginilor și sunetul.
- Timp forțat (buget 3 s, estimarea pusă la zero): „necontrolat”, cu motivul „Claude nu a răspuns în 2 s”, după 3,5 s. Funcția s-a întors cu ~0,5 s peste buget: limita de timp a SDK-ului nu e la milisecundă.
- Fără întrerupătoare: cu `GREFFIER_NO_CALLS=1` și fără `GREFFIER_D8=da` (cheia era în `.env`), verdictul e „necontrolat”, fără nicio cerere.
- Costul blocului: 24 de cereri (limita era 60). 119 737 de tokeni de intrare, 19 084 de ieșire, 19 052 citiți din cache, 1 774 scriși în cache: 0,87 $ în total. Un clip costă ~0,018–0,021 $.
- Memoria: nu mai e o cerință, fiindcă modelul nu rulează local.

## Cum se leagă în drumul automat (pentru blocul următor)

Fișierele comune nu le-am atins. Legătura se face așa:

1. Unde: în procesul de randare (`engine/render/live.py`), după ce clipul unei faze a trecut `verify.check_clip` și înainte de mutarea în `clips/<id>/` și de intrarea în coadă. Clipurile la comandă nu au montaj și nu trec prin judecată.
2. La pornirea procesului: `warm_up(load_config(), conn)`. Rezultatul `(ok, why)` merge în `ProcessStatus.message` (de exemplu „ultimul cuvânt: oprit, decizia D8 nu e «da»”).
3. Apelul: `v = judge_clip(tmp_dir, edit, voice=voice_from_signals(conn, edit, cfg["voice_min_singing"]), conn=conn)`. `store_dir` rămâne implicit dosarul clipului, deci `judge-*.json` se mută odată cu el.
4. După verdict:
   - „bun”: clipul intră cum hotărăște scorul (gata sau de văzut);
   - „necontrolat”: clipul trece la fel (decizia oamenilor), iar motivul se pune în jurnal și pe clip;
   - „de refăcut”: i se cere montajului un singur plan nou în care cadrele din `v["replace_cuts"]` sunt înlocuite. Montajul (`engine/edit`) are nevoie de un parametru nou, de exemplu „intervale interzise” `[(source_id, start_t, end_t)]`, luate din cadrele numite. Pentru „clipul începe înainte de muzică”, capătul din stânga trebuie mutat după primul cadru. Clipul nou se randează și se judecă din nou. La al doilea „de refăcut”, clipul intră „de văzut” (`review`), cu motivele pe el. Pentru același clip nu există a treia încercare.
5. Timpul: limita din plan 6.5 este de 35 s pentru un clip nou. Judecata a măsurat ~5–6 s, iar bugetul ei e 25 s. Un „de refăcut” dublează randarea și judecata (~3 + 6 s).
6. Costul: cu `conn`, cererile intră sub plafonul Redactorului. Linia de jurnal propusă: „Ultimul cuvânt pentru clip-0003: de refăcut (cadrele 1, 6: …), 5,2 s, 0,02 $”.

### Câmpurile propuse pentru contract (agentul B)

Pe `Clip`, un câmp opțional nou, `judge` (`null` cât nu s-a judecat sau la un clip la comandă):

```
judge: {
  verdict: "good" | "redo" | "unchecked",      // pe ecran: bun · de refăcut · necontrolat
  reason: str,                                  // o propoziție în română
  reasons: [str],                               // „Cadrul 2 (cam3, 2,2–6,0 s): …”, gata de afișat
  replace_cuts: [int],                          // indicii cadrelor din Edit.cuts (de la 0)
  attempt: 1 | 2,                               // a doua judecată, după un plan refăcut
  model: str | null, elapsed_s: float, cost_usd: float,
  checked_at: str                               // ceasul de perete
}
```

B le arată pe cartonașul clipului: insigna cu verdictul, lista de motive și cadrele marcate pe cronologie. Un clip `review` intrat după două „de refăcut” se recunoaște după `attempt: 2` și `verdict: "redo"`.

## Licențe

- `anthropic` 2.20.0 (SDK-ul Python oficial): Apache-2.0, din metadatele pachetului. E singura dependență adăugată (`pyproject.toml`, `uv.lock`) și e cea din plan 6.4. Claude e un serviciu plătit, pe contul propriu.
- Proba de la începutul blocului, oprită la 16:38 la decizia oamenilor: `mlx-vlm` 0.8.4 (MIT) și `mlx` 0.32.5 (MIT), din metadate, cu modelul `mlx-community/Qwen3-VL-4B-Instruct-4bit` (originalul `Qwen/Qwen3-VL-4B-Instruct` e Apache-2.0 pe hub). Nu au rămas în dependențe și nici în cod. Rulat local, modelul a dat 2,3 s pe imagine la 360 × 640, cu încărcarea și încălzirea de 63 s pe laptopul încărcat.

## Ce nu e terminat

- Legarea în drumul automat (mai sus) și parametrul „intervale interzise” al montajului: sunt în blocul următor.
- Testul cu apel real (`test_real_call_on_the_slate_clip`) e marcat `real_call` și `slow`. Rulează doar cu `--real-calls`, cu D8 „da” și cu cheia în mediu. Nu l-am rulat prin pytest; clipurile le-am judecat prin unealtă.
- Setul etichetat e mic și dintr-un singur fel de filmare (studio, doi chitariști). Lipsesc publicul, scena mare, luminile și ecranele LED.
- Jumătatea de față la margine (`c3-0050.0-50`) și fâșiile de umăr nu se prind. Prim-planurile cu ceafa tăiată sunt uneori respinse.
- Sunetul saturat și liniștea sunt verificate doar pe semnale generate; pe clipurile BYAM nu au apărut.
- Limita de timp poate fi depășită cu ~0,5 s (măsurat la buget 3 s).
- Fallback-ul la refuz („default”) e trimis, dar niciun refuz n-a apărut, deci calea lui nu e încercată pe viu.

## AJ: ultimul cuvânt nu strică (12 decembrie, 18:15–19:25)

Gustul oamenilor (18:13) e acum regula judecătorului:

- **Fața întreagă, nu capul întreg** (ca regula planificatorului din A9T). Întrebările închise sunt `slate`, `person`, `face`, `eyes_inside`, `mouth_chin_inside`, `side_edge_cuts_face`, `shows`, `singing` (`QUESTIONS_VERSION` 3). Fața e întreagă când ambii ochi, gura și bărbia sunt în imagine și nicio margine laterală nu trece prin ochi, nas sau gură. Părul sau creștetul tăiat de marginea de sus nu contează. Un ochi, gura sau bărbia în afară, ori marginea laterală prin față: `face_cut`.
- **Mâinile pe instrument** sunt un detaliu bun până la `hands_max_s` (4,5 s, două măsuri la 110 BPM). Peste atât: `hands_long`, care nu trimite clipul la un om.
- **Doar haine, doar păr sau o imagine neclară** (`blur`) rămân defecte (`body_only`).
- **Un cadru se judecă după toate imaginile lui.** Dacă fața e tăiată într-o imagine, dar e întreagă în tot atâtea imagini ale aceluiași cadru, e un prim-plan care se mișcă la margine, nu o față tăiată.
- **Aceeași imagine, același răspuns.** Răspunsurile se păstrează după SHA-256 al imaginii JPEG trimise (`data/ledger-judge-answers.db`, lângă registru; `GREFFIER_JUDGE_ANSWERS`), deci o imagine văzută o dată nu mai e întrebată.
- **Nu strică.** Clipul refăcut intră doar dacă e mai bun după numărătoarea judecătorului (`engine/judge/compare.py`): cel mult tot atâtea defecte grele, greutate totală mai mică, și niciun prim-plan cu fața întreagă înlocuit de imagini fără față. Altfel intră primul clip, neschimbat, cu verdictul și motivele primei judecăți. Clipul ajunge „de văzut” doar pentru un defect din `review_defects` (față tăiată, doar haine, nimeni, clachetă, sunet stricat). Observațiile orientative singure nu îl trimit acolo.
- **Ce poate înlocui un cadru respins**, în ordinea asta (`Planner.redo_cost`): planul larg pe cel care cântă (planul larg vecin ținut mai mult), altă cameră reală pe care răspunsul păstrat despre camere o arată cu fața lui întreagă, apoi încadrarea virtuală mai strânsă. Orice altceva costă `redo.other`. Fâșia peste copia estompată vine doar la urmă și niciodată pentru primul cadru. Dacă respins e începutul (sau sfârșitul) și nimic bun nu îl acoperă, clipul începe (sau se termină) acolo unde există o imagine bună, cât timp păstrează cel puțin 60 % din lungime și 8 s.

## Privirea după sfârșit (blocul end-check, 13 decembrie)

Unele clipuri se opreau în mijlocul acțiunii: un gest, un drum spre public, ceva fluturat sau aruncat, un schimb cu publicul. Acum judecătorul se uită și la secundele de după capătul clipului, în aceeași cerere.

Întrebarea cere mai mult decât cântatul obișnuit. Cât timp oamenii doar cântă, rapează sau dansează ca înainte, răspunsul e „nu” și clipul rămâne cum e. Prima formulare număra și „un vers în curs”, iar atunci aproape orice clip cu voce continuă era prelungit și întârzia cu vreo 15 s. Cu formularea de acum, pe aceleași filmări, prelungirea se cere la un obiect fluturat spre public și nu se cere la cântatul la microfon.

- Cadrele de după. `Renderer.after_points` (engine/render/live.py) ia punctele `after_s` (1,5, 3,5 și 5,5 s după capăt) din arhiva sursei pe care se termină clipul; când ultimul cadru e împrumutat sau din materialul de umplutură, din sursa care dă sunetul clipului. Dacă nu sunt înregistrate cel puțin `after_min_frames` (2) puncte, nu se așteaptă nimic: clipul merge ca înainte. `extract_after` (frames.py) scoate imaginea întreagă, micșorată la `after_width`.
- Cererea. Imaginile pleacă după cadrele clipului, cu eticheta „After the end of the clip, picture k (+x s, not a frame of the clip)”, plus o întrebare: `after_end` = `ends_mid_action`, `continues_s`, `what` (câteva cuvinte în română). Întrebările pe cadru și textul de sistem nu se schimbă; răspunsurile pe cadru se socotesc numai pentru cadrele clipului. Cadrele ultimului cadru de montaj pleacă mereu cu ele, chiar dacă sunt în cartea de răspunsuri (răspunsul păstrat rămâne cel folosit).
- Regula (`end_extension`, rules.py): capătul se mută cu `continues_s` + `end_margin_s` (0,5), cel mult `max_extend_s` (6); sub `min_extend_s` (1) nu se face nimic.
- Refacerea. Aceeași refacere unică: un clip „bun” se reface doar pentru capăt (`replan` cu fereastra [început, capăt nou], capătul pus pe începutul de măsură cel mai apropiat când e ritm, cel mult `hard_max_s` = 26 s tot clipul, niciodată după capătul înregistrării). Un clip „de refăcut” primește capătul nou în același plan nou. Al doilea verdict nu mai cere prelungire. Un clip doar prelungit intră dacă nu e mai rău decât primul (`better(..., equal_ok=True)`); altfel intră primul, neschimbat.
- Jurnalul: „Clipul se oprea în mijlocul acțiunii (…): l-am prelungit cu 3,5 s.” Fraza aceasta e și în `Clip.judge.reason`; contractul nu se schimbă.
- Oricând lipsește ceva (oprit din `end_check`, fără apeluri, timp puțin, imagini necitite, câmpul lipsă) clipul merge exact ca înainte.
