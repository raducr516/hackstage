# Constatări amânate

Se iau la A14, sau mai devreme dacă blocul care atinge codul respectiv le poate închide fără timp în plus.

| De unde | Fișierul | Ce e | De luat la |
|---|---|---|---|
| A0, nr. 4 | `tools/make_fixtures.py:97` | `src-close` are acoperire de la secunda 0 a serii, deși decalajul ei e +1,37 s; acoperirea începe de fapt la 1,37 s | odată cu reparația 1 din A0, dacă e o linie; altfel A14 |
| A0, nr. 5 | `engine/core/contract.py:316–323` | validarea montajului primește o listă goală de cadre și goluri sau suprapuneri de 50 ms, adică mai mult de un cadru la 30 fps | A7 |
