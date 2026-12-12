# Recenzie AM (Codex, gpt-6.3-astra, high)

Diferența recenzată: `a10...am`. Prima rulare, la 19:42, s-a oprit la limita de folosire a contului Codex; rulată din nou la 19:52, după ce limita a fost resetată, pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/render/live.py:369 — If the second comparison rejects a worse redo but writing its judgement event or journal entry fails, safe() swallows the exception and queues the redo unchecked. Let second-check exceptions propagate to _second() so it restores the first render.

2. engine/render/live.py:467 — Restarting with GREFFIER_JUDGE=0 ignores the persisted redo record, even when the first render was already chosen, and queues the replacement without comparison. Always resume recorded redos and restore the first render when judging is disabled.

3. engine/render/edit.py:595 — If store.add_clip() fails, rollback moves the verified files back without kept.json, so the retry renders again and can lose the clip if ffmpeg remains broken. Remove kept.json only after the queue insertion succeeds.

4. engine/render/live.py:402 — Every successful replacement leaves both first-render MP4s in .kept-<edit>, and the next evening archives them permanently, accumulating disk usage. Remove the retained directory after the replacement is durably queued.

5. engine/render/toptext.py:55–67 — The filter accepts “Solistul în roșu preia refrenul” and “Chitarista cu ochi albaștri dă tonul” while rejecting legitimate names such as “Mark Knopfler” and “Take Five”. Recognize appearance descriptions involving performer roles, clothing colors and facial features, and exempt verified preset names from ambiguous production terms.

## Triere

| Nr. | Clasa | Când se rezolvă |
|---|---|---|
| 5 | repară | la începutul blocului A11: filtrul textului de sus lasă să treacă descrieri după înfățișare („Solistul în roșu…”, „Chitarista cu ochi albaștri…”) și respinge nume adevărate („Mark Knopfler”, „Take Five”); numele din preset sunt scutite de cuvintele ambigue, iar descrierile cu rol, culoare de haine sau trăsături sunt recunoscute |
| 1 | notează | `reviews/backlog.md`, cu țintă A13: cere o scriere picată în baza de date chiar la a doua comparație |
| 2 | notează | `reviews/backlog.md`, cu țintă A13 |
| 3 | notează | `reviews/backlog.md`, cu țintă A13 |
| 4 | notează | `reviews/backlog.md`, cu țintă A13 (rularea lungă) |

La începutul blocului A11 sunt deja programate A10 nr. 1 și nr. 2. Ca să rămână trei, AW nr. 5 (validarea exactă a răspunsurilor lui Claude) se mută la A13.
