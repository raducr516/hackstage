# Contractul Grefier

Versiunea `0.12.0` (blocul A9T; `0.11.0` era A9, `0.10.0` era A8U, `0.9.0` era A8, `0.8.0` era A7, `0.7.0` era A6, `0.6.0` era A5, `0.5.0` era A4, `0.4.0` era A3, `0.3.0` era A2, `0.2.0` era A1, `0.1.0` era A0). Îl schimbă doar agentul A; fiecare schimbare se anunță în `STATE-A.md`.

Sursa de adevăr pentru nume și tipuri este `engine/core/contract.py` (modele pydantic). Documentul de față le explică. Câte un exemplu valid din fiecare obiect stă în `fixtures/`, iar testul `engine/tests/test_fixtures.py` le validează pe modele, deci exemplele nu pot rămâne în urma contractului.

## 1. Timpul

- **Ceasul serii** (`*_t`): secunde, număr zecimal, de la începutul serii. Toate obiectele folosesc acest ceas.
- **Convenția de semn:** `timpul serii = timpul sursei + offset_s`. O sursă căreia îi lipsesc primele 1,37 secunde are `offset_s = +1.37`.
- **Ceasul de perete** (`*_at`): text ISO-8601 cu fus orar, de exemplu `2026-12-12T21:31:44+02:00`.
- **Poziția de pornire și decalajul implicit:** o sursă redată ca live începe la `start_position_s` în fișier. Dacă presetul nu dă `offset_s`, captura pune `offset_s = -start_position_s`, adică acel punct din fișier cade la secunda 0 a serii. Blocul de sincronizare (A3) îl corectează.
- **Ceasul serii e sunetul sursei de referință** (`Source.sync_reference`, nou în 0.4.0): sursa marcată `sync_reference` în preset, altfel prima sursă doar de sunet (mixul de la pupitru), altfel prima sursă. Ea e `locked` de la pornire, cu `sync_confidence = 0` (nu se compară cu nimic); decalajul ei rămâne cel din preset.
- **Când se schimbă decalajul unei surse** (0.4.0): `start_t`/`end_t` ale tuturor segmentelor ei deja indexate se mută cu aceeași diferență, în aceeași tranzacție; fișierele și timpul sursei nu se schimbă. Clipurile se taie după timpul sursei, cu decalajul din momentul cererii.
- `clock.speed` e 1 sau 4. Duratele din plan se măsoară pe ceasul serii; doar limitele de rețea sunt în timp real.
- Interfața afișează orele ca `21:39:52` și zecimalele cu virgulă. JSON-ul folosește punct.

## 2. Valori de stare (cod → text în interfață)

| Câmp | Valori |
|---|---|
| `Source.input_kind` | `file` fișier · `device` dispozitiv · `stream_url` adresă de flux |
| `angle` | `wide` larg · `medium` mediu · `closeup` prim-plan · `crowd` public · `aerial` aerian (0.5.0) · `other` altceva (0.5.0: cadru negru, grafică; nu intră în montaj) · `broadcast` transmisie · `unknown` necunoscut |
| `rights` | `own` „al nostru” · `written_consent` „cu acord scris” · `organizer_preview` „material organizator: doar previzualizare” |
| `Source.sync_state` | `searching` caută · `locked` prinsă · `lost` pierdută |
| `Source.capture_state` | `idle` · `starting` · `running` · `ended` · `failed` · `refused` (refuzată la pornire; motivul în `message`) |
| `Region.kind` | `promo_band` banda promoțională · `logo` · `other` |
| `JournalLine.kind` | `sound` sunet · `music` muzică · `scene` scenă · `speech` vorbă · `marker` marcaj · `system` sistem |
| `Moment.status` | `detected` detectată · `pending` în așteptare · `ready` gata · `edited` montată · `expired` expirată · `dropped` lăsată |
| `Moment.origin` | `editor` Redactor · `local` · `marker` marcaj · `chat` |
| `Clip.status` | `rendering` se randează · `ready` gata · `review` de văzut · `approved` aprobat · `rejected` respins · `sent` trimis |
| `Cost.mode` | `local` scor local, fără apeluri · `recorded` răspunsuri înregistrate · `live` apeluri reale |
| `ProcessStatus.name` | `capture` · `analysis` · `brain` · `render` · `server` |
| `ProcessStatus.state` | `idle` · `running` · `stopped` · `failed` |

Eticheta `organizer_preview` blochează descărcarea și partajarea; clipul primește colțul „folosit doar la HACKSTAGE”.

## 3. Obiectele

Câmpurile marcate „?” pot fi `null` sau lipsi.

**Region** (dreptunghi în coordonate normalizate 0..1, origine sus-stânga): `kind, x, y, w, h, label`.

**Source**: `id, name, input_kind, uri, angle, rights, start_position_s` (de unde pornește redarea în sursă), `offset_s, sync_confidence` (raportul vârfului de corelație: vârful principal împărțit la cel mai înalt vârf aflat la peste 0,5 s de el; ≥ 0, plafonat la 99; 0 = nu se poate spune încă; schimbat în 0.3.0, înainte era 0..1), `sync_state, sync_reference` (0.4.0: sunetul acestei surse e ceasul serii; implicit `false`), `avoid_regions[Region], capture_state, width?, height?, fps?, has_audio, message, proxy_url?` (adresa listei HLS a copiei mici, de forma `/media/sources/<id>/proxy.m3u8`; o pui direct în `<video src>`; nou în 0.2.0). Din 0.10.0 (A8U) `continuous` (implicit `false`): o cameră separată, un singur cadru continuu, fără regie; procesul de secvențe nu caută tăieturi în ea, ci îi pune unghiul o dată la 2 s (cu `angle` `unknown`), iar unghiul se schimbă doar după cel puțin 6 s cu altă etichetă (zoom, cameră mobilă). Presetul o cere cu `"continuous": true`; o transmisie montată rămâne `broadcast`.

Sincronizarea (A3, 0.4.0): la fiecare 10 s pe ceasul serii, ultimele 30 s din sunetul fiecărei surse se caută în sunetul referinței. Sursa trece în `locked` când două calcule la rând dau același decalaj (±20 ms) cu încredere ≥ 4; abia atunci se scrie `offset_s`. Trece în `lost` când încrederea scade sub 2 de trei ori la rând; decalajul rămâne cel de dinainte. Cât e `searching`, decalajul rămâne cel din preset (nu se inventează). Fiecare prindere, pierdere și deriva de la sfârșit (decalajul din ultimul minut minus cel din primul) intră în jurnal ca linii `system`, cu `values` (`offset_s`, `confidence`, `drift_ms`).

**Segment** (bucată decodabilă singură): `source_id, index, start_t, end_t, file, track` (nou în 0.2.0, implicit `archive`). `file` e URL relativ la server (`/media/sources/<id>/<track>/<nnnnnn>.ts`). Trei piste pe sursă:
- `archive`: copie fără recodare, MPEG-TS, ~2 s, tăiată doar pe cadre-cheie, deci 2-5 s; din ea se taie clipurile (și sunetul lor); o sursă de 60 de cadre rămâne de 60;
- `proxy`: copia mică, 640 px lățime, 25 de cadre, H.264 + AAC, 1 s; pentru analiză și afișare;
- `audio`: sunetul de analiză, WAV 16 kHz mono, 2 s; doar pentru analiză.
Timpii vin din pachetele scrise efectiv. Timestamp-urile din fișiere sunt timpul sursei (fără decalajul de multiplexare), deci `timpul serii = pts + offset_s`.

