# Auto-director: stadiu și plan pentru HACKSTAGE

Ultima actualizare: 9 decembrie 2026.

## Pe scurt

O singură cameră fixă 4K filmează toată scena. Sistemul ascultă muzica, află ce instrument o duce în fiecare moment, leagă instrumentul de muzicianul care cântă la el, iar o cameră virtuală decupează, urmărește și taie pe ritm. Rezultatul: clipuri verticale pentru TikTok și Instagram, fără operator și fără montajist.

**Acest repo e prototipul de test (cercetare).** Regulamentul HACKSTAGE (art. 5.2) interzice folosirea în concurs a codului scris înainte. În ziua concursului pornim dintr-un dosar gol. De aici luăm doar ideea, planul, schițele și ce am învățat.

## Ce e făcut

| Parte | Unde | Stare |
|---|---|---|
| Pipeline complet: sunet pe instrumente (Demucs), ritm (beat_this), secțiuni, detectare și urmărire oameni, identități stabile, cine cântă la ce, regie pe reguli, cameră virtuală, randare 1080×1920 | `src/autodirector/` | merge cap-coadă, ~2,2× timp real pe un Mac M5 |
| Teste | `tests/` | 32 trec |
| Pagină care arată deciziile regizorului (clip vertical + scena + „de ce acest cadru”) | `viewer/` | merge local, port 8900 |
| Rezultate pe 2 piese din același concert (filmare CC0) | `out/*/` (doar JSON-urile; videourile nu sunt în repo) | 38 și 19 cadre |
| Produsul, în fapte | `PRODUCT.md` | |
| Aspectul vizual ales pentru simulări | `DESIGN.md`, imagini în `design/assets/` | |
| Regulamentul concursului, copie din 6 dec. | `docs/hackstage-rules-2026-12-06.txt` | |

Rularea: vezi `README.md` (în engleză). Filmarea de test (`data/`), modelele (`models/`) și videourile rezultate nu sunt în repo, fiind prea mari. Filmarea e de pe https://archive.org/details/sounds-like-dolores-2023-08-03 (William Woodruff, CC0).

Cheia API nu e în repo (`.env` e ignorat). Pipeline-ul nu mai cheamă API-ul implicit (`--hosted off`).

## Ce am învățat din teste

- **Merge:** tăieturi pe ritm, solista în strofă, chitaristul când duce muzica, planul larg când sistemul nu e sigur.
- **Modelul de imagine găzduit (Claude)** a nimerit corect toți muzicienii pe ambele piese (~0,09 USD pe piesă). Fără el, regulile locale confundau solista cu basistul.
- **Limite rămase:**
  - toboșarul ascuns după solistă nu poate fi încadrat;
  - oamenii care trec prin fața camerei ajung în cadru;
  - prim-planurile sunt mărite de ~2,2× și ies moi;
  - planul larg în vertical are benzi;
  - detectarea secțiunilor e slabă;
  - totul e reglat pe o singură trupă.
- **Tăietura la fill-ul de tobe** cade pe prima lovitură, nu cu o clipă înainte. Asta e de construit.

## Reguli HACKSTAGE care ne leagă

Sursa: https://hackstage.ai/rules. Varianta în română prevalează.

- **Date:** construcția e pe 12 dec., 10:00–22:00; sala e închisă noaptea; predarea e pe 13 dec., 10:00–11:00; demo-ul live între 11:00 și 13:00.
- **Prezentarea:** 4 minute plus 3 minute de întrebări. Jurații trec pe la mese în timpul lucrului și aleg cel mult 11 echipe.
- **Notare:** impact 30%, funcționalitate 25%, originalitate 20%, aplicabilitate 15%, prezentare 10%.
- **Art. 5.2:** tot codul se scrie la eveniment. Bibliotecile open-source sunt permise. Descrierea proiectului listează bibliotecile, datele și uneltele AI folosite și ce parte e făcută cu AI.
- **Art. 9.1:** fără muzică, imagini sau nume de artiști ori de terți fără permisiune. Nici filmări de pe YouTube, nici filmarea noastră de test (piesele sunt coveruri). Filmarea pentru demo trebuie să vină de la organizator, de la o trupă cu acord scris sau să fie făcută de noi.
- **Art. 9.5:** fără date personale ale unor oameni reali trimise în unelte AI. Recunoașterea vizuală rămâne pe laptop, iar modelul găzduit primește doar text.
- **Art. 9.2:** conținutul făcut sau modificat cu AI se marchează ca atare.
- **Art. 8.4:** organizatorul are 12 luni o opțiune exclusivă de a cumpăra proiectul cu 1.000 € brut. Ideile nu sunt confidențiale (art. 8.3).
- **Art. 4.6:** echipamentele în afară de laptop (cameră, trepied) se declară la confirmare.
- **Pagina principală** are și tema „Jackpot”: videouri făcute automat pentru TikTok și Instagram, pentru artiști și piesele lor. Se potrivește cu proiectul.

## Ce construim la concurs (direcția propusă, încă neaprobată final)

1. **Claude regizor:** primește „partitura” piesei (secțiuni, cine duce muzica, fill-uri, solo-uri), ca text, și scrie lista de cadre, fiecare cu motivul ei.
2. **Chat cu regizorul:** extragerea clasică se face singură, iar în chat ceri pe ce să se axeze („mai mult chitaristul”, „doar solo-ul”, „stil punk”). Videoul nou apare în câteva secunde, pentru că se rescrie doar lista de cadre, nu analiza. Regizorul refuză cinstit ce nu se poate arăta.
3. **Tăieturi anticipate:** lucrăm după concert, deci știm viitorul și tăiem cu o clipă înainte de fill sau solo.
4. **Kitul serii:** piese, câte 3 momente bune, fancam pe fiecare membru, text de postare.
5. **Scorul „vezi ce auzi”:** cât la sută din timp e pe ecran cel care duce muzica. Nu e măsurat încă.

Pe 12 ore, orientativ:

| Ora | Ce |
|---|---|
| 10:00–14:00 | pregătire și nucleul: din filmare, clip vertical |
| 14:00–16:00 | pagina cu previzualizare instant |
| 16:00–18:30 | Claude regizor și chatul |
| 18:30–20:30 | fancam, momente bune, text de postare |
| 20:30–22:00 | rulare cap-coadă și video de rezervă |

## Întrebări deschise pentru organizator

1. Dau filmări live cu cameră fixă sau piese ale artiștilor lor?
2. Se poate lucra între 22:00 și 09:00, în afara locației?
3. Putem veni cu biblioteci și modele open-source deja descărcate?
4. „Jackpot” are premiu separat?

## Simulări și demo online

Paginile de mai jos sunt private pe contul de Claude al proprietarului repo-ului. Le vezi doar dacă ți le partajează:

- simulările de design (Regia, Kitul serii, telefonul artistului, idei de cadru): https://claude.ai/artifact/DaTfsQvJF6BvUaZxpjMJtF
- demo-ul cu cele două piese procesate: https://claude.ai/artifact/XSfuvCE6crs4PJXGeYwRKU
