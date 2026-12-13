# Recenzie AS (Codex)

Diferența recenzată: `c13...as`. Rulată la 02:35 (13 dec.) pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/capture/sound.py:108–110 — On the first automatic edit, archive_span() tries to cache the archive shift inside an existing SQLite read transaction, the exception is swallowed, and every uncached camera is excluded, leaving the reference camera without measurement or a journal entry. Skip the cache write inside snapshots and test real measurement through make_edit() instead of the fake used in test_as.py:267.

2. engine/capture/sound.py:150,239 — Preset audio files are stored as media="audio" by media.py:98, but the selector recognizes only "a", so a measured camera can replace the desk mix and GET /api/sound mislabels it as a camera. Use one canonical media value throughout and test actual preset startup instead of the fabricated value in test_as.py:54.

3. engine/capture/evening.py:234–248 — Removing sound-in-1 while sound-in-2 remains makes the next device reuse sound-in-2, overwriting its database row and starting another ffmpeg against the same archive directory. Allocate monotonically increasing IDs atomically on a dedicated database connection, including across concurrent POST requests.

4. engine/capture/evening.py:244–246 — Adding a live sound device to a playlist puts it in current_ids, so advance_playlist() waits indefinitely for the microphone to finish after the current recording ends, preventing the next demo recording from starting. Track live devices separately from the finite sources that determine playlist advancement.

5. engine/edit/data.py:164 — Sound selection uses the original moment interval before the planner caps or changes it, so a mix covering the final 20-second clip can be rejected because it misses part of the original 32-second moment. Select and measure sound against the final planned clip boundaries, including chat recuts, and persist the choice only after planning succeeds.

## Clasele coordonatorului

- nr. 2: repară acum. Verificat pe copia stabilă la `c14`, cu presetul de demo: mixul de la pupitru e ocolit, jurnalul scrie „Fără intrare de sunet” și clipurile iau sunetul camerei 4. Pe filmările de test nu se aude, fiindcă toate camerele poartă același sunet, dar la o seară cu pupitru adevărat s-ar auzi.
- nr. 1: repară acum, odată cu nr. 2.
- nr. 5: repară acum, odată cu nr. 2.
- nr. 3 și nr. 4: A15.

Cele trei reparații au fost trimise agentului de motor la 02:40, ca pas dinaintea blocului filmărilor de festival.
