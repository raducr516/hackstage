# Întrebări probabile ale juriului — Greffier

24 de întrebări dificile și relevante pentru sesiunea de Q&A (maximum 3 minute, Regulament Art. 5.6), grupate pe 8 teme.

> **Notă (conform planului B13):** Răspunsurile finale le formulează oamenii (Tudor și Cristi), în cuvintele lor. Sub fiecare întrebare este lăsat spațiu pentru răspuns și sunt indicate dovezile tehnice reale din repository.

---

## 1. Tehnologie și arhitectură

### Q1. De ce ați ales o arhitectură locală (Python + FFmpeg pe laptop) în loc de un pipeline în cloud?
- **Dovezi tehnice în repo:** `STATE-A.md` (A1: 3 camere la viteză reală ~50–61 % dintr-un nucleu pe Apple Silicon cu VideoToolbox; A2: 20 s randate în 2,6–2,7 s), `CONTRACT.md` §5 (server SQLite WAL fără stare proprie, supraviețuiește repornirii), `DECLARATIONS.md` („Imaginea și sunetul nu pleacă din laptop”).
- **Răspunsul echipei:** _[de completat]_

### Q2. Cum sincronizați camere fără timecode comun și ce se întâmplă dacă o cameră are derivă de ceas sau zgomot de sală?
- **Dovezi tehnice în repo:** `engine/sync/core.py` (anvelopă de atacuri pe 32 benzi logaritmice + GCC-PHAT cu rafinare parabolică), `engine/sync/live.py` (ferestre de 30 s la fiecare 10 s, prindere la 2 calcule consecutive ±20 ms cu încredere ≥ 4, pierdere sub 2 de 3 ori la rând), `STATE-A.md` (A3: eroare 0,03 ms pe AAC, 10,9 ms la SNR 0 dB, ≤ 1,4 ms pe BYAM real, derivă 0 ms).
- **Răspunsul echipei:** _[de completat]_

### Q3. Cum garantați că interfața nu pierde date și rămâne sincronizată cu motorul dacă serverul sau un proces cade în timpul concertului?
- **Dovezi tehnice în repo:** `CONTRACT.md` §5–6 (SQLite WAL în `data/evening/greffier.db`, `hello` + cursori din aceeași tranzacție de citire, reconectare WebSocket la 1,5 s, procesele FFmpeg rulează în sesiune proprie), `engine/capture/indexer.py`, `engine/core/procs.py` (verificare PID + timp de pornire), `web/src/lib/live.ts`.
- **Răspunsul echipei:** _[de completat]_

---

## 2. Inteligență artificială și selecția momentelor

### Q4. Cum evitați fals-pozitivele la detectarea momentelor (de exemplu stroboscop, pauze între piese sau zgomot constant)?
- **Dovezi tehnice în repo:** `engine/shots/analyze.py` (un vârf izolat de un cadru nu face graniță; testat cu 80 de fulgere sintetice → 0 granițe false), `STATE-A.md` (A8U: muzică constantă 150 s → 0 faze; stroboscop 60 s → 0 faze; abateri calculate exclusiv din trecutul de 90 s fără scurgere din viitor).
- **Răspunsul echipei:** _[de completat]_

### Q5. Scorul vostru din 100 prezice cu adevărat viralitatea sau este doar o euristică?
- **Dovezi tehnice în repo:** `CONTRACT.md` §3 (`ScoreParts`: 25 + 25 + 20 + 15 + 15, redistribuit automat când nu există public măsurabil — `score_max`), `docs/plan de lucru hackathon claude.md` §12.3 („scorul e o judecată pe criterii, verificată față de ce a reluat publicul, și nu o garanție de viralitate”), `web/src/pages/Cifre.tsx` (suprapunerea cu harta momentelor reluate).
- **Răspunsul echipei:** _[de completat]_

