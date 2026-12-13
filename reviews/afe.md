# Recenzie AFE (Codex)

Diferența recenzată: blocul filmărilor de festival, de la reparațiile recenziei AS până la a patra etapă a blocului. Rulată la 03:50 (13 dec.) pe o copie curată, doar în citire. Textul de mai jos e al lui Codex, neschimbat; clasele le-a pus coordonatorul.

## Constatări

1. engine/tests/a9t_byam_vision.json:2018 (commit 3ef8f94) — The recorded Claude answers remain in Git history despite their deletion, so handing in fest4 with its history exposes them. Remove both historical paths, including fixtures/a9t-byam-vision.json, from the history distributed at hand-in.

2. tools/prepare_media.py:194–205,330–339 — Two cameras supplying files named C0001.MOV share one output, and --out-name with --fill causes the same collision even with different filenames. The preset can silently point both takes at the same footage. Generate unique output paths and validate cached outputs against source identity and conversion options.

3. engine/capture/sound.py:143 and engine/render/__main__.py:27–37 — The fill exclusion only protects automatic edits. POST /api/clips can select a fill source and render its original, unrelated audio through engine/render/clip.py:162. Reject fill sources in both explicit and default on-demand source selection.

4. engine/edit/fill.py:30–38,253–261,312–317 — A 24-second clip can contain two three-second inserts despite the contract’s single-insert, 20% limit, and subsequent clips can reuse both because previously used footage is merely sorted last. Enforce the contractual limits and exclude already-used picture intervals during selection.

5. engine/render/text.py:360–367 — Ordinary studio clips now cover faces when successive shots require opposite text positions, even though the previous per-cut placement avoided both faces. The changed assertion in engine/tests/test_a10.py:84–87 explicitly accepts this regression. Restore per-cut placement when no single position keeps every face clear.

## Clasele coordonatorului

- nr. 1: al coordonatorului. Ramura de lucru a blocului nu se împinge. Blocul intră în `main` ca un singur commit, deci cele două fișiere cu răspunsuri înregistrate nu ajung în istoricul public. Testul de igienă prinde de acum un răspuns de model oriunde în depozit.
- nr. 5: reparat în bloc. Textul ia locul liber pe cea mai mare parte a clipului și se mută doar pentru cadrul în care ar acoperi o față, dacă celălalt loc e liber. Verificarea veche din testul A10 e pusă la loc.
- nr. 3: reparat în bloc. Clipul la comandă refuză o sursă de umplutură.
- nr. 4: reparat în bloc. Cel mult două inserturi, împreună cel mult un sfert din clip, iar o imagine folosită de alt clip al serii e exclusă. Contractul spune același lucru.
- nr. 2: reparat în bloc. Două filmări cu același nume primesc ieșiri diferite, iar un fișier pregătit e refolosit doar dacă vine din aceeași sursă, cu aceleași opțiuni.

Constatările au fost trimise agentului de motor la 03:52, cât blocul era încă în lucru.
