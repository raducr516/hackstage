# Recenzie AW (Codex, gpt-6.3-astra, high)

Diferența recenzată: `a9t...aw`. Rulată la 18:06 pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/render/live.py:301–309 — If the second render fails or the renderer restarts after saving `edit-0001-r`, the retry calls `check_first` again and can create `edit-0001-r-r`, repeating indefinitely. Persist the attempt and first verdict with the replacement edit, and always resume it through `check_second`.

2. engine/core/claude.py:93–97, engine/tests/conftest.py:57–59 — With `--noconftest`, D8 and a valid key, ordinary renderer tests can make paid calls without `--real-calls`, while explicitly authorized paid tests use a temporary ledger that bypasses the project's accumulated spend. Require explicit pytest authorization at the client boundary and use the project ledger for every real request.

3. engine/render/live.py:239, engine/edit/vision.py:408–416 — If the original camera request timed out or returned malformed data, a judge-triggered redo makes another synchronous camera request while holding the only render slot, adding up to 40 seconds of network waiting plus frame extraction. Make redo planning use only the stored camera answer or the local fallback.

4. engine/edit/plan.py:829–830, engine/edit/data.py:166–167 — Both checks exempt borrowed cuts, so a rejected UGC insert can be selected again unchanged and reported as replaced. Include the borrowed picture interval in the prohibition and verify every rejected cut against the replacement plan.

5. engine/judge/backend.py:117–127, engine/edit/vision.py:303–321 — The judge converts missing booleans to false and malformed strings to true, while vision accepts missing instants and incomplete camera coverage, allowing invalid answers to determine and persist verdicts or edits. Validate exact field types, unique indices and complete coverage of the submitted frames before accepting either answer, retaining the charge on rejection.

## Triere

| Nr. | Clasa | Când se rezolvă |
|---|---|---|
| 1 | repară | trimisă blocului A10 în timpul lui, prima: după o repornire a randării sau o a doua randare picată, refacerea poate porni din nou și din nou (`edit-0001-r-r`), fiecare cu cereri plătite; încercarea și primul verdict se păstrează cu montajul refăcut |
| 3 | repară | trimisă blocului A10: refacerea cerută de judecător poate face încă o cerere de privit camerele cât ține singurul loc de randare, până la 40 s; refacerea folosește doar răspunsul păstrat sau măsura locală |
| 5 | repară | la începutul blocului A11: răspunsurile lui Claude se validează exact (tipuri, indici unici, toate cadrele trimise acoperite) înainte să hotărască un verdict sau un montaj; costul rămâne numărat și la respingere |
| 4 | notează | `reviews/backlog.md`, cu țintă A11 (re-tăierile): o inserție împrumutată respinsă poate fi aleasă din nou neschimbată și raportată ca înlocuită |
| 2 | notează | `reviews/backlog.md`, cu țintă A13: cu `--noconftest`, D8 și cheie validă, testele obișnuite ale randării pot face cereri plătite; testele plătite autorizate folosesc un registru temporar care ocolește cheltuiala proiectului |