**Shot** (secvența: interval de acoperire din care alege montajul): `id, source_id, start_t, end_t, angle, confidence, thumbnail?, open` (`open` nou în 0.5.0, implicit `false`).
Din 0.5.0 (A4) le face procesul de secvențe din copia mică a fiecărei surse cu imagine. `id` e `<source_id>-<nnnn>`, stabil. La o sursă cu unghi `unknown` sau `broadcast` (o transmisie montată), fiecare tăietură a regiei începe o secvență nouă, iar unghiul vine din imagine: `wide`, `closeup`, `crowd`, `aerial` sau `other`; `confidence` e diferența dintre primele două potriviri (0..1). La o sursă cu alt unghi declarat, unghiul e cel declarat și fiecare interval continuu de captură e o secvență. Secvența curentă a sursei are `open: true`: crește și se schimbă (`shot.updated`), iar unghiul ei e provizoriu. Când se încheie, primește `open: false` și miniatura, `thumbnail` = `/media/shots/<id>.jpg` (JPEG mic, ~200 × 112, un cadru din mijlocul secvenței). Secvența are cel puțin 1,5 s. Secvențele `other` nu intră în montaj.

**JournalLine** (jurnalul doar crește; `seq` strict crescător): `seq, t, kind, source_id?, angle?, text` (scurt, în română), `values` (dicționar nume → număr), `confidence`, `source_t?` (nou în 0.6.0). Din 0.11.0 (A9, fișa pasul 7), linii de scenă cu numărul de oameni pe care îi arată o cameră, când se schimbă și ține 2 s: „„Camera 1”: 2 oameni în imagine (înainte 1)”, cu `values.people`; detecția merge continuu la 1 cadru pe secundă cât creierul nu are altceva de făcut, deci la x4 cu mai multe camere liniile pot întârzia.
**Timpul unei linii (0.6.0):** o linie despre ce s-a auzit sau s-a văzut într-o sursă (`sound`, `music`, `speech`, `scene`) poartă `source_id` și `source_t`, timpul sursei la care s-a întâmplat. Pentru ea, `t = source_t + offset_s` al sursei **de acum**: serverul îl calculează la fiecare citire, iar interfața îl mută când primește un `source.updated` cu alt `offset_s` (ca la segmente). O scenă notată la secunda 10 a sursei înainte de sincronizare se citește la secunda 70 după o prindere de +60 s. Liniile fără `source_t` (`system`: o sursă s-a prins, un clip e gata) își păstrează timpul serii de la scriere. Ordinea din jurnal e ordinea scrierii (`seq`), nu neapărat ordinea lui `t`. Textul liniilor de sunet începe cu minutul și secunda (`2:13 Sala a urcat…`), calculate la scriere.

**ScoreParts**: `hook` (0-25, primele două secunde), `strength` (0-25, forța momentului), `clarity` (0-20, se înțelege fără context), `reaction` (0-15, reacția sălii), `quality` (0-15, imagine și sunet). Din 0.10.0 maximul fiecărei părți e al fazei, în `Moment.score_max` (vezi mai jos): fără public măsurabil, cele 15 puncte ale reacției se împart celorlalte patru. **0.11.0 (recenzia A8U, nr. 1):** maximele vin din ponderile profilului, deci nu sunt fixe: la UGC (30/25/15/20/10) fără public ele devin 37,5/31,25/18,75/0/12,5. Schema lasă fiecare parte între 0 și 100, iar validarea `Moment` cere fiecare parte ≤ maximul ei din `score_max`. Un scor care ar ieși totuși din limite nu mai oprește creierul: părțile se aduc la maxim, iar jurnalul primește o dată linia de sistem „Faza moment-0002: scorul ieșea din limite (…); părțile au fost aduse la maxim.” (o fază care tot nu se poate scrie e lăsată deoparte, cu linia ei).

**Moment** (faza): `id` (stabil), `kind` (text liber: `drop`, `singalong`, `crowd_roar`, `speech`, `marker`, din 0.10.0 și `entry`…), `start_t ≤ peak_t ≤ end_t`, `status, subject, score: ScoreParts, score_total` (= suma părților), `confidence, reason` (o propoziție), `top_text, post_text, safety_flags[str], origin, created_at`, din 0.10.0 `score_max?` și `hall_measured?`.
Reguli: scor ≥ 70 și încredere ≥ 0,6 → clipul intră „gata”; altfel „de văzut”. Scor < 50 → nu se montează. Pragurile exacte vin din profil.

**Seara fără public (0.10.0, A8U).** Aplicația e universală: de la o singură înregistrare la multe camere; nimic nu presupune o cameră pe public sau sunetul sălii. Seara are **public măsurabil** din clipa în care presetul spune `"audience": true`, o secvență a primit unghiul `crowd` sau indicele sălii (uralele AST, semnalul `cheer`) a stat la cel puțin 0,15 timp de 3 s la rând. **0.11.0 (recenzia A8U, nr. 3):** fiecare fază e judecată după publicul cunoscut la propriul ei sfârșit (`end_t`), nu după ce aduce o analiză întârziată: o secvență de public de la 120 s nu mai face să aștepte sala o fază încheiată la 70 s. Până atunci:
- `hall_measured` = `false`; reacția sălii e 0 din 0, iar cele 15 puncte se împart proporțional celorlalte patru părți (× 100/85): `score_max` = `{hook: 29.41, strength: 29.41, clarity: 23.53, reaction: 0, quality: 17.65}`, deci scorul merge tot până la 100 și `score_total` e tot suma părților. Cu public măsurabil, `score_max` = `{25, 25, 20, 15, 15}` și `hall_measured` = `true`. Interfața arată maximul din `score_max` (de exemplu „reacția sălii: nemăsurată, punctele ei la celelalte părți”); fără `score_max` (exemple vechi) maximul e cel din plan;
- o fază nu mai așteaptă sala: la sfârșitul ferestrei e `ready` cu scor ≥ `edit_min_score`, altfel `dropped` (nu `pending`);
- fazele vin din muzică: nivelul urcă și rămâne sus (`surge`), atacuri mai dese sau un sunet mai strălucitor, ca un instrument care intră (`entry`), căderea basului (`drop`); mișcarea pe scenă adaugă la curbă, dar nu face singură o fază;
- `reason` numește ce s-a întâmplat, cu cifrele lui („La 1:35 nivelul urcă cu 5,4 dB față de cele 8 s dinainte și rămâne sus, atacurile se îndesesc (×1,22)…; curba ajunge la 0,58.”). **Un motiv numește sala doar când reacția ei e în scor.**

