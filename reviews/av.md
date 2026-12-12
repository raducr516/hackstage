# Recenzie AV, „Ultimul cuvânt” (Codex, gpt-6.3-astra, high)

Diferența recenzată: `a8u...av` (ramura `work-v`). Rulată la 16:52 pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/tests/test_judge.py:336–343 — Running pytest --noconftest -m slow with the sample clip present and D8 and the key available in .env makes a paid call without --real-calls. Require explicit command-line opt-in inside the test before invoking the judge.

2. engine/judge/ledger.py:43–53, 73–96 — The tools and live renderer have independent spending totals, and failed ledger writes are silently discarded, so paid requests can continue past the project cap. Use one shared ledger with atomic spending reservations and block further calls when accounting fails.

3. engine/judge/judge.py:131–133 — If ffmpeg fails to decode audio, the judge records zero sound defects and can return and cache “bun” for a clip whose sound was never checked. Return “necontrolat” on audio extraction or analysis failure.

4. engine/judge/judge.py:164–179, engine/judge/frames.py:34 — Frame extraction can block for 60 seconds against a 25-second budget, and a late successful API response still produces a verdict, delaying the renderer and its queue. Enforce one monotonic deadline across extraction, audio and network work, returning “necontrolat” when it expires.

5. engine/judge/frames.py:29,39 — A valid first cut lasting 0.034 seconds renders only frame 0, but its midpoint rounds to frame 1, so a defect in the following cut can cause the wrong cut to be forbidden during automatic redo. Clamp sampled frame numbers to the renderer’s cumulative, end-exclusive frame boundaries.

## Triere

| Nr. | Clasa | Când se rezolvă |
|---|---|---|
| 2 | repară | la începutul blocului de legare: uneltele și randarea automată numără cheltuiala separat, iar o scriere eșuată în registru e ignorată, deci apelurile plătite pot trece de plafon; cu două locuri care îl cheamă pe Claude (înainte de montaj și după randare) registrul trebuie să fie unul singur |
| 4 | repară | la începutul blocului de legare: extragerea cadrelor poate ține 60 s față de bugetul de 25 s, iar un răspuns sosit târziu tot dă verdict; odată legat, asta ar ține pe loc randarea și coada |
| 1 | repară | la începutul blocului de legare: un test lent poate face un apel plătit fără `--real-calls` dacă e rulat cu `--noconftest` și cheia e în `.env`; testul cere el însuși acordul explicit |
| 3 | notează | `reviews/backlog.md`, cu țintă A14 |
| 5 | notează | `reviews/backlog.md`, cu țintă A14 |
