# Recenzie AQ (Codex, gpt-6.3-astra, high)

Diferența recenzată: `am...aq`. Rulată la 20:21 pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/edit/vision.py:561–572 — A single slow chunk blocks planning for 40 real seconds, equivalent to 160 evening seconds at ×4, exceeding the 90-second clip deadline before rendering starts. Fix by enforcing a shared deadline based on the remaining evening-time budget and falling back locally without waiting for unfinished workers.

2. engine/edit/vision.py:573–580 — When every chunk fails, the claim is deleted, so an automatic planning retry or `engine.edit make` can send another complete batch for the same moment and incur additional charges. Fix by persisting a terminal fallback result for the moment after the first attempted batch.

3. engine/edit/plan.py:692–694 — When one five-instant request fails, cameras remain in the dense table and missing slots receive the same 0.6 penalty even when local detection clearly distinguishes the singer from an idle performer. Fix by using local scoring and framing wherever the corresponding camera and interval lack valid answers.

4. engine/edit/vision.py:438–443 — If parallel replies swap A and B, the first description wins while subsequent states and views retain their conflicting letters, creating false singer changes and incorrect stored identities. Fix by reconciling performer identities across chunks before merging and rejecting ambiguous mappings into local fallback.

5. engine/edit/plan.py:1033–1036,1081–1082 — Singer changes merely waive a phrase penalty, so the planner can miss a perfectly feasible vocal-entry cut. A synthetic 16-second, 120 BPM case with wide and close cameras and vocals starting at 6 seconds cuts to the singer at 4 seconds instead. Fix by explicitly rewarding the nearest feasible bar-start transition to the incoming singer while retaining the shot cap and jump-cut restrictions.

## Triere

| Nr. | Clasa | Când se rezolvă |
|---|---|---|
| 4 | repară | la începutul blocului următor: dacă răspunsurile paralele inversează literele A și B, prima descriere câștigă, iar stările și vederile rămân cu literele în conflict; apar schimbări false de solist și omul greșit în imagine. Identitățile se împacă între bucăți înainte de unire, iar o potrivire neclară cade pe măsura locală |
| 1 | repară | la începutul blocului următor: o singură bucată lentă ține planificarea 40 de secunde reale; cu o rețea slabă la prezentare, clipul trece de termenul de 90 s. Un termen comun pe tot pasul, iar ce n-a răspuns la timp cade pe măsura locală fără să fie așteptat |
| 2 | notează | `reviews/backlog.md`, cu țintă A13 |
| 3 | notează | `reviews/backlog.md`, cu țintă A14 |
| 5 | notează | `reviews/backlog.md`, cu țintă A14 |

Din verificarea coordonatorului de la 20:22 (la întrebarea oamenilor dacă ceva e legat de filmările de probă), tot pentru începutul blocului următor: două exemple din textele trimise lui Claude sunt luate din filmarea de probă (`engine/render/toptext.py:48`, „Before You Accuse Me, live la cinestudy”; `engine/edit/vision.py:91`, „bărbatul cu părul lung și cămașa…”). Se înlocuiesc cu exemple neutre.