### Q6. Cum decideți ce cameră intră în montaj și cum vă asigurați că nu tăiați capul artistului sau nu stați pe cineva care nu cântă?
- **Dovezi tehnice în repo:** `engine/edit/plan.py` (programare dinamică deterministă pe sloturi de bătăi), `engine/edit/reframe.py` (RT-DETRv2 R18 + YuNet pentru fețe și gură deschisă, regula „capul întreg” cu retrimitere până la 3 runde la vizibilitate < 0,6, cameră virtuală), `STATE-A.md` (A9/A9T: 100 % din timpul cu voce pe cântăreț pe 3 camere și pe 1 cameră; același set de date dă mereu același montaj).
- **Răspunsul echipei:** _[de completat]_

### Q7. Cât din acest proiect este AI care rulează în aplicație și cât a fost generat cu AI în timpul hackathonului?
- **Dovezi tehnice în repo:** `DECLARATIONS.md` (tabel complet al modelelor locale: CLIP ViT-L/14, AST, beat_this, RT-DETRv2 R18, YuNet; apelul API Claude Opus 5.5 controlat de decizia D8 și plafon; declarație transparentă art. 5.2 privind agenții care au scris codul sub conducerea echipei).
- **Răspunsul echipei:** _[de completat]_

---

## 3. Latență și performanță

### Q8. Cât durează concret de când se termină un moment pe scenă până apare clipul 9:16 pe telefonul producătorului?
- **Dovezi tehnice în repo:** `STATE-A.md` (A8U la viteză reală ×1: **22,8 – 29,0 s** pe 3 camere + mix; A9 la ×1: **31,4 – 37,8 s**; randarea unui clip de 20 s: **2,6 – 4,9 s** prin `h264_videotoolbox`; A9T adaugă 6–14 s reale pentru analiza vizuală Claude când D8 e activ). *Notă: percentila 90 pe proba lungă de 60 min depinde de A13.*
- **Răspunsul echipei:** _[de completat]_

### Q9. Ce se întâmplă cu performanța când aveți 6–8 camere 4K timp de 6 ore de festival, nu 3 camere 720p de 4 minute?
- **Dovezi tehnice în repo:** `STATE-A.md` (A1: arhiva se copiază fără re-encodare `-c copy`, proxy 640 px prin VideoToolbox, 3 camere ×1 = ~50–61 % dintr-un nucleu pe M5; A8U/A9: la ×4 pe mașină încărcată GPU-ul devine gâtul de sticlă între CLIP, AST și RT-DETR; prag de disc 5 GB liber în `engine/capture`). *Notă: stabilitatea pe 60 min se măsoară în A13.*
- **Răspunsul echipei:** _[de completat]_

### Q10. Cum rezistă pagina Peretele de clipuri (`/perete`) când apar zeci sau sute de clipuri într-o seară?
- **Dovezi tehnice în repo:** `web/src/pages/perete/ClipTile.tsx` (`React.memo`, `loading="lazy"`, `content-visibility: auto`, zero elemente `<video>` montate în grilă — doar imagini poster, un singur `<video>` în modalul de previzualizare), `web/e2e/test_perete_b13.py` (testat automat cu 1, 10 și 54 de clipuri la 1920×1080 și 1440×900).
- **Răspunsul echipei:** _[de completat]_

---

## 4. Costuri și scalabilitate

### Q11. Cât costă să rulezi Greffier o seară întreagă de festival (6–8 ore)?
- **Dovezi tehnice în repo:** `CONTRACT.md` §4 (`Cost`: plafon implicit 60 $ total / 6 $ pe oră, comutare automată pe `local` la atingerea plafonului), `STATE-A.md` (modul 100 % local costă 0 $ în API; A9T: 9 cereri Claude Vision = 0,40 $ total, ~0,03–0,07 $ pe fază; AJ: 48 de cereri, 35 ale judecătorului + 13 Vision = 1,87 $ total; plafonul curent e 90 $, decizia de la 18:11). *Notă: costul măsurat pe o oră continuă depinde de A13.*
- **Răspunsul echipei:** _[de completat]_

