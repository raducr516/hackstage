# Constatări amânate

Se iau la A14, sau mai devreme dacă blocul care atinge codul respectiv le poate închide fără timp în plus.

| De unde | Fișierul | Ce e | De luat la |
|---|---|---|---|
| A0, nr. 4 | `tools/make_fixtures.py:97` | `src-close` are acoperire de la secunda 0 a serii, deși decalajul ei e +1,37 s; acoperirea începe de fapt la 1,37 s | odată cu reparația 1 din A0, dacă e o linie; altfel A14 |
| A0, nr. 5 | `engine/core/contract.py:316–323` | validarea montajului primește o listă goală de cadre și goluri sau suprapuneri de 50 ms, adică mai mult de un cadru la 30 fps | A7 |
| A1, nr. 2 | `engine/capture/evening.py:150–170` | două surse cu același identificator pornesc două ffmpeg care scriu aceleași segmente, iar unul rămâne neurmărit; presetul trebuie refuzat înainte de pornire | A12, când presetele au mai multe surse reale, sau A14 |
| A1, nr. 5 | `engine/tests/test_capture_live.py:145–164` | testul măsoară acoperirea după cel puțin 31 s, nu la 30 s, iar la repornire compară doar numărul de segmente, deci segmente noi pot ascunde unele pierdute | A13 |
| A2, nr. 5 | `engine/render/clip.py:120` | rotunjirea numărului de cadre pe fiecare interval dă 897 de cadre în loc de 900 la exemplul cu 8 cadre și 30 s, deci ultimele tăieturi ajung cu trei cadre înaintea sunetului; se rotunjesc granițele cumulate față de începutul clipului | A8, obligatoriu |
| A3, nr. 3 | `engine/capture/evening.py:314–336` | o seară nouă pornită în timp ce se randează un clip îi mută dosarul temporar și îi șterge intrările; clipul acceptat se poate pierde sau poate ajunge în coada serii noi; pornirea așteaptă randarea în curs | A13, obligatoriu înainte de repetițiile de demo |
| A5, nr. 5 | `tools/measure_audio.py:154–157`, `engine/tests/test_audio.py:86–94` | verificarea celor 6 secunde până la linia de jurnal măsoară doar prelucrarea bucății și o întârziere presupusă, nu timpul real scurs la redare ×1, deci trece și când analiza a rămas în urmă | A13 |
| A6, nr. 4 | `engine/shots/live.py:127–141` | când lipsește un segment din copia mică, fiecare reîncercare aruncă primul segment din lot, deci se pot pierde până la șapte secunde bune de secvențe; se izolează segmentul stricat și se sare doar el | A13 |
| A6, nr. 5 | `tools/measure_moments.py:93–117`, `tools/smoke_c1.py:218` | odată ce există notele oamenilor, verificarea C2 trece și cu o fază expirată care abia atinge fereastra notată, fără nicio fază „gata”, iar condițiile de 3 s înaintea vârfului și de sfârșit după reacție dispar | la sosirea probei reale, cel târziu A13 |
| A7, nr. 2 | `engine/edit/data.py:99–115` | creierul și linia de comandă pot lua același identificator de montaj, iar `INSERT OR REPLACE` șterge în tăcere primul montaj; identificatorul se alocă în tranzacția de scriere, cu `INSERT` | A11, obligatoriu: re-tăierile din chat fac montaje în paralel cu creierul |
| A8, nr. 3 | `engine/server/live.py:360–376` | dacă nu se poate deschide `render.log` sau nu pornește procesul de randare la comandă, locul de randare rămâne ocupat de server și blochează toate randările; locul se eliberează la orice pornire eșuată | A13 |
| A8, nr. 5 | `tools/measure_render.py:179–193` | verificarea celor 40 ms în cadrele apropiate trece în tăcere când corelația are încredere sub 8 sau cadrul e sub o secundă, chiar dacă niciun cadru apropiat n-a fost măsurat; rezultatul trebuie să fie „neconcludent”, nu „trecut” | A12 |
