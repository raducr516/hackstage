# Cifrele serii (A13)

Toate valorile de mai jos sunt scoase de `python -m tools.figures --data <dosar>` din baza serii respective, exact cum le-a tipărit unealta. Fiecare tabel spune din ce rulare vine. **Proba lungă de 60 de minute nu a rulat încă**: o pornește coordonatorul pe copia stabilă (`./run presets/proba-lunga.json`), iar tabelul ei se adaugă aici, primul, la fel.

Cum se citesc:
- „pe oră” = pe oră de ceas al serii (la viteza 1 e ora reală); costul pe oră e pe oră reală.
- latența = secunde pe ceasul serii de la sfârșitul fazei până la clipul în coadă (`timings_s.latency`).
- timpul de lucru pe clip = media lui `timings_s.total` (tăierea, verificarea, textul, ultimul cuvânt) pentru clipurile fazelor terminate în primele, respectiv ultimele 10 minute; „ultimele” apar doar după 20 de minute.
- segmentele lipsă = indicii lipsă între primul și ultimul segment indexat, pe fiecare sursă și pistă; secundele pierdute = golurile dintre segmentele arhivei.
- prima trecere a listei = până la ora la care lista de redare începe a doua oară.
- Comparația cu publicul: **lipsește**. Harta „cele mai reluate momente” nu a venit cu nicio filmare, deci nu se poate număra câte vârfuri ale ei cad într-o fază găsită.

## Proba lungă: 65,9 minute la viteza 1, cu apelurile la Claude pornite (`data/proba-lunga`, copia stabilă, eticheta `c11`)

Pornită la 00:00 și încheiată la 01:06 (13 decembrie), fără nicio intervenție. Cele două piese cinestudy, una după alta, de nouă ori. Tabelul e scos după încheierea serii.

| Cifra | Valoarea |
|---|---|
| Seara | Proba lungă: patru camere și mixul, apoi trei camere și mixul, reluate până trec 62 de minute (pornită 2026-12-13T00:00:23+02:00, viteza ×1) |
| Durata (ceasul serii / ceas real) | 3955,0 s / 3955,0 s |
| Clipuri ale fazelor | 45 |
| Clipuri pe oră, toată proba | 41,0 |
| Clipuri pe oră, prima trecere a listei | 41,1 (5 clipuri în 438,0 s) |
| Latența până la coadă, mediana | 61,5 s |
| Latența până la coadă, percentila 90 | 76,5 s |
| Secunde de captură pierdute | 0,00 s |
| Segmente lipsă | 0 |
| Timpul de lucru pe clip, primele 10 minute | 8,21 s |
| Timpul de lucru pe clip, ultimele 10 minute | 7,83 s |
| Costul Claude în seară | 9,8473 $ |
| Costul Claude pe oră (ceas real) | 8,9634 $ |
| Costul Claude pe clip | 0,2188 $ |
| Reporniri, pe proces | audio 0, brain 0, capture 0, render 0, server 0, shots 0, sync 0 |
| Comparația cu publicul | lipsește: harta „cele mai reluate momente” nu a venit cu filmările |

Verdictul lui Claude pe cele 45 de clipuri: 36 „bun” din prima, 6 „bun” după o refacere, 3 rămase „de refăcut” și intrate în coadă „de văzut”. Toate cererile de refacere au același motiv: clipul primului moment al piesei a doua începe cu clacheta în cadru. Costul pe folosințe: privitul camerelor 8,95 $, ultimul cuvânt 0,66 $, textul de sus 0,23 $. Timpul de lucru pe clip nu a crescut între primele și ultimele 10 minute (8,21 s și 7,83 s; limita din plan: +50 %).

## Repetiția: 10 minute din proba lungă la viteza 1, fără apeluri (`data/a13-x1`)

| Cifra | Valoarea |
|---|---|
| Seara | Proba lungă: patru camere și mixul, apoi trei camere și mixul, reluate până trec 62 de minute (pornită 2026-12-12T23:16:11+02:00, viteza ×1) |
| Durata (ceasul serii / ceas real) | 615,3 s / 615,3 s |
| Clipuri ale fazelor | 7 |
| Clipuri pe oră, toată proba | 41,0 |
| Clipuri pe oră, prima trecere a listei | 41,0 (5 clipuri în 438,6 s) |
| Latența până la coadă, mediana | 32,4 s |
| Latența până la coadă, percentila 90 | 42,7 s |
| Secunde de captură pierdute | 0,00 s |
| Segmente lipsă | 0 |
| Timpul de lucru pe clip, primele 10 minute | 7,78 s |
| Timpul de lucru pe clip, ultimele 10 minute | — |
| Costul Claude în seară | 0,0000 $ |
| Costul Claude pe oră (ceas real) | 0,0000 $ |
| Costul Claude pe clip | 0,0000 $ |
| Reporniri, pe proces | audio 0, brain 0, capture 0, render 0, server 0, shots 0, sync 0 |
| Comparația cu publicul | lipsește: harta „cele mai reluate momente” nu a venit cu filmările |

Două schimbări de înregistrare (la 241,8 s și 438,6 s), clipuri din toate trei părțile, nicio săritură la prezent, nicio repornire.

## Lista de redare la viteza 8, fără apeluri, două schimbări de înregistrare (`data/a13-x8`)

La viteza 8 analiza imaginii nu ține pasul cu patru camere și sare la prezent; latența e mare pe ceasul serii (de 8 ori mai mică în timp real). Mixul se citește doar cu ~1,9× la x8, deci înregistrările durează pe ceas mai mult decât piesele. Oprită cu Ctrl-C în a treia înregistrare. Rulată înainte ca pragul saltului să fie socotit în secunde reale (acum 15 s reale, adică 120 s de ceas la x8), deci analiza imaginii sărea mai des decât ar sări acum.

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

## Proba de 3 minute la viteza 1, fără apeluri, cu fiecare proces omorât o dată și analiza oprită 20 s (`data/a13-final`)

Codul final al blocului. Fiecare proces (indexarea, sincronizarea, imaginea, sunetul, creierul, randarea, serverul) omorât o dată cu `kill -9`, apoi analiza imaginii și a sunetului oprite 20 s cu `kill -STOP` (amândouă au sărit la prezent, golul 72,0–90,0 s).

| Cifra | Valoarea |
|---|---|
| Seara | Proba montată provizorie (BYAM, patru camere montate) (pornită 2026-12-12T23:52:07+02:00, viteza ×1) |
| Durata (ceasul serii / ceas real) | 180,0 s / 180,0 s |
| Clipuri ale fazelor | 2 |
| Clipuri pe oră, toată proba | 40,0 |
| Clipuri pe oră, prima trecere a listei | 40,0 (2 clipuri în 180,0 s) |
| Latența până la coadă, mediana | 25,1 s |
| Latența până la coadă, percentila 90 | 26,5 s |
| Secunde de captură pierdute | 0,00 s |
| Segmente lipsă | 0 |
| Timpul de lucru pe clip, primele 10 minute | 3,45 s |
| Timpul de lucru pe clip, ultimele 10 minute | — |
| Costul Claude în seară | 0,0000 $ |
| Costul Claude pe oră (ceas real) | 0,0000 $ |
| Costul Claude pe clip | 0,0000 $ |
| Reporniri, pe proces | audio 1, brain 1, capture 1, render 1, server 1, shots 1, sync 1 |
| Comparația cu publicul | lipsește: harta „cele mai reluate momente” nu a venit cu filmările |