**Fazele în live (0.7.0, A6).** Le face procesul creierului din curba de potențial, semnale, secvențe, bătăi și marcaje. `id` e `moment-<nnnn>`, stabil. Stările, în ordinea în care apar:
- `detected`: curba a stat peste prag cel puțin 1,5 s (fulgerele singure nu ajung niciodată la prag) sau omul a apăsat „Asta!”; fereastra e încă deschisă, deci `end_t` crește (`moment.updated`);
- la sfârșitul ferestrei: `pending` dacă sala nu a reacționat încă (scorul nu are încă reacția în el); `ready` dacă a reacționat și scorul e cel puțin `edit_min_score` (50); `dropped` dacă a reacționat și scorul e sub 50;
- `pending` → `ready` (sau `dropped`) când vine reacția în fereastra ei. Din 0.10.0, `pending` apare doar într-o seară cu public măsurabil (vezi „Seara fără public”). **0.11.0 (A9, premisa oamenilor: nimic nu depinde de public):** o fază pe care sala o ignoră nu mai expiră. La un minut după vârf (sau la sfârșitul serii) e judecată pe muzică, ca într-o seară fără public: `score_max` fără reacție (punctele ei la celelalte părți), `hall_measured: false`, iar `reason` se termină cu „Sala nu a reacționat în 60 s: faza e judecată pe muzică.”; apoi `ready` cu scor ≥ `edit_min_score`, altfel `dropped`. Regula locală nu mai produce `expired` (valoarea rămâne în listă);
- două faze care se suprapun se unesc: rămâne cea mai veche, cealaltă devine `dropped` cu `reason` „Unită cu moment-0003.”. Din 0.9.0 (recenzia A6, nr. 3) fiecare declanșare își face întâi fereastra ei; unirea acoperă ambele ferestre, ia vârful mai înalt, ține fereastra deschisă până după ultima declanșare și judecă din nou scorul și starea pe toată unirea;
- `edited` o pune montajul (A7, 0.8.0): faza `ready` primește montajul imediat ce bătăile și secvențele ajung dincolo de sfârșitul ei (bătăile vin cu ~7,5 s întârziere), sau când seara s-a terminat; atunci devine `edited` (`moment.updated`) și apare `edit.created`;
- din 0.9.0 (A8, recenzia A7 nr. 4): un montaj care nu se poate face se reîncearcă la fiecare 5 s pe ceasul serii, cât seara aduce date (jurnalul spune o dată „… nu s-a putut face încă: …; se reîncearcă.”). Când seara s-a încheiat, sau la 180 s după sfârșitul fazei (din 0.10.0 și cel puțin 90 s în timp real: la x4, pe o mașină încărcată, analiza rămâne în urmă), faza devine `dropped`, cu `reason` „Montajul nu s-a putut face: …”. La fel, un clip care nu iese după 3 încercări de randare face faza `dropped` cu `reason` „Clipul nu a ieșit: …”. Nicio fază nu rămâne „gata” fără clip fără să se vadă de ce;
- o propunere a Redactorului trece validarea doar dacă intervalul are imagine continuă (din arhiva unei surse sau a mai multora, fără gol) și sunetul referinței continuu (0.9.0, recenzia A6 nr. 2).
Fereastra începe cu 6-12 s înaintea vârfului, pe o graniță de secvență (sau pe un început de măsură) și se termină la 1 s după ce curba coboară sub pragul de jos (sala s-a liniștit), cel mult la 25 s după vârf; are lungimile profilului (implicit `label`, 15-35 s; presetul poate cere `"profile": "ugc"`). La marginea înregistrării se scurtează. `kind`: `crowd_roar` (sala), `drop` (căderea basului), `surge` (muzica urcă și rămâne sus), `entry` (0.10.0: intră ceva nou în muzică: atacuri mai dese, sunet mai strălucitor), `marker`. `origin`: `local` (scorul local), `marker` (omul a apăsat „Asta!”: faza e `ready` fără să aștepte sala și nu e lăsată pentru scor), `editor` (o propunere validată a Redactorului). `reason`, `top_text`, `post_text` sunt scrise din șabloane cât nu există apeluri reale (D8); `post_text` se termină cu „Montat automat cu AI.”. Faza poate apărea și dispărea din `ready` doar prin stările de mai sus; interfața o înlocuiește după `id`.

**Profile**: `id` (`label`, `ugc`), `name, rules, style?`.
`rules`: `weights` (ponderile celor cinci părți, suma 100), `ready_min_score` 70, `ready_min_confidence` 0,6, `edit_min_score` 50, `min_len_s, max_len_s, target_len_s, borrowed_shots`. `style` e `null` până la blocul A10. Schimbarea stilului reface doar stratul de text; schimbarea regulilor reface montajul. Fișierele stau în `profiles/`.

**CropKey**: `t, cx, cy, w` (centrul și lățimea decupajului 9:16, normalizate la sursă). Din 0.11.0 (A9) `crop` e o **traiectorie**: chei la 0,2 s acolo unde decupajul se mișcă (o încadrare nemișcată păstrează doar cheile de la capete), desenată ca linii drepte între chei; `w` e același în tot cadrul. Înălțimea decupajului e `w × 16/9 × lățimea/înălțimea sursei` (la `zoom` 1, toată înălțimea).

**Cut** (un cadru din montaj): `source_id, start_t, end_t, angle, beats` (durata în bătăi; fără ritm, în secunde), `borrowed, crop[CropKey], visibility` (0..1, cât de bine se vede subiectul), `reason` (propoziția în română, scrisă din termenul de cost care a decis cadrul), `picture_start_t?` (0.8.0), `offset_s?` (0.8.0).
- `start_t`/`end_t` sunt locul cadrului în clip, pe ceasul serii. Imaginea e sursa la același timp al serii, **cu excepția unui cadru împrumutat** (`borrowed: true`): imaginea lui începe la `picture_start_t` (pe ceasul serii) și ține `end_t − start_t`; sunetul rămâne al clipului.
- `offset_s`: decalajul sursei în clipa în care s-a făcut montajul. Randarea (A8) taie imaginea la timpul sursei `(picture_start_t sau start_t) − offset_s`, ca un clip la comandă, deci un decalaj schimbat mai târziu nu mută montajul.
- **0.11.0 (A9), reîncadrarea pe subiect:** oamenii din imagine se detectează (RT-DETRv2 R18, pe copia mică) la 1 cadru pe secundă pe fiecare sursă, pe fereastra clipului, apoi la 5 cadre pe secundă pe fiecare cadru ales. Subiectul: la prim-plan și plan mediu persoana cea mai mare din zona centrală; la plan larg centrul grupului, dacă grupul încape în decupaj, altfel persoana cea mai vizibilă (un singur subiect pe tot cadrul). Traiectoria: zonă moartă de 4 % din lățime, cel mult 0,25 lățimi pe secundă și 0,8 lățimi pe secundă la pătrat (`config/edit.json`, `reframe`); capul în treimea de sus când decupajul e mai scund decât imaginea; fără subiect peste o secundă, decupajul revine lin spre centru. `crop` ține toată traiectoria (vezi CropKey). Fără detecții (de exemplu modelul lipsă) decupajul rămâne centrat, ca înainte, iar jurnalul spune de ce.
- `visibility` (0.11.0): partea din cadrele detectate ale cadrului în care **capul subiectului e întreg în fereastra 9:16, cu păr și loc deasupra** (fața găsită de YuNet, plus o zecime pe fiecare parte și părul deasupra frunții; o persoană mică dintr-un plan larg, fără față găsită, contează dacă îi încape corpul). O persoană mare fără față (doar păr, o cămașă, o ceafă) și o față cu fruntea tăiată de marginea sursei nu sunt întregi. Un detaliu fără nicio persoană (mâini, instrument) păstrează valoarea după unghi. Regula oamenilor: un cadru care nu poate ține capul întreg nu se arată tăiat. Un cadru sub 0,6, măsurat pe traiectoria lui la 5 cadre pe secundă, e **trimis înapoi la montaj** (până la 3 runde): montajul îl plătește acolo și îl scurtează sau îl înlocuiește.
- **cine cântă** (0.11.0, regula oamenilor): cât AST aude voce (`singing` ≥ 0,07 pe referință), imaginea nu trebuie să fie tot timpul pe cel care cântă, dar nu stă pe cel care nu cântă. Măsura: cât de deschisă e gura fiecărei fețe (pixelii întunecați dintre colțurile gurii), pe fiecare cadru detectat; într-o cameră cu două fețe, cântă cel a cărui gură se deschide clar mai mult cât se aude vocea; o față singură cântă dacă gura ei se deschide în medie peste 0,12. Montajul plătește pe bătaie un cadru apropiat pe o față care nu cântă (`performer.idle` 2,5) și, mai puțin, un cadru în care nu se vede cine cântă (`performer.not_singer` 0,6); la planul larg subiectul e cel care cântă. Motive noi: „aici se vede cine cântă”, „„Camera 3” nu arată pe cine cântă”, „„Camera 4” nu poate ține capul întreg aici”.
- **`virtual`** (0.11.0, implicit `false`) și **`zoom`** (implicit 1): **camera virtuală**, o încadrare mai strânsă a aceluiași cadru (aceeași sursă, același timp; nu mută cadrul în timp și nu inventează imagine), pe o singură persoană. E oferită mereu ca un candidat în montaj, lângă unghiurile reale; costul hotărăște, iar un cadru virtual costă mai mult decât unul real, cu atât mai mult cu cât mărește mai tare sursa. Câștigă când nu există alt unghi real (o singură cameră), când un cadru real ar trece de lungimea maximă sau când subiectul nu se vede bine în cadrele reale. `zoom` = mărirea față de decupajul 9:16 standard; limita vine din `config/edit.json` (`virtual.max_extra_zoom` 1,5, `virtual.max_magnification` 3,5 pixeli de ieșire pe pixel de sursă; prudente, oamenii au spus că mărirea e uneori prea mare), deci la o sursă 720p (standardul e deja 2,67×) `zoom` ≤ 1,31, la 1080p și 2160p ≤ 1,5. Tăieturile spre sau dinspre un cadru virtual cad doar pe începuturi de măsură. Unghiul unui cadru virtual e cu o treaptă mai strâns decât al cadrului real (larg → mediu, mediu → prim-plan); la prim-plan nu se oferă. Doar pe surse care nu sunt montate de regie (camere separate). `reason` spune limpede că e o încadrare mai strânsă a aceluiași cadru și de ce a fost nevoie, de exemplu „vârful, chiar când urcă muzica: planul mediu, o încadrare mai strânsă a aceluiași cadru din „Camera 1” (camera virtuală, ×1,50, mărire 4,0×); o singură cameră: fără ea ar rămâne același cadru”. Celelalte motive: „nicio altă cameră reală nu are imagine bună aici”, „în celelalte camere subiectul nu se vede bine aici”, „altfel cadrul real ar fi ținut peste 8 bătăi”.