### Q12. Ce infrastructură hardware trebuie cumpărată sau închiriată ca să scalați pe 3 scene simultan?
- **Dovezi tehnice în repo:** `README.md` (cerințe: macOS Apple Silicon, FFmpeg cu VideoToolbox, 0 servere cloud obligatorii), `STATE-A.md` (consumul CPU/GPU per seară pe un singur MacBook Air M5; pentru mai multe scene, câte un nod local pe scenă sau un Mac Studio central).
- **Răspunsul echipei:** _[de completat]_

### Q13. Cum se monetizează produsul — SaaS, licență pe eveniment, abonament pentru case de discuri?
- **Dovezi tehnice în repo:** `docs/plan de lucru hackathon claude.md` (profiluri separate `label` și `ugc` în `profiles/`), `web/src/pages/Setari.tsx` (configurare profil, stil, plafon cost), `web/src/pages/Livrare.tsx` (kitul serii).
- **Răspunsul echipei:** _[de completat]_

---

## 5. Drepturi de autor și protecția datelor

### Q14. Cum preveniți publicarea accidentală a unor filmări pentru care nu există drepturi de distribuție?
- **Dovezi tehnice în repo:** `CONTRACT.md` §2 (`rights`: `own`, `written_consent`, `organizer_preview`), `engine/render/clip.py` (clipurile `organizer_preview` primesc automat colțul ars în imagine „folosit doar la HACKSTAGE”), `web/src/lib/delivery.ts` (`canExportClip`, `isKitEligible`), `web/src/pages/Livrare.tsx` și `web/src/pages/perete/ClipPreviewModal.tsx` (descărcare blocată, `controlsList="nodownload"`, exclus din Kitul serii).
- **Răspunsul echipei:** _[de completat]_

### Q15. Cum respectați GDPR (fețe din public) și obligația de transparență din EU AI Act?
- **Dovezi tehnice în repo:** `engine/render/clip.py` (marcaj ars „montat automat cu AI” pe fiecare clip), `web/src/lib/delivery.ts` (`ensureAiDisclosure` în textele de postare — Art. 9.2 din regulament / Regulamentul UE 2024/1689), `CONTRACT.md` §3 (`safety_flags`: `faces_in_foreground`), opțiunea de procesare 100 % locală a imaginii (în modul local, fețele publicului nu ajung în cloud).
- **Răspunsul echipei:** _[de completat]_

### Q16. Toate modelele și bibliotecile open-source folosite permit utilizarea comercială?
- **Dovezi tehnice în repo:** `DECLARATIONS.md` (audit complet pe 66 pachete Python și 202 pachete npm: fără GPL/AGPL legat în cod, fără madmom/YOLO; FFmpeg chemat ca proces separat; **atenție de menționat onest:** la `openai/clip-vit-large-patch14` codul e MIT, dar licența ponderilor nu e declarată explicit în metadatele Hugging Face — semnalat în secțiunea „Necunoscute” din `DECLARATIONS.md`).
- **Răspunsul echipei:** _[de completat]_

---

## 6. Diferențiere față de soluțiile existente

### Q17. Există deja OpusClip, CapCut, Descript sau Premiere Auto-Reframe. De ce ar folosi cineva Greffier în locul lor?
- **Dovezi tehnice în repo:** `CONTRACT.md` §1–3 (funcționează **live** din flux/camere în timpul concertului, nu după ce urci un fișier de 40 GB în cloud; sincronizare multicameră pe sunet; montaj determinist pe **bătăi muzicale**; tabel explicabil „De ce așa”; aprobare instant pe telefonul producătorului; control strict pe drepturi per sursă).
- **Răspunsul echipei:** _[de completat]_

### Q18. Nu poate face un editor uman în Premiere sau DaVinci un clip mai bun?
- **Dovezi tehnice în repo:** `web/src/pages/montaj/Montaj.tsx` (model human-in-the-loop: Greffier face triajul, sincronizarea, tăieturile pe bătăi și reîncadrarea în < 40 s, iar omul aprobă, respinge, ajustează sau deschide în Montaj), `web/src/pages/perete/Perete.tsx` (volumul de clipuri acoperit automat pe toată durata serii).
- **Răspunsul echipei:** _[de completat]_

