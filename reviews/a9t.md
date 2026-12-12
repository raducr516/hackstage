# Recenzie A9T (Codex, gpt-6.3-astra, high)

Diferența recenzată: `a9...a9t`. Rulată la 17:29 pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/edit/vision.py:360–373 — Starting another evening in the same data directory reuses the previous evening’s answers for recurring IDs such as moment-0001 and carries forward its spending because engine/capture/evening.py:440–443 never clears vision. Clear the table during reset or scope both answers and spending by evening ID.

2. engine/edit/vision.py:371–396, 424–436 — The automatic planner and a concurrent manual re-edit can both pass the cache and cap checks, make two paid requests, then overwrite one another’s answer and cost, leaving one charge uncounted. Atomically claim each moment and reserve budget before calling, then record every attempt separately.

3. engine/edit/vision.py:348–354, 403–407 — A malformed response containing a valid camera and instant but missing shows passes validation, gets cached and raises KeyError in the planner, while malformed responses that raise during validation lose their reported usage. Validate the complete response before caching, record usage on every failure and fall back locally.

4. engine/render/edit.py:180–203, 289–294 — When only one camera lacks the extra frames for a dissolve, the other retains five extra frames and the fallback concatenates them, shifting subsequent video by 167 ms against audio and truncating the ending. Resolve each transition jointly and recompute both adjacent spans when either side cannot dissolve.

5. engine/edit/plan.py:656–657, 891–898 — A close-up of a non-performing person receives only a cost penalty, so the planner can hold it indefinitely, and even its two-bar minimum lasts 4.36 seconds at 110 BPM. Enforce the three-second limit in elapsed seconds during candidate selection and test it with an alternative camera available.

## Triere

| Nr. | Clasa | Când se rezolvă |
|---|---|---|
| 1 | repară | trimisă blocului AW în timpul lui, prima: o seară nouă în același dosar de date refolosește răspunsurile lui Claude ale serii vechi pentru aceleași ID-uri de fază, deci poate pune în imagine omul greșit, și duce mai departe cheltuiala |
| 3 | repară | trimisă blocului AW: un răspuns incomplet trece de validare, e păstrat și dă `KeyError` în planificator; răspunsurile respinse își pierd consumul raportat |
| 2 | repară | trimisă blocului AW, ține de registrul unic pe care îl face oricum: montajul automat și o re-tăiere pornită de om pot face amândouă cererea plătită, iar una dintre cheltuieli rămâne nenumărată |
| 4 | notează | `reviews/backlog.md`, cu țintă A14; până atunci dizolvarea se oprește din configurație (cerut blocului AW, o linie) |
| 5 | notează | `reviews/backlog.md`, cu țintă A14, obligatoriu: e regula oamenilor |