- **0.12.0 (A9T), tăieturi line și cine cântă.** Câmpuri noi în `Cut`:
  - `shot` (de la 1): numărul cadrului ținut. Bucățile aceluiași cadru ținut au același `shot`; între ele nu se taie, se mișcă doar camera virtuală. **B: numărați cadrele după `shot`, nu după `cuts`.** Un clip Label de 15–20 s are 2–4 cadre (UGC mai multe); fiecare ține cel puțin două măsuri; tăieturile cad pe începuturi de măsură, de preferință la sfârșitul unei fraze (măsură pară de la începutul clipului); clipul se deschide pe planul larg când există; nu se taie niciodată între două încadrări care seamănă (aceeași cameră, sau aceeași mărime pe aceiași oameni) și niciodată între o cameră și încadrarea ei virtuală (ar fi o tăietură în salt). Fără ritm, sloturile au ~2 s. Regulile și pragurile: `config/edit.json`, secțiunea `calm` (`enabled: false` întoarce montajul pe bătăi din A7);
  - `move` (`push_in` · `pull_out` · `null`): o apropiere sau o depărtare lentă a camerei virtuale în interiorul unui cadru ținut, de cel puțin 2 s, cu pornire și oprire line; **`crop[].w` se schimbă de-a lungul ei** (singurul caz în care `w` nu e constant într-un cadru). Bucata strânsă de după ea are `virtual: true` și `zoom`. Așa capătă varietate o singură cameră: își schimbă încadrarea doar prin mișcări lente;
  - `transition` (`cut` · `dissolve`) și `transition_frames`: cum începe cadrul; pe un pasaj lent (tempoul cel mult `calm.dissolve.max_bpm`, sau fără ritm) o tăietură a noastră e o dizolvare de 8–12 cadre ale ieșirii, centrată pe graniță; altfel tăietură dreaptă. Tăieturile regiei unei transmisii rămân drepte;
  - `widened` și `widened_reason`: **încadrarea lărgită**. Când fața nu poate fi ținută întreagă în fereastra 9:16 și nimic nu poate înlocui cadrul (o transmisie montată, o singură cameră, trei runde de montaj fără reușită), se arată o fereastră mai largă din același cadru (`crop[].w` peste lățimea standard, până la 1, toată înălțimea), lată cât să țină fețele, peste o copie estompată și întunecată a aceluiași cadru care umple imaginea 9:16. Implicit pornită exact pentru aceste cazuri (`config/edit.json`, `widen.enabled`). `widened_reason` spune de ce, în română; `reason` se termină cu „arătat mai larg, peste aceeași imagine estompată”. Recenzia A9 nr. 1: niciun cadru sub pragul de vizibilitate nu se mai salvează așa cum e.
- **0.12.0, regula „fața întreagă”** (înlocuiește „capul întreg” din 0.11.0): o față e întreagă când ambii ochi și fruntea de la sprâncene până la bărbie sunt în fereastră; părul tăiat sus de marginea sursei e un prim-plan normal. Rămâne rău: o față tăiată de o margine laterală sau niciun chip (păr, cămașă, bărbie). La planul larg, o persoană mică întreagă contează și cu capul aplecat peste chitară.
- **0.12.0, cine cântă: Claude privește camerele** (decizia oamenilor de la 16:55, D8 „da”). Înainte de montajul unei faze, o singură cerere către Claude (`claude-opus-5-5`, efort `low`, răspuns în formă fixă): la câteva clipe din fereastra fazei (la ~2 s, cel mult 9), din fiecare cameră un cadru mic și fețele mărite. Răspunsul: interpreții (o literă și o descriere scurtă), cine cântă la fiecare clipă (o literă, „nimeni”, „necunoscut”) și, pe cameră și clipă, ce arată (`singer`, `other_performer`, `both`, `hands_on_instrument`, `nothing_usable`), dacă fața ar fi întreagă într-o fereastră verticală și unde e cel care cântă. Montajul îl citește ca un tabel pe sursă și interval: răspunsul ține pe o frază (o clipă „necunoscut” între două versuri ia cântărețul celei mai apropiate clipe, la cel mult 4,5 s); preferă camera care îl arată pe cel care cântă; subiectul decupajului e cel care cântă, după fața numită; detaliul de mâini pe instrument e un cadru bun și scurt (cel mult două măsuri); o cameră cu „nimic folosibil” nu e oferită (la o transmisie montată, cadrul regiei se lărgește); când nu se știe cine cântă, se preferă o încadrare care îi ține pe amândoi; un prim-plan pe un interpret care nu cântă costă mult. Răspunsul se păstrează cu faza (tabela `vision` a serii): același set de date dă același montaj, iar un montaj refăcut nu mai face o a doua cerere. Jurnalul primește linia de sistem „Claude a privit camerele fazei moment-0002: 44 imagini, 9218 + 1504 tokeni, 0,067 $, 13,1 s; cântă bărbatul cu părul lung… (2 din 8 clipe).”. Costul intră în `Cost` (`spent_usd`, `calls`). Fără cheie, cu `GREFIER_NO_CALLS` (teste, `./smoke`), peste plafon, la depășirea timpului (`vision.timeout_s`), la refuz sau la un răspuns stricat: decide măsura locală din A9, cu o corecție (o gură ascunsă, de microfon sau de o față întoarsă, e „necunoscut”, niciodată „cântă”), și o linie în jurnal; niciodată o eroare.
- **0.12.0, clipul nu începe înaintea muzicii:** dacă prima secundă a clipului e cu peste 12 dB sub nivelul median al clipului, începutul trece la intrarea muzicii (cel mult o măsură înainte de ea; fără bătăi, chiar intrarea), iar lungimea se păstrează mutând sfârșitul (`calm.quiet_db`, `calm.entry_db`).

**Edit** (montajul): `id, moment_id, profile_id, tempo_bpm?` (`null` = fără ritm, se taie pe secunde), `clip_start_t, clip_end_t, audio_source_id, cuts[Cut]`. Cadrele sunt lipite cap la cap și acoperă exact `[clip_start_t, clip_end_t]`. Din 0.8.0 validarea e strictă (recenzia A0, nr. 5): cel puțin un cadru; fiecare cadru ține cel puțin un cadru al ieșirii (1/30 s); vecinii au aceeași graniță (diferență de cel mult 1 ms, deci fără goluri și fără suprapuneri); primul începe la `clip_start_t`, ultimul se termină la `clip_end_t`. Granițele sunt rotunjite la milisecundă o singură dată și împărțite de cadrele vecine; A8 rotunjește granițele cumulate la cadrele ieșirii.