### Q19. Ce face Greffier dacă un artist mic are o singură cameră fixă, fără echipă de televiziune și fără cameră de public?
- **Dovezi tehnice în repo:** `STATE-A.md` (decizia „Aplicația e universală”; A8U: funcționează fără public prin redistribuirea scorului `hall_measured: false`; A9/A9T: pe o singură cameră `byam-o-camera.json`, camera virtuală creează planuri medii și apropieri lente pe cel care cântă, cu 100 % vizibilitate a solistului).
- **Răspunsul echipei:** _[de completat]_

---

## 7. Integrarea cu festivaluri și Global Records

### Q20. Cum se leagă fizic Greffier la regia unui festival (ex. Beach, Please! sau un concert Global Records) fără să deranjeze echipa tehnică?
- **Dovezi tehnice în repo:** `engine/capture/command.py` (acceptă flux `stream_url`, placă de captură `device` / avfoundation sau fișiere, plus mix audio separat; nu modifică regia existentă, doar citește un feed pasiv), `tools/prepare_media.py`, `CONTRACT.md` §3 (`Source.input_kind`).
- **Răspunsul echipei:** _[de completat]_

### Q21. Cum vedeți folosirea Greffier de către echipele de management și social media ale artiștilor Global Records?
- **Dovezi tehnice în repo:** `web/src/pages/Phone.tsx` (aprobare rapidă de pe telefonul managerului/artistului direct din backstage), `web/src/pages/Livrare.tsx` (Kitul serii cu clipuri aprobate + texte de postare), `profiles/label.json` vs `profiles/ugc.json` (ton editorial separat pentru contul oficial al artistului vs. conturi de festival/UGC).
- **Răspunsul echipei:** _[de completat]_

---

## 8. Limitări și situații de eșec

### Q22. Ce se întâmplă dacă o cameră cade, internetul din backstage pică sau telefonul producătorului pierde semnalul?
- **Dovezi tehnice în repo:** `STATE-A.md` (A1: sursa căzută trece în `failed` cu linie în jurnal, celelalte surse continuă neîntrerupt; A2/A4: procesul de randare omorât cu SIGKILL nu corupe coada — scriere atomică `.tmp` + `os.replace` + curățare cu verificare PID+start_time), `CONTRACT.md` §4 (fără internet trece pe scor local / răspunsuri înregistrate), `web/src/lib/live.ts` (reconectare automată WebSocket).
- **Răspunsul echipei:** _[de completat]_

### Q23. Unde greșește sistemul astăzi și ce nu ați reușit încă să rezolvați?
- **Dovezi tehnice în repo:** `STATE-A.md` (A9/A9T: pe o transmisie deja montată, dacă regia ține 9 s pe cine nu cântă sau taie fruntea în sursă, motorul nu poate inventa alt cadru; pragurile muzicale au fost reglate pe material acustic/live de studio, nu încă pe EDM comprimat de festival; detaliul de mâini pe instrument încă necesită reglaj), `STATE-B.md` (A10–A13 încă în lucru la motor).
- **Răspunsul echipei:** _[de completat]_

### Q24. Ați testat aplicația pe un concert întreg de o oră sau doar pe clipuri scurte?
- **Dovezi tehnice în repo:** `docs/date.md` (piesele `cinestudy` au ~4 min și ~3 min 15 s; proba montată provizorie are 3 min; proba lungă de 60 min este blocul A13), `web/src/pages/Cifre.tsx` (arată explicit „Încă nemăsurate” pentru cifrele A13 în loc să inventeze numere), `web/e2e/test_perete_b13.py` (interfața Perete verificată sintetic până la 54 de clipuri).
- **Răspunsul echipei:** _[de completat]_
