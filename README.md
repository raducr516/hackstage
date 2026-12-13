# Greffier: clipuri făcute de aplicație

Patru clipuri verticale (1080 × 1920) scoase de Greffier pe 13 decembrie 2026, între 08:31 și 08:36, cu codul de la eticheta [`final`](https://github.com/raducr516/hackstage/tree/final). Nimeni nu le-a atins după randare. Tăieturile, reîncadrarea, banda cu numele și verdictul judecătorului sunt ale aplicației.

Codul și documentele sunt pe ramura [`main`](https://github.com/raducr516/hackstage). Ramura aceasta ține doar clipurile.

| Fișier | Din ce e făcut | Durată |
|---|---|---|
| [`1-festival-seara-lunga-15s.mp4`](1-festival-seara-lunga-15s.mp4) | seară de festival: Swae Lee la Nibiru, Beach, Please! Party | 15,0 s |
| [`2-festival-seara-lunga-16s.mp4`](2-festival-seara-lunga-16s.mp4) | aceeași seară | 15,9 s |
| [`3-festival-seara-lunga-18s.mp4`](3-festival-seara-lunga-18s.mp4) | aceeași seară | 17,8 s |
| [`4-studio-demo-18s.mp4`](4-studio-demo-18s.mp4) | seara de demo: patru camere de studio și mixul de la pupitru | 17,6 s |

Dacă GitHub nu redă un clip în pagină, apasă „View raw” ca să îl descarci.

## Cum au fost făcute

Clipurile 1–3 vin dintr-o singură rulare, la viteză reală. Aplicația a primit ca live două filmări ale artistului, una după alta (76 și 48 de secunde), plus filmări cu publicul și din dronă, folosite ca imagini de umplutură peste sunetul filmării principale. Primul clip a intrat în coadă la 105 secunde de la pornire, cât seara încă mergea. Celelalte două au urmat în mai puțin de un minut și jumătate.

Clipul 4 e cel din demo-ul de studio pornit cu `./demo`. A intrat în coadă la 134 de secunde de la pornire.

La toate patru, Claude Opus 5.5 a văzut câteva cadre mici din clip și a dat verdictul „bun”.

## De ce lipsesc filmările originale

Filmările din care sunt făcute clipurile nu sunt în depozit, din două motive:

- **Mărimea.** Sunt fișiere video brute. Cele de festival de pe laptopul de lucru au împreună 24 GB (40 de fișiere, 4K sau mai mari), iar setul de studio are 1,2 GB.
- **Drepturile.** Nu știam dacă avem voie să le facem publice. Filmările de festival le-am primit de la organizator pentru concurs. Cele de studio vin dintr-un pachet de filmări de test pe care îl folosim cu eticheta „cu acord scris”.

Clipurile de festival poartă pe imagine eticheta „folosit doar la HACKSTAGE”. Le-am pus aici ca juriul să vadă ce scoate aplicația. Stau pe o ramură separată ca să poată fi șterse după concurs, odată cu materialul de la organizator (art. 9 din regulament), fără să schimbe istoricul din `main`.

## Cum faci clipuri din filmările tale

Pașii sunt în [`docs/filmari-de-test.md`](https://github.com/raducr516/hackstage/blob/main/docs/filmari-de-test.md), secțiunea 5. Cheia Claude nu vine cu depozitul. Fără o cheie proprie, aplicația merge doar pe măsurătorile ei locale și clipurile ies mai slabe decât acestea.