**Montajul în live (0.8.0, A7).** Îl face procesul creierului pentru fiecare fază `ready` (`edit.created`; `GET /api/edits`; în jurnal, linia de sistem „Montajul fazei moment-0002: 8 cadre, 22,4 s, pe 107,1 BPM.”; din 0.11.0 „…, pe 109,7 BPM; 2 din camera virtuală; reîncadrarea 4,8 s.”). `id` e `edit-<nnnn>`. Sunetul e al sursei de referință (`audio_source_id`). Reguli:
- clipul începe pe începutul de măsură de la începutul fazei sau dinaintea lui (cauza intră) și se termină pe primul început de măsură de după sfârșitul fazei, cel mult cât lungimea cea mai mare a profilului. La marginea înregistrării clipul e mai scurt. O porțiune fără imagine bună (cadru negru, cartonaș, gol de captură) scurtează clipul în jurul vârfului;
- tăieturile cad pe bătăi, tempoul adus în 80–160 BPM; cadrele țin de preferință 2–8 bătăi. Fără ritm (porțiune `no_rhythm`, vorbă), sloturile au o secundă de la începutul clipului, iar o tăietură aflată la cel mult 0,5 s de o graniță de secvență se mută pe ea; `tempo_bpm` e `null`;
- 0.10.0: „după vârf, publicul” e o preferință doar când printre candidații clipului există un cadru de public; fără el, după vârf vine de preferință scena în plan larg. Motivele cadrelor numesc sala doar când reacția ei e în scorul fazei. O singură cameră dă un singur cadru, cu motivul „… o singură cameră, fără alt unghi: rămâne același cadru”. Clipul stă în porțiunea continuă a sunetului de referință care ține vârful (recenzia A7 nr. 1); o fază după sfârșitul acestui sunet nu se montează („Montajul nu s-a putut face: sunetul serii nu acoperă vârful fazei…”);
- la o transmisie montată (`angle` `broadcast`/`unknown`, fără `continuous`) montajul urmează regia: cadrele se despart și la tăieturile regiei („transmisia: regia trece pe plan larg la 2:21”), iar nicio tăietură proprie nu cade la mai puțin de 0,5 s de una a regiei. Din 0.11.0 (recenzia A7, nr. 5) un cadru se desparte la **fiecare** tăietură a regiei din interiorul lui, iar o porțiune fără bătăi dintr-un clip cu ritm primește sloturi de o secundă, deci fiecare cadru stă într-o singură secvență a regiei;
- cadrele împrumutate (doar dacă profilul are `borrowed_shots`, adică UGC): secvențe de public, larg sau aerian, niciodată prim-plan, din afara clipului, cu mijlocul la cel mult 90 s de vârf, fiecare o singură dată, cu 0,5 s de margine față de tăieturile regiei; după un împrumut montajul se întoarce la imaginea din aceeași clipă;
- alegerea: programare dinamică pe sloturi, cu ponderile din `config/edit.json`. Același set de date dă mereu același montaj.
- o seară nouă golește și montajele. Punctul de intrare, în afara serverului: `python -m engine.edit show` (montajele din `GREFIER_DATA`) și `python -m engine.edit make <moment_id>`.

**Clip**: `id, moment_id?, edit_id?` (amândouă `null` la un clip la comandă; opționale din 0.3.0), `source_id?, start_t?, end_t?` (noi în 0.3.0: la un clip la comandă, sursa și intervalul pe ceasul serii), `profile_id, style_id` (`plain` până la A10), `files {clean?, final?, poster?}, status, rights, texts {top_text, post_text, name_band}, duration_s, width` 1080, `height` 1920, `timings_s` (de ex. `cut`, `verify`, `reframe`, `text`, `total`, `latency`), `created_at`.
**Clipul unei faze (0.9.0, A8).** Îl face procesul de randare (`processes` → `render`) din fiecare montaj nou, singur, fără apăsare: `moment_id`, `edit_id`, `start_t`/`end_t` = capetele clipului (`clip_start_t`/`clip_end_t` ale montajului; `source_id` e `null`), `profile_id` al montajului, `files` cu `clean` (fără text; schimbarea stilului din A10 pornește de la el), `final` (cu text) și `poster` (cadrul de la vârf). Starea la intrare: `ready` („gata”) dacă faza are scorul ≥ `ready_min_score` (70) și încrederea ≥ `ready_min_confidence` (0,6) ale profilului, altfel `review` („de văzut”). `rights` e cea mai strictă etichetă dintre sursele folosite (imagine și sunet). `texts.top_text`/`post_text` vin din fază. `timings_s`: `cut` (tăiere și encodarea ambelor fișiere), `verify`, `total` (secunde reale), din 0.11.0 `reframe` (secunde reale: detecția oamenilor și traiectoriile, făcute de creier la montaj; nu intră în `total`) și `latency`: secunde **pe ceasul serii** de la sfârșitul fazei (`end_t`) până la intrarea în coadă; mediana lor e `figures.median_clip_latency_s`. Un singur clip se randează o dată (la comandă sau dintr-o fază); cele „gata” înaintea celor „de văzut”. Jurnalul primește linia de sistem „Clipul fazei moment-0002 e în coadă (gata): clip-0004, 22,367 s, 4 cadre, randat în 5,83 s, la 33,61 s după sfârșitul fazei.”. Fișierul: cadrele montajului lipite într-o singură trecere, fiecare tăiat la `(picture_start_t sau start_t) − offset_s` în timpul sursei; granițele cadrelor sunt rotunjite la cadrele ieșirii față de începutul clipului (cumulat), deci durata e exact `round((clip_end_t − clip_start_t) · 30)` cadre; sunetul vine din `audio_source_id` pe tot clipul, cu intrare și ieșire de 80 ms; verificarea cere în plus un sunet fără goluri (nicio porțiune de 0,1 s sub −80 dBFS).

Un clip apare în coadă (în `clips`) doar după ce fișierul a trecut verificarea, deci cu starea `ready` sau mai departe; cât se randează, starea se vede în procesul `render` (`ProcessStatus.message` = „clip-0003 în lucru”). Un clip la comandă are în `files` doar `final` și `poster`; clipul unei faze are și `clean` (0.9.0).
Căile din `files` sunt URL-uri relative la server (`/media/clips/<id>/final.mp4`). În modul exemplu fișierele nu există încă; interfața arată posterul lipsă ca loc gol.

## 4. Datele pentru interfață

- **Beats**: `source_id, window {start_t, end_t}, tempo_bpm?, beats[t], downbeats[t], no_rhythm[{start_t, end_t}]`.
  În live (0.6.0) le face procesul de sunet pe sursa de referință (sunetul serii): `window` e porțiunea analizată până acum, `beats` toate bătăile păstrate (pe ceasul serii, cu decalajul de acum), `downbeats` cele care încep o măsură (sunt și în `beats`), `tempo_bpm` tempoul ultimei porțiuni cu ritm, `no_rhythm` porțiunile fără ritm (fără muzică), în care nu există bătăi: montajul taie acolo pe secunde și pe granițe de secvență. Bătăile vin cu ~7,5 s întârziere (fiecare fereastră de 30 s, calculată la 15 s, păstrează bătăile până la 7,5 s înainte de capătul ei).
