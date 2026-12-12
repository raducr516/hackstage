# Recenzie AF (Codex, gpt-6.3-astra, high)

Diferența recenzată: `aq1...af`. Rulată la 21:13 pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/queue/store.py:181–183 — Restarting the server during a text render marks the still-running worker’s clip failed, allowing a second worker to overwrite the same final.mp4 and revision. Persist the worker PID and start time, and recover only demonstrably abandoned jobs in one transaction.

2. engine/edit/vision.py:627,646 and engine/edit/plan.py:629–630,692–694 — When one chunk succeeds and another is rejected or late, the missing interval still uses Claude’s scoring path, assigning every camera the same not_singer penalty instead of measuring who sings locally. Track valid coverage per camera and instant and use local scoring and framing wherever coverage is missing.

3. engine/edit/vision.py:385–387,425–434 — A two-face reference accepts ref_face=4, and a chunk containing only A with ref_face=0 can silently merge with another chunk’s reference face A. Validate against the actual reference face count and reserve its letters across all chunks before accepting any mapping.

4. engine/edit/vision.py:577–588,616 — The 25-second deadline starts after frame extraction, which can itself wait 60 seconds for ffmpeg, while a concurrent planner waiting on an existing claim can wait 45 seconds. Establish one monotonic deadline at entry and enforce its remaining budget throughout extraction, claim waiting and request submission.

5. engine/edit/data.py:245 and tools/measure_edit.py:90–92 — The A7 three-minute probe’s determinism check now always fails because planning twice allocates different IDs even when every cut is identical. Pass the same explicit edit_id to both replay calls so the comparison checks the actual edit.

## Triere

| Nr. | Clasa | Când se rezolvă |
|---|---|---|
| 3 | repară | trimisă agentului blocului A12 la 21:17, la pasul 0: `ref_face` se verifică față de numărul real de fețe din poza de referință, iar literele ei se rezervă peste toate bucățile |
| 5 | repară | trimisă agentului blocului A12 la 21:17, la pasul 0: verificarea de determinism a probei de 3 minute primește același identificator de montaj la ambele replanificări |
| 1 | notează | `reviews/backlog.md`, cu țintă A13 |
| 2 | notează | aceeași problemă ca AQ nr. 3, deja în `reviews/backlog.md` cu țintă A14 |
| 4 | notează | `reviews/backlog.md`, cu țintă A13 |

Din privirea coordonatorului pe copia stabilă la C8 (21:18): textul de sus al primului clip a ieșit „Before You Accuse Me, live la cinestudy”, adică exemplul nou cu locuri libere („[piesa], live la [locul]”) completat cu numele serii. Nu mai e copiat un text străin, dar formula e tot cea din exemplu și repetă banda cu numele. De scos exemplul cu locuri libere și de lăsat doar exemple de ton fără nume (A14).
