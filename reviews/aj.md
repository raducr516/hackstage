# Recenzie AJ (Codex, gpt-6.3-astra, high)

Diferența recenzată: `aw...aj` (ramura `work-v`). Rulată la 19:10 pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/render/live.py:365–385 — If ffmpeg fails during the redo or while restoring the first render, the saved `-r` edit becomes a fresh queue job, bypassing comparison and potentially generating `-r-r`. Preserve the verified original until selection succeeds and persist the attempt state across retries and restarts.

2. engine/judge/compare.py:45–59 — An eight-second face shot replaced by four seconds of face and four seconds of hands passes the safeguard because one complete face anywhere in the original interval suffices. Require face coverage in every replacement cut overlapping the protected interval.

3. engine/judge/compare.py:53–62 — A partially checked redo with one detected defect can beat an original with two because `judge.py:267` returns `redo` even when `unchecked_cuts` is nonempty, counting unseen cuts as defect-free. Reject comparisons with incomplete coverage or failed sound checks.

4. engine/edit/plan.py:896–901 and engine/edit/data.py:203,295–296 — A rejected camera remains selectable elsewhere for a finite penalty, and normal widening can already have put the blurred strip on the opening before `force.discard(0)` runs. Enforce both prohibitions on the finished replacement plan and retain the original if no compliant plan exists.

5. engine/render/live.py:303–305 — A better redo that removes two serious defects but retains only `hands_long` still enters `review`, despite that defect being excluded from `review_defects`. Apply `first_status(v, cfg)` to the accepted redo too, preserving the normal score and confidence thresholds.

## Triere

| Nr. | Clasa | Când se rezolvă |
|---|---|---|
| 1 | repară | la începutul blocului de unire (work-v în work-a), împreună cu reparația AW nr. 1 făcută de A10 în același loc: dacă ffmpeg pică în timpul refacerii sau la readucerea primei randări, montajul `-r` salvat devine o lucrare nouă în coadă, ocolește comparația și poate da `-r-r` |
| 2 | repară | la începutul blocului de unire: un prim-plan de 8 s înlocuit cu 4 s de față și 4 s de mâini trece de „nu strică”, fiindcă ajunge o față întreagă oriunde în intervalul vechi; fiecare tăietură nouă care acoperă intervalul protejat trebuie să aibă față |
| 3 | repară | la începutul blocului de unire: o refacere verificată doar parțial, cu un defect găsit, poate bate originalul cu două, fiindcă tăieturile nevăzute sunt numărate ca fără defect; comparațiile cu acoperire incompletă se resping |
| 4 | notează | `reviews/backlog.md`, cu țintă A14 |
| 5 | notează | `reviews/backlog.md`, cu țintă A14 |