- **Signals**: `series[SignalSeries]`, fiecare cu `name, unit, t0, dt, values[], source_id?` (`source_id` nou în 0.5.0: seria unei surse; `null` = a serii întregi); valoarea i e la `t0 + i·dt`. Nume folosite: `loudness` (LUFS), `crowd`, `potential` (curba de potențial, 0..1) și, din 0.5.0, semnalele video ale fiecărei surse, la 4 valori pe secundă (`dt` = 0,25): `motion` (diferența dintre cadre consecutive împărțită la mediana secvenței; 1 = mișcarea obișnuită a secvenței), `light` (luminozitatea medie, 0..1), `flash` (saltul de luminozitate al unui cadru față de secunda dinainte, 0..1; fulger, stroboscop), `warm` (partea din imagine cu roșu-portocaliu-galben saturat, 0..1: flăcări, torțe). Banda de jos a imaginii (12 %) și regiunile de evitat ale sursei nu intră în calcul. Pot apărea și alte nume.
  Din 0.6.0, semnalele sunetului, pe sursa de referință (`source_id` = ea): la 10 valori pe secundă (`dt` = 0,1) `level` (dBFS pe 0,1 s), `flux` (fluxul spectral), `bass` (20–150 Hz), `mid` (150–2000 Hz), `high` (2–8 kHz), în dB; la o valoare pe secundă (`dt` = 1, valoarea de la t descrie cele 5 s dinainte) probabilitățile AST `music`, `speech`, `cheer` (urale, aplauze, mulțime), `singing`, apoi `crowd` (indicele sălii, 0..1), `level_1s` (nivelul pe secundă, dBFS) și abaterile față de nivelul obișnuit al celor 90 s dinainte, calculat doar din trecut: `crowd_dev`, `level_dev`, `bass_dev` (în abateri; 0 cât timp nu există 20 s de trecut). `potential` (curba de potențial viral, 0..1, `dt` = 0,5) e a serii întregi: `source_id` = `null`, deja pe ceasul serii; ponderile sunt în `config/potential.json`. Din 0.10.0 (A8U), tot la o valoare pe secundă, schimbările muzicii (cele 4 s care se termină la t față de cele 8 s dinainte): `rise_db` (nivelul, dB), `onset_ratio` (fluxul spectral: atacuri mai dese), `bright_db` (banda înaltă față de nivel, dB), `above_usual_db` (nivelul celor 4 s față de nivelul obișnuit al celor 90 s dinainte; 0 cât nu există trecut). Curba are acum și părțile `rise`, `onset`, `bright` (din acestea) și `stage_motion` (mișcarea pe scenă), cu ponderile în `config/potential.json`.
- **Chat**: `requests[{id, text, clip_id?, moment_id?, created_at}]`, `replies[{request_id, text, action, clip_id?, status, created_at}]`; `action` ∈ `recut, restyle, retext, new_moment, none`, `status` ∈ `working, done, failed`.
- **Cost**: `mode, spent_usd, spent_last_hour_usd, cap_total_usd` (60), `cap_hour_usd` (6), `calls`.
  În live (0.7.0): `mode` e modul Redactorului: `recorded` (implicit: răspunsuri înregistrate în `~/hackstage-date/redactor/`; unul lipsă îl face scorul local), `local` (doar scorul local) sau `live` (apeluri reale, doar cu decizia D8 „da” și cheia în mediu). `calls` numără doar apelurile reale; `spent_*` vin din ele. Când un plafon e atins, modul trece pe `local` și jurnalul primește o linie de sistem.
- **ProcessStatus**: `name, state, pid?, heartbeat_at?, lag_s?, message`.
- **Figures** (cifrele serii): `sources, shots, journal_lines, moments, clips_ready, clips_review, clips_approved, journal_lag_s?, median_clip_latency_s?, median_render_s?`.
- **ShowClock**: `mode` (`example` sau `live`), `now_t, speed, started_at`, din 0.12.0 `name?`: **numele serii**, `name` din presetul serii (de exemplu „Before You Accuse Me: trei camere separate (larg, prim-plan, mobilă) și mixul”); `null` cât nu a pornit nicio seară. Vine în `hello`, în `GET /api/clock` și în fiecare eveniment `clock`, deci o seară nouă îl schimbă singură.

**State** (tot ce îi trebuie interfeței): `contract_version, clock, sources, segments, shots, journal, moments, edits, clips, profiles, beats, signals, chat, cost, processes, figures`, din 0.12.0 `uploads` (planificat, vezi secțiunea 10; în live e o listă goală până la A12).

## 5. HTTP

Serverul copiei A ascultă pe `http://127.0.0.1:8701` (portul e în `STATE-A.md`; se schimbă cu `GREFIER_PORT`). CORS e deschis pentru dezvoltare.

| Cerere | Răspuns |
|---|---|
| `GET /api/health` | `{ok, mode, contract_version, now_t}` |
| `GET /api/state` | `State` întreg |
| `GET /api/<nume>` | o singură parte din `State`: `sources, segments, shots, journal, moments, edits, clips, profiles, beats, signals, chat, cost, processes, figures, clock` |
| `GET /api/segments?track=proxy&source_id=cam1` | segmentele, filtrate opțional după pistă și sursă (mod live) |
| `GET /api/state?track=archive` | ca mai sus, cu segmentele unei singure piste (mod live; fără filtru vin toate trei) |
| `GET /media/sources/<id>/proxy.m3u8` | lista HLS (tip EVENT) a copiei mici, făcută din index; primește `#EXT-X-ENDLIST` când sursa s-a terminat. Chrome o redă direct în `<video>` (verificat în A1); hls.js merge și el |
| `GET /media/sources/<id>/<track>/<fișier>` | un segment (`video/mp2t` sau `audio/wav`) |
| `GET /api/clips` | coada de clipuri (`Clip[]`), în ordinea în care au intrat (mod live) |
| `POST /api/clips` cu `{source_id?, start_t?, end_t?, length_s?}` | clip la comandă (0.3.0). Implicit: prima sursă cu imagine și ultimele 20 de secunde din arhiva ei; doar `end_t` → `[end_t − length_s, end_t]`. Răspunde imediat `202 {clip_id, source_id, start_t, end_t, status: "rendering"}`; clipul vine apoi ca `clip.created` cu starea `ready`. Erori: `422 invalid_request` (interval în afara arhivei, gol, sub 1 s sau peste 120 s, sursă necunoscută), `409 render_busy` (se randează deja un clip, la comandă sau al unei faze (0.9.0); un singur clip în lucru) |
| `POST /api/clips/<id>/approve`, `POST /api/clips/<id>/reject` | aprobare, respingere (0.3.0); răspunde cu `Clip` și trimite `clip.updated`. `404 not_found`, `409 invalid_state` (clip `sent`) |
| `GET /media/shots/<id>.jpg` | miniatura unei secvențe încheiate (0.5.0, mod live) |
| `GET /api/edits` | montajele (`Edit[]`), în ordinea în care s-au făcut (0.8.0, mod live) |
| `POST /api/markers` cu `{t?, note?}` | „Asta!” (0.7.0, mod live; îl cheamă interfața și pagina de telefon). `t` pe ceasul serii, implicit acum; `note` text scurt, opțional. Răspunde imediat `202 {marker_id, t}`; faza vine apoi ca `moment.created` cu `origin: "marker"` (măsurat: sub o secundă). Un marcaj care cade într-o fază existentă o face `marker` (`moment.updated`). Erori: `422 invalid_request` (`t` nu e număr, e negativ sau e în viitor), `409 invalid_state` (nu rulează nicio seară) |
| `GET /media/clips/<id>/final.mp4`, `.../poster.jpg` | clipul (1080 × 1920, 30 c/s, H.264 + AAC, pornire rapidă; merge direct în `<video src>`, cu cereri pe bucăți) și posterul |

