# Recenzie A8U (Codex, gpt-6.3-astra, high)

Diferența recenzată: `a8...a8u`. Rulată la 15:29 pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/moments/score.py:144–145 — The UGC profile produces a strength of 29.69 at potential 0.95 without an audience, exceeding the contract’s 29.42 maximum and crashing the brain during validation. Make the scoring maxima and contract bounds consistent for both profiles and test both audience states.

2. engine/shots/analyze.py:417–431 — If a continuous camera changes angle four seconds after a shot starts, the first disagreement stays fixed at four seconds, so the change never qualifies and motion signals remain buffered indefinitely. Track consecutive identical replacement labels and measure their actual duration before switching.

3. engine/moments/live.py:142 — When analysis catches up in a batch, a crowd shot at 120 seconds can make a musical moment ending at 70 seconds wait for a reaction and expire. Record when audience measurement first becomes available and evaluate each moment against its own closing time.

4. engine/signals/live.py:160–161 — With a reference offset of +0.5 seconds, Python rounds 11.5 and 12.5 to the same dictionary key, losing musical evidence and leaving alternating seconds empty, which can prevent the required 1.5-second trigger. Preserve fractional evening timestamps and index samples relative to the series origin.

5. engine/moments/live.py:240–245 and tools/smoke_c1.py:52,384 — At ×4, delayed analysis can postpone editing until 160 evening seconds after the moment ends, while smoke now accepts latency up to 400 seconds despite the fixed 90-second limit. Keep the editing deadline on the evening clock and restore the 90-second assertion independently of test polling timeouts.

## Triere

| Nr. | Clasa | Când se rezolvă |
|---|---|---|
| 1 | oprește | trimisă lui A9 imediat: pe profilul UGC, fără public, o fază puternică depășește maximul din contract și creierul se oprește la validare; de acolo nu mai iese nicio fază |
| 3 | repară | trimisă lui A9 odată cu schimbarea regulii de expirare: fiecare fază se judecă față de propriul ei sfârșit |
| 2 | repară | la începutul lui A10: o cameră continuă care își schimbă unghiul la 4 s după începutul secvenței nu mai primește niciodată unghiul nou, iar semnalele de mișcare rămân reținute |
| 4 | repară | la începutul lui A10: cu referința decalată cu o jumătate de secundă, două secunde vecine se rotunjesc la aceeași cheie și se pierde jumătate din dovezi |
| 5 | notează | `reviews/backlog.md`, cu țintă A13: limita de 90 s se verifică din nou ca atare, pe ceasul serii, separat de răbdarea testului scurt |
