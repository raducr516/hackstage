# Cifrele serii (A13)

Toate valorile de mai jos sunt scoase de `python -m tools.figures --data <dosar>` din baza serii respective, exact cum le-a tipărit unealta. Fiecare tabel spune din ce rulare vine. **Proba lungă de 60 de minute nu a rulat încă**: o pornește coordonatorul pe copia stabilă (`./run presets/proba-lunga.json`), iar tabelul ei se adaugă aici, primul, la fel.

Cum se citesc:
- „pe oră” = pe oră de ceas al serii (la viteza 1 e ora reală); costul pe oră e pe oră reală.
- latența = secunde pe ceasul serii de la sfârșitul fazei până la clipul în coadă (`timings_s.latency`).
- timpul de lucru pe clip = media lui `timings_s.total` (tăierea, verificarea, textul, ultimul cuvânt) pentru clipurile fazelor terminate în primele, respectiv ultimele 10 minute; „ultimele” apar doar după 20 de minute.
- segmentele lipsă = indicii lipsă între primul și ultimul segment indexat, pe fiecare sursă și pistă; secundele pierdute = golurile dintre segmentele arhivei.
- prima trecere a listei = până la ora la care lista de redare începe a doua oară.
- Comparația cu publicul: **lipsește**. Harta „cele mai reluate momente” nu a venit cu nicio filmare, deci nu se poate număra câte vârfuri ale ei cad într-o fază găsită.

## Repetiția: 10 minute din proba lungă la viteza 1, fără apeluri (`data/a13-x1`)

__REHEARSAL__

## Lista de redare la viteza 8, fără apeluri, două schimbări de înregistrare (`data/a13-x8`)

La viteza 8 analiza imaginii nu ține pasul cu patru camere și sare la prezent; latența e mare pe ceasul serii (de 8 ori mai mică în timp real). Mixul se citește doar cu ~1,9× la x8, deci înregistrările durează pe ceas mai mult decât piesele. Oprită cu Ctrl-C în a treia înregistrare.

| Cifra | Valoarea |
|---|---|
| Seara | Proba lungă: patru camere și mixul, apoi trei camere și mixul, reluate până trec 62 de minute (pornită 2026-12-12T23:11:23+02:00, viteza ×8) |
| Durata (ceasul serii / ceas real) | 2219,1 s / 277,4 s |
| Clipuri ale fazelor | 4 |
| Clipuri pe oră, toată proba | 6,5 |
| Clipuri pe oră, prima trecere a listei | 7,7 (4 clipuri în 1868,6 s) |
| Latența până la coadă, mediana | 407,1 s |
| Latența până la coadă, percentila 90 | 536,9 s |
| Secunde de captură pierdute | 0,00 s |
| Segmente lipsă | 0 |
| Timpul de lucru pe clip, primele 10 minute | 4,06 s |
| Timpul de lucru pe clip, ultimele 10 minute | — |
| Costul Claude în seară | 0,0000 $ |
| Costul Claude pe oră (ceas real) | 0,0000 $ |
| Costul Claude pe clip | 0,0000 $ |
| Reporniri, pe proces | audio 0, brain 0, capture 0, render 0, server 0, shots 0, sync 0 |
| Comparația cu publicul | lipsește: harta „cele mai reluate momente” nu a venit cu filmările |

## Proba de 3 minute la viteza 1, fără apeluri, cu fiecare proces omorât o dată (`data/a13-probe`)

Latența unicului clip include repornirea creierului și a randării în timpul fazei; nu e o cifră de seară obișnuită.

| Cifra | Valoarea |
|---|---|
| Seara | Proba montată provizorie (BYAM, patru camere montate) (pornită 2026-12-12T23:06:37+02:00, viteza ×1) |
| Durata (ceasul serii / ceas real) | 179,9 s / 179,9 s |
| Clipuri ale fazelor | 1 |
| Clipuri pe oră, toată proba | 20,0 |
| Clipuri pe oră, prima trecere a listei | 20,0 (1 clipuri în 179,9 s) |
| Latența până la coadă, mediana | 100,4 s |
| Latența până la coadă, percentila 90 | 100,4 s |
| Secunde de captură pierdute | 0,00 s |
| Segmente lipsă | 0 |
| Timpul de lucru pe clip, primele 10 minute | 5,43 s |
| Timpul de lucru pe clip, ultimele 10 minute | — |
| Costul Claude în seară | 0,0000 $ |
| Costul Claude pe oră (ceas real) | 0,0000 $ |
| Costul Claude pe clip | 0,0000 $ |
| Reporniri, pe proces | audio 1, brain 1, capture 1, render 1, server 1, shots 1, sync 1 |
| Comparația cu publicul | lipsește: harta „cele mai reluate momente” nu a venit cu filmările |