**Modul live** (`GREFIER_MODE=live ./run`): serverul citește seara din baza SQLite din `GREFIER_DATA` (implicit `data/evening/`) și nu ține stare proprie; oprit și repornit, nu pierde nimic. În 0.2.0 vin din captură `sources`, `segments`, `journal` (linii `system`: sursă refuzată, căzută, încheiată), `clock`, `processes`; din 0.4.0 `processes` are și `analysis` (procesul de sincronizare: „sincronizare pe sunet: 2 din 3 surse prinse”), iar sursele poartă decalajul, încrederea și starea calculate din sunet; din 0.3.0 vin și `clips` (coada), procesul `render` și cifrele `clips_ready`, `clips_review`, `clips_approved`, `median_render_s`; din 0.5.0 vin și `shots` (cu secvența curentă a fiecărei surse, `open: true`), `signals` (semnalele video, câte o serie pe nume și pe sursă, pe ceasul serii cu decalajul de acum), liniile de jurnal `scene` (unghi nou, salt de mișcare, salt de lumină; cel mult una la 2 s pe tip și sursă) și cifra `shots` (secvențele încheiate); procesul `analysis` acoperă și secvențele („…; secvențe: 31”); din 0.6.0 vin și `beats` (sursa de referință), semnalele sunetului și curba `potential` în `signals`, liniile de jurnal `sound`, `music`, `speech` (cu `source_t`), iar `analysis` acoperă și sunetul („…; sunet: 108,5 BPM”); celelalte părți sunt liste goale până la blocurile lor. La pornire, serverul în mod live verifică ffmpeg-full (filtrul `subtitles`, encoderul `h264_videotoolbox`) și se oprește cu un mesaj dacă lipsesc. Captura o pornește `python -m engine.capture start presets/<preset>.json` (vezi `STATE-A.md`); ea pornește și procesul de sincronizare și, din 0.5.0, procesul de secvențe, iar din 0.6.0 procesul de sunet.

**O seară nouă** (0.4.0) pornește doar într-un dosar de date Grefier (marcat cu `.grefier-data` sau care conține doar fișierele aplicației) și niciodată în dosarul filmărilor (`~/hackstage-date/`). Șterge doar copiile capturii (`sources/`), golește tabelele pe loc (serverul pornit rămâne legat de aceeași bază) și mută clipurile serii trecute, cu rândurile lor din coadă (`clips.json`), în `previous/<începutul serii>/`. Numerele clipurilor continuă (după `clip-0007` vine `clip-0008`).

Din 0.7.0 vin în live și `moments` (procesul creierului, pornit de captură; `GREFIER_BRAIN=0` îl lasă deoparte), `cost`, cifra `moments` (fazele care nu sunt `dropped`) și procesul `brain` în `processes` („faze: 2 (1 gata, 0 în așteptare); Redactor: răspunsuri înregistrate, 6 răspunsuri”). Semnalele video vin cu ~0,5 s mai târziu decât cadrele: mișcarea se împarte la mediana secvenței căreia îi aparține, deci se scrie după ce granițele până la ea sunt hotărâte (recenzia A4, nr. 4). O bucată de copie mică ce nu se poate decoda e încercată de trei ori, apoi e sărită, cu o linie de sistem în jurnal.

Comenzile (aprobare, respingere, „Asta!”, chat, schimbare de stil) se adaugă în blocurile care le implementează și intră atunci în acest tabel. Clipul la comandă, aprobarea și respingerea există din 0.3.0, doar în modul live; în modul exemplu nu există (`405` pe `POST /api/clips`, `404` pe aprobare și respingere).

## 6. WebSocket

`ws://127.0.0.1:8701/ws`. Fiecare mesaj e un **Event**: `{type, seq, t, data}`. `seq` crește de la 0 pe fiecare conexiune; `t` e ceasul serii la emitere.

Primul mesaj e mereu `hello`, cu `data` = `State` întreg. Starea din `hello` și punctul de unde pleacă schimbările vin din aceeași citire a bazei, deci nimic nu se pierde între ele (0.4.0). Când pornește o seară nouă, serverul trimite din nou `hello` pe aceeași conexiune; interfața își reface starea din el. Apoi vin schimbările:

| `type` | `data` |
|---|---|
| `clock` | ShowClock |
| `source.updated` | Source (înlocuiește sursa cu același `id`) |
| `segment.added` | Segment |
| `shot.added` | Shot (o secvență nouă, de obicei cea curentă, cu `open: true`) |
| `shot.updated` | Shot (0.5.0; înlocuiește după `id`: secvența curentă a crescut, s-a încheiat sau s-a mutat cu decalajul sursei) |
| `journal.appended` | JournalLine |
| `moment.created`, `moment.updated` | Moment (înlocuiește după `id`) |
| `edit.created` | Edit (în live din 0.8.0: un montaj nou; faza lui vine și ca `moment.updated` cu `edited`) |
| `clip.created`, `clip.updated` | Clip (înlocuiește după `id`) |
| `beats.updated` | Beats (înlocuiește după `source_id`; în live din 0.6.0, la fiecare porțiune nouă, cu toate bătăile sursei) |
| `signals.appended` | Signals (în exemplu: seriile întregi; în live: doar valorile noi, o serie pe nume și pe sursă, cu `t0` propriu; se lipesc la seria cu același `name` și `source_id`, la poziția `(t0 − t0_serie) / dt`) |
| `chat.reply` | ChatReply |
| `cost.updated` | Cost |
| `process.updated` | ProcessStatus (înlocuiește după `name`) |
| `figures.updated` | Figures |
| `error` | ErrorBody |

În modul live, după `hello` vin `source.updated`, `segment.added`, `shot.added`/`shot.updated`, `signals.appended`, `beats.updated` (0.6.0), `journal.appended`, `moment.created`/`moment.updated` și `cost.updated` (0.7.0), `edit.created` (0.8.0), `clip.created`, `clip.updated`, `process.updated`, pe măsură ce apar în bază, în această ordine la fiecare citire. **Un `source.updated` cu alt `offset_s` decât cel ținut de interfață mută `start_t`/`end_t` ale tuturor segmentelor acelei surse cu diferența dintre cele două valori; serverul nu retrimite segmentele.** Segmentele care vin după el au deja timpii noi (0.4.0). Secvențele sursei se mută și ele, dar pe acestea serverul le retrimite ca `shot.updated` (0.5.0). Seriile de semnale ale sursei (`source_id`) se mută la fel ca segmentele: `t0` crește cu diferența (0.5.0). La fel liniile de jurnal cu `source_t` ale sursei: `t` crește cu diferența (0.6.0). Bătăile se retrimit la următorul `beats.updated`; până atunci le mutați și pe ele cu diferența, dacă sursa lor e cea schimbată (referința nu își schimbă decalajul). Serverul se uită la 0,5 s (un clip creat și aprobat în aceeași jumătate de secundă vine o dată, ca `clip.created` cu starea de acum) și trimite `clock` la fiecare 0,5 s. Un clip la comandă mai scrie o linie `system` în jurnal: gata (cu timpul de randare) sau de ce nu a ieșit.

În modul exemplu `hello` poartă starea serii la secunda 0 (fără ce aduc evenimentele), apoi serverul redă `fixtures/events.json` cu o pauză de 0,5 s între evenimente (`GREFIER_REPLAY_INTERVAL_S`), apoi ține conexiunea deschisă. Aplicate peste `hello`, evenimentele dau exact starea din `GET /api/state`, o singură dată (test în `engine/tests/test_fixtures.py`). La reconectare, interfața primește din nou `hello` și își reface starea din el.

## 7. Erorile

Orice eroare HTTP are corpul `{"error": {"code", "message", "details"}}`. `code` e în engleză (`not_found`, `invalid_request`, `http_405`…), `message` e în română și se poate arăta direct. Pe WebSocket, aceeași formă vine ca `data` într-un eveniment `error`.

## 8. Exemplele

`fixtures/` conține o seară de 3 minute pe ceasul serii (0..180 s): 3 surse (una cu decalaj +1,37 s, una de transmisie care încă își caută sincronizarea și are banda promoțională și logo de evitat), 5 segmente, 12 secvențe, 40 de linii de jurnal, 2 faze (un drop la 92 s, montat, și un cor la 141 s, în așteptare), un montaj cu 8 cadre pe 128 BPM, 3 clipuri (gata, de văzut, se randează), plus bătăi, semnale, chat, cost, procese, cifre, ceas și `events.json` pentru reluarea pe WebSocket. Profilurile sunt în `profiles/`.

Se refac cu `.venv/bin/python -m tools.make_fixtures`. Nu se editează de mână: se schimbă generatorul.

## 9. Fișierul de adevăr (0.5.0)

