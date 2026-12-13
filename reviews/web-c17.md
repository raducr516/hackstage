# Recenzii Codex: reparațiile din interfață dinaintea înghețului (C17)

13 decembrie, 06:30–07:15. Interfața (`web/`) nu mai primise nimic de la 01:15, iar motorul ajunsese la contractul 0.20.0. Cu acordul lui Cristi, coordonatorul părții A a reparat în `web/src` ce se vedea greșit pe ecranul de demo. Codex a citit de două ori, doar în citire: întâi interfața de pe `main` față de contractul de acum, apoi modificările.

## Prima recenzie: interfața de pe `main` (`c16`) față de contractul 0.20.0

```text
1. web/src/pages/perete/Perete.tsx:184–193, web/src/pages/perete/ClipPreviewModal.tsx:465, web/src/pages/montaj/Program.tsx:367, web/src/pages/Phone.tsx:399–407 — Rehearsal backups appear under “Rezultate live” and are described as manually requested clips, even before the first live result exists. Fix by checking Clip.rehearsal first, showing “de la repetiție” across the wall, queue and phone, and excluding backups from evening totals.

2. web/src/components/TopBar.tsx:157–165 — When internet access fails, the projector shows only “răspunsuri înregistrate”, indistinguishable from intentionally recorded mode. Fix by prioritizing cost.offline and displaying “fără internet · răspunsuri de la repetiție” with offline_reason as the tooltip.

3. web/src/pages/montaj/MomentsPanel.tsx:79–91 — The moment details repeat Program’s fixed-maxima bug, so a valid UGC score can appear as 32/25 and an unmeasured audience as 0/15. Fix both the denominator and bar width using moment.score_max, retaining defaults only when absent and labeling zero maxima as unmeasured.

4. web/src/pages/montaj/Sources.tsx:228–242,260–272 — During playlist playback, ended cameras from earlier recordings accumulate alongside current cameras, pushing live feeds off screen and distorting the synchronization count. Fix by filtering the displayed monitors and counts to the active or most recent playlist recording while retaining historical sources in state.

5. web/src/pages/montaj/Sources.tsx:74–90,132–141, web/src/pages/montaj/WhyTable.tsx:122–125 — Festival filler footage permanently displays “caută”, and its cuts display “împrumutat” with a fabricated evening time derived from the filler file’s position. Fix by recognizing Source.fill, displaying “umplutură” and recorded_at where available, and excluding filler from synchronization expectations.

6. web/src/pages/montaj/WhyTable.tsx:58, web/src/pages/montaj/timeline/Timeline.tsx:565 — A single uninterrupted shot containing several virtual-camera movements is counted as several shots in both panels. Fix by counting distinct Cut.shot values instead of edit.cuts.length, with a fallback for older edits.

7. web/src/store/state.ts:189–192, web/src/pages/montaj/timeline/model.ts:148–151 — Removing a camera makes its monitor disappear but leaves its shots and thumbnails visible on the timeline until reconnection. Fix source.removed by filtering sources, segments and shots by the removed source_id while preserving completed clips and edits.

8. web/src/store/state.ts:216–223, web/src/pages/Phone.tsx:580–599,772–783 — A chat request sent from another connected device never appears on the phone, although its working and final replies appear without the original question. Fix by handling chat.request and upserting the request into state.chat.requests by id.
```

Clasele:

| Nr. | Ce spune | Clasa |
|---|---|---|
| 1 | clipurile de rezervă apar sub „Rezultate live” și sunt descrise ca tăiate la cerere | reparat: eticheta „de la repetiție” în coada din Montaj, în Program, pe perete, în Livrare și pe telefon; peretele spune câte clipuri sunt de la repetiție. Contoarele peretelui le numără în continuare, ca să se potrivească cu cartonașele afișate |
| 2 | fără internet se vede doar „răspunsuri înregistrate” | reparat: „fără internet” lângă cost, cu `offline_reason` la trecerea mouse-ului. Eticheta e scurtă pentru că fără internet seara poate merge și pe decizia locală, nu doar pe răspunsurile de la repetiție; motivul o spune |
| 3 | cartonașul fazei folosește aceleași maxime fixe ca Program | reparat în ambele: maximele vin din `Moment.score_max`; o parte cu maximul 0 arată „–” |
| 4 | camerele înregistrărilor terminate se adună în panoul „Surse” | reparat: panoul arată sursele ultimei înregistrări (`p<k>-…`) și sursele adăugate în timpul serii |
| 5 | filmarea de umplutură arată „caută”, iar tăieturile ei „împrumutat” cu o oră inventată | reparat: „umplutură” pe sursă și pe tăietură, fără decalaj și fără raport; nu intră în numărătoarea surselor prinse. `recorded_at` nu e arătat |
| 6 | cadrele se numără după bucăți, nu după cadrul ținut | reparat: numărătoarea după `Cut.shot`, cu numărul tăieturilor pentru montajele fără `shot` |
| 7 | o cameră scoasă își lasă secvențele pe cronologie | reparat: `source.removed` scoate și segmentele și secvențele sursei (secțiunea 10 a contractului) |
| 8 | cererea de chat trimisă de pe alt ecran nu apare | reparat: `chat.request` intră în stare |

## A doua recenzie: modificările

```text
1. web/src/pages/Livrare.tsx:544 — Approved rehearsal clips appear in “Kitul serii” without the rehearsal label, making them indistinguishable from tonight’s clips at delivery. Add the rehearsal badge to each applicable kit item.

2. web/src/pages/montaj/timeline/model.ts:154–174 — Selecting a rehearsal clip in clip mode produces a zero-length timeline with the current evening’s shots and BPM. Show a rehearsal-specific empty state when the clip has no original timeline data.

3. web/src/pages/montaj/Program.tsx:358 and web/src/pages/montaj/MomentsPanel.tsx:92 — Fractional maxima are rounded to integers, so the contract’s UGC maxima of 37.5/31.25/18.75/0/12.5 display as 38/31/19/–/13, totaling 101. Preserve up to two decimal places when displaying maxima.

4. web/src/pages/perete/Perete.tsx:195 — The example fixture contains an approved rehearsal clip, but the wall header hides its rehearsal count because isLive is false. Render the count whenever rehearsalCount is positive.

5. web/src/pages/Setari.tsx:150–152 — A rehearsal clip without a judge verdict, including repetitie-01, is described as “Clip tăiat la cerere”. Check clip.rehearsal before the moment_id fallback.

6. web/src/pages/montaj/WhyTable.tsx:126–130 — Removing a fill source makes its existing cuts revert to “împrumutat” with a fabricated evening timestamp because isFill can no longer find the source. Preserve fill provenance for existing edits when processing source.removed.
```

Clasele:

| Nr. | Ce spune | Clasa |
|---|---|---|
| 1 | clipurile de rezervă aprobate apar în kit fără etichetă | reparat |
| 2 | cronologia pe „Clipul” pentru un clip de rezervă are lungimea zero | reparat: pentru un clip de la repetiție cronologia rămâne pe seară |
| 3 | maximele cu zecimale se rotunjesc la întregi (suma poate da 101) | acceptat: părțile scorului sunt arătate și ele ca întregi; zecimalele ar încărca rândul pe proiector |
| 4 | în modul exemplu peretele nu spune câte clipuri sunt de la repetiție | reparat |
| 5 | în Setări, un clip de rezervă fără verdict apare ca „tăiat la cerere” | reparat |
| 6 | după scoaterea unei surse de umplutură, tăieturile ei din clipurile vechi apar ca „împrumutat” | pe lista de mai jos: se întâmplă doar când cineva scoate o sursă de umplutură și apoi deschide un clip vechi al ei |

## După recenzii

Două reparații găsite din capturi, după `c17`, necitite de Codex:

- pagina „Subtitrări” arăta titlul de două ori până la apăsarea pe redare (afișul clipului are textele arse în imagine); acum arată primul cadru al clipului curat;
- previzualizarea de pe perete are și ea eticheta „de la repetiție” lângă stare.

## Rămas deschis în interfață

- Tăieturile unei surse de umplutură scoase din seară apar ca „împrumutat” în „De ce așa”.
- Interfața nu arată încă sunetul serii și adăugarea unei intrări de sunet, „imagine corectată” pe sursă și ora filmării unei surse (`recorded_at`).