Foaia pe care un om notează tăieturile unei transmisii montate și unghiul fiecărei secvențe, ca fișier JSON. Îl citește `tools/measure_shots.py` (cifrele din fișa A4) și testul scurt; blocul B3 transformă foaia oamenilor în acest fișier. Stă în `~/hackstage-date/`, lângă filmare, cu numele `<filmare>.adevar.json`. Nu intră în git.

```json
{
  "format": "grefier-truth/1",
  "video": "proba-3min.mp4",
  "duration_s": 180.0,
  "made_by": "Ana, foaia din 12 dec",
  "note": "text liber",
  "shots": [
    {"start_s": 0.0, "angle": "wide"},
    {"start_s": 6.006, "angle": "closeup", "source": "cam3", "note": "solistul"},
    {"start_s": 176.51, "angle": "other"}
  ]
}
```

- `format` e exact `grefier-truth/1`. `video`: calea filmării, relativă la `~/hackstage-date/` sau absolută.
- Timpii sunt în secunde de la începutul fișierului video (nu pe ceasul serii), cu punct zecimal; precizia unui cadru e de ajuns.
- `shots` e lista secvențelor în ordine; fiecare se termină unde începe următoarea, ultima la `duration_s`. Tăieturile sunt `start_s` ale tuturor secvențelor în afară de prima. Prima secvență începe la 0.
- `angle` e unul din cele cinci din fișa A4: `wide` (Larg), `closeup` (Apropiat), `crowd` (Public), `aerial` (Aerian), `other` (altceva: cadru negru, grafică, cartonaș). Un `medium` scris de om se numără ca `closeup`.
- `source` (camera, dacă se știe), `note`, `made_by` sunt opționale. Alte chei sunt permise și ignorate, de exemplu fereastra fazei pentru C2.
- O tranziție lentă (fade) se notează la mijlocul ei.
- Din 0.6.0 (fișa A5), opționale, tot în secunde de la începutul fișierului:
  - `tempo_bpm`: tempoul numărat de om (bătăi pe minut, de exemplu `108.5`);
  - `crowd_peaks`: vârfurile sălii notate de om, `[{"t_s": 132.4, "note": "urale la refren"}]`;
  - `no_music`: porțiuni fără muzică (vorbă, pauză), `[{"start_s": 60.0, "end_s": 85.0}]`.
  Le citește `tools/measure_audio.py` (cifrele din fișa A5): `.venv/bin/python -m tools.measure_audio <probă> <adevăr>`.
- Din 0.7.0 (fișa A6, testul scurt C2), opțional: `moments`: ferestrele în care omul a notat o fază, `[{"start_s": 128.0, "end_s": 150.0, "note": "refrenul, sala sare"}]`, în secunde de la începutul fișierului. Testul scurt cere cel puțin o fază în fiecare fereastră; cât lipsește câmpul, cere o singură fază „gata” pe un vârf de sală construit (132-140 s). Le citește `tools/measure_moments.py`: `.venv/bin/python -m tools.measure_moments <probă> <adevăr>`. **B3: foaia oamenilor are nevoie de o coloană pentru fazele notate (început, sfârșit, notă).**

## 10. Unghi adăugat și filmare trimisă de pe telefon (0.12.0, planificat, motorul vine în A12)

**Planificat, motorul vine în A12.** Formele de mai jos sunt fixate acum, ca B să poată face dialogul „Adaugă un unghi” (spațiul Montaj) și butonul „Trimite o filmare” (pagina de telefon) înaintea motorului. Până la A12 rutele nu există (`404`), iar `State.uploads` e gol în live. Exemplele: `fixtures/uploads.json` (câte unul din fiecare capăt: adăugat, aliniat, aceeași imagine, refuzat, în încărcare) și `fixtures/upload_events.json` (evenimentele a două încărcări, în ordine; serverul exemplu **nu** le redă pe `/ws`, iar `uploads` apare în `hello` și în `GET /api/uploads` al modului exemplu).

Același drum pentru amândouă: un fișier video ales de om (de pe calculator sau filmat cu telefonul) e primit, verificat, aliniat pe sunetul serii (ca `python -m engine.sync align`, A3), comparat cu imaginea surselor existente (CLIP pe cadrele aliniate) și, dacă e o imagine nouă, devine o sursă nouă (`Source`, `source.updated`) care intră printre candidații montajului fără să fie mutată în timp. Singura diferență e `origin`.

**Upload** (`id` = `upload-<nnnn>`): `origin` (`desktop` „Adaugă un unghi” · `phone` „Trimite o filmare”), `file_name`, `name` (numele arătat), `angle` (implicit `unknown`), `rights`, `bytes_total?`, `bytes_received`, `status`, `duration_s?`, `start_t?`, `end_t?` (unde cade pe ceasul serii), `offset_s?` (`timpul serii = timpul fișierului + offset_s`, ca la o sursă), `confidence?` (aceeași scară ca `Source.sync_confidence`; găsit de la 2,5), `same_as_source_id?`, `similarity?` (0..1, CLIP pe cadrele aliniate), `source_id?` (sursa în care a devenit, la `added`), `message` (în română, se arată direct), `created_at`.

| `Upload.status` | Text în interfață | Ce înseamnă |
|---|---|---|
| `uploading` | se încarcă | vine fișierul; progresul în `upload.progress` |
| `checking` | se verifică | primit; codec, sunet, număr de cadre (ca la A1) |
| `aligning` | se aliniază | sunetul lui se caută în arhiva serii |
| `aligned` | aliniat | găsit: `start_t`, `end_t`, `offset_s`, `confidence`; urmează comparația imaginii |
| `same_picture` | aceeași imagine | aceeași filmare ca `same_as_source_id` (`similarity` ≥ 0,9); nu intră ca unghi nou |
| `refused` | refuzat | nu se poate folosi; motivul în `message` (fără sunet, nu se potrivește cu sunetul serii, nu e video, prea mare) |
| `added` | adăugat | a devenit sursa `source_id`; montajele de după îl pot folosi |

Rutele (planificate):

| Cerere | Răspuns |
|---|---|
| `POST /api/uploads` cu JSON `{origin, file_name, bytes_total, name?, angle?, rights?}` | `201 {upload_id, put_url, max_bytes}` (`UploadAccepted`) și `upload.created`. `rights` e cerut de pe calculator; telefonul trimite `own`. Erori: `409 invalid_state` („Nu rulează nicio seară.”), `413 too_large` (peste `max_bytes`, 4 GB), `422 invalid_request` |
| `PUT /api/uploads/<id>/file`, corpul = octeții fișierului (`application/octet-stream`) | după ultimul octet: `202 Upload` cu starea `checking`. Cât vine corpul, serverul trimite `upload.progress` pe `/ws` cel mult de 4 ori pe secundă (vede și calculatorul încărcarea de pe telefon). `404 not_found`, `409 invalid_state` (deja primit), `413 too_large` |
| `GET /api/uploads` | `Upload[]`, în ordinea în care au venit |

Evenimentele pe `/ws` (planificate; toate, în afară de progres, poartă `Upload` întreg, care înlocuiește după `id`):

| `type` | `data` | Când |
|---|---|---|
| `upload.created` | Upload (`uploading`, `bytes_received` 0) | după `POST /api/uploads` |
| `upload.progress` | `{upload_id, bytes_received, bytes_total}` (`UploadProgress`) | cât vine fișierul |
| `upload.updated` | Upload | orice altă schimbare: `checking`, `aligning`, `added` |
| `upload.aligned` | Upload (`aligned`, cu `offset_s`, `confidence`, `start_t`, `end_t`) | alinierea a fost găsită |
| `upload.same_picture` | Upload (`same_picture`, cu `same_as_source_id`, `similarity`) | e aceeași imagine ca o sursă existentă |
| `upload.refused` | Upload (`refused`, motivul în `message`) | nu se poate folosi |

Un upload `added` aduce și un `source.updated` cu sursa nouă (`input_kind` `file`, `continuous: true`, `offset_s` = cel găsit, `sync_state` `locked`).
