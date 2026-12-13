# Scenariu de demonstrație — Greffier (4 minute / 240 secunde)

Conform regulamentului HACKSTAGE (Art. 5.6: maximum 4 minute de prezentare live + maximum 3 minute întrebări) și secțiunii 12.3 din planul de lucru.

- **Roluri:** **Prezentator** (vorbește cu juriul și ține ritmul) și **Operator** (controlează laptopul conectat la proiector și telefonul de demo). Nu presupunem cine dintre Tudor și Cristi ocupă fiecare rol.
- **Durată totală verificată:** `20 + 40 + 40 + 30 + 30 + 40 + 30 + 10 = 240 secunde` (exact **4:00**).
- **Dependențe marcate:** funcționalitățile care depind încă de blocurile motorului (A10, A11, A12, A13 — Cristi) sunt marcate explicit cu `[Depinde de A…]` și au traseu de rezervă din funcționalitățile deja active.

---

## 0. Pregătire înainte de a urca pe scenă

### Cu 10 minute înainte (T−10:00)
1. **Operator:** Verifică proiectorul la `1920 × 1080` (sau `1440 × 900`), dezactivează notificările (Do Not Disturb), reglează luminozitatea la maximum și verifică sunetul pe HDMI/jack.
2. **Operator:** Rulează `./demo reset` (curăță seara de la repetiție), apoi pornește interfața (`npm --prefix web run dev` sau build-ul servit). Până la `./demo` bara de sus arată „Serverul nu răspunde”; după `./demo`, procesele trec pe verde.
3. **Operator:** Pregătește telefonul de demo conectat la același hotspot/rețea, cu pagina `/telefon` deja deschisă și codul scurt validat. Testează o apăsare de probă pe „Asta!”.
4. **Operator:** Verifică că în coadă există clipurile generate peste noapte (sau din repetiția de dimineață) pentru `/perete`, marcate clar, și că video-ul de rezervă înregistrat la repetiție este pregătit într-un tab/player separat, pe mute, gata de pornire.
5. **Prezentator & Operator:** Verifică semnul discret dintre ei (o privire scurtă sau un semn cu mâna) pentru trecerea de la un ecran la altul.

### Cu 60–90 de secunde înainte de start (T−1:15, cât se schimbă echipele)
1. **Operator:** în terminal, în dosarul proiectului: `./demo` (o singură comandă; vezi secțiunea 0b). Când scrie „seara e live”, lasă terminalul.
2. **Operator:** Lasă browserul pe `/montaj`, cu cronologia în modul **Seara**, sunetul laptopului oprit până la minutul `1:00` (ca să nu vorbească peste Prezentator).

## 0b. Pornirea, oprirea și plasele de siguranță (A15)

| Ce | Comanda | Ce se vede |
|---|---|---|
| Pornirea serii de demo | `./demo` (apelurile la Claude cer `GREFFIER_D8=da` în `.env` sau `GREFFIER_D8=da ./demo`) | un rând: „Greffier: seara e live pe http://127.0.0.1:8701 după N s …”; sau o propoziție cu ce lipsește (filmarea, ffmpeg, portul ocupat, cheia) |
| Oprirea și curățarea | `./demo reset` | „resetat …; niciun proces al demo-ului pornit” |
| Ce rulează | `./demo stare` | procesele serii și dacă serverul răspunde |
| Fără internet de la început | `./demo --offline` | seara merge pe răspunsurile de la repetiție, fără cheie |
| La repetiție, după clipuri bune | `./demo pastreaza` | păstrează cele mai bune 3 clipuri și răspunsurile lui Claude |
| Altă seară (compilație de festival) | `./demo ~/hackstage-date/festival/<nume>/preset.json` | la fel ca pornirea |

**Ce pornește `./demo`:** presetul `presets/demo.json`: piesa „Before You Accuse Me” cu patru camere și mixul de la pupitru, de la secunda 18 a filmării (`presets/demo-byam.json`, `start_position_s: 18`), apoi „Camino Fuente” cu trei camere, apoi iar de la capăt, cel puțin 15 minute. Seara nu se oprește în timpul prezentării. Presetul are nivelurile obișnuite ale sălii salvate (`usual_levels`), deci faza se poate hotărî din primele secunde.

**Ce apare și când** (secundele de la rândul „seara e live”; prezentarea începe la ~75 s):

| De la pornire | Ce apare |
|---|---|
| 0 s | camerele merg ca live; în coadă, clipurile de rezervă de la repetiție (dacă s-a rulat `./demo pastreaza`) |
| ~5 s | serverul răspunde, modelele sunt încărcate, captura pornește (măsurat: 4,5–5,0 s; 11 s cu laptopul încărcat) |
| ~31 s | camerele sunt prinse pe sunet |
| ~77 s | vârful fazei (solistul, partea de la 1:35 din filmare), adică în primele secunde ale prezentării |
| ~81–88 s | faza apare în „Fazele serii”, cu scor și motiv |
| ~133 s | clipul fazei intră în coadă, adică la ~58 s de prezentare (măsurat de trei ori la rând pe laptopul liniștit: 132,8 / 133,3 / 133,7 s) |

**Cât poate varia:** pe laptopul liniștit clipul a venit la 58–59 s de prezentare; cu laptopul încărcat (alte seri pornite alături) până la ~72 s; în toate rulările, între 40 și 64 s după sfârșitul fazei. Vorbiți mai departe până apare: poate veni oriunde între secunda ~45 și ~75 a prezentării.

**Cum se mută faza:** momentul vorbit peste e alegerea voastră. Implicit e partea de la 1:35 din filmare (vârful la ~77 s după pornire, deci la începutul prezentării dacă porniți cu 75 s înainte). Pentru alt moment, schimbați `start_position_s` (aceeași valoare la toate cele cinci surse) în `presets/demo-byam.json`: vârful cade la (secunda din filmare − `start_position_s`) secunde după pornire, iar clipul intră în coadă la ~56 s după vârf pe un laptop liniștit (măsurat 48–72 s în toate rulările). Dacă porniți mai devreme sau mai târziu de 75 s înainte, clipul vine cu atât mai devreme sau mai târziu în prezentare.

Faza și clipul nu se pot alege independent: de la vârf până la clipul din coadă trec ~56 s (48–72 s), deci presetul e reglat pe fereastra clipului (45–75 s de prezentare), iar vârful cade atunci în primele secunde ale prezentării, iar faza apare în listă pe la secunda 10 a prezentării, cât vorbiți. Dacă vreți faza vizibil în listă înainte să începeți, porniți `./demo` cu ~85 s înainte (clipul vine atunci cu ~10 s mai devreme în prezentare).

**Fără internet.** La pornire și înaintea fiecărei cereri către Claude se face o verificare scurtă a legăturii. Dacă pică, sau o cerere trece de 20 s, seara merge singură pe răspunsurile înregistrate la repetiție (altfel pe decizia locală), iar linia de jos a ecranului arată „fără internet” lângă cost (motivul apare la trecerea mouse-ului peste etichetă). Dacă la repetiție Claude a răspuns în mediană peste 12 s, `./demo` pornește de la început pe înregistrări și o spune. Răspunsurile păstrate cu `./demo pastreaza` se folosesc doar pentru același preset: pornit cu alt preset, `./demo` spune într-o propoziție că nu le folosește (fără internet decide măsura locală), iar clipurile de rezervă rămân în coadă. Nu reporniți nimic pe scenă.

**Repetiția:** `./demo`, lăsați seara să facă clipurile (2–3 minute), apoi `./demo pastreaza`: cele mai bune clipuri (aprobate întâi) rămân în `data/repetitie/rezerva/` și intră în coada fiecărei seri de demo cu eticheta „de la repetiție”, chiar și după `./demo reset`; răspunsurile lui Claude rămân în `data/repetitie/raspunsuri/` (nu intră niciodată în git).

**Dacă ceva nu merge:** `./demo reset`, apoi `./demo`. Resetarea oprește doar procesele pornite de demo (după pid-urile înregistrate), niciodată altele.

---

## 1. Desfășurătorul pe secunde (exact 240 s)

| Secvență | Interval | Durată | Ecran principal |
|---|---:|---:|---|
| 1. Deschiderea — problema și ecranul viu | `0:00 – 0:20` | 20 s | `/montaj` (Surse + Cronologie) |
| 2. Detectarea în direct | `0:20 – 1:00` | 40 s | `/montaj` (Fazele serii + Cronologie) |
| 3. Clipul vertical și „De ce așa” | `1:00 – 1:40` | 40 s | `/montaj` (Program + De ce așa) |
| 4. Telefonul producătorului | `1:40 – 2:10` | 30 s | `/telefon` (pe telefon + reflectat pe laptop) |
| 5. Ajustare rapidă (chat / stil sau Subtitrări + Livrare) | `2:10 – 2:40` | 30 s | `/montaj` sau `/subtitrari` → `/livrare` |
| 6. Dovada — Peretele de clipuri și cifrele | `2:40 – 3:20` | 40 s | `/perete` (ecran complet) → `/cifre` |
| 7. Aplicabilitatea în industrie și drepturile | `3:20 – 3:50` | 30 s | `/montaj` (Surse) / `/livrare` |
| 8. Încheierea | `3:50 – 4:00` | 10 s | `/perete` (ecran complet) |
| **Total** | **`0:00 – 4:00`** | **240 s** | |

---

### Secvența 1 — Deschiderea (`0:00 – 0:20`, 20 s)

- **Ce se vede pe ecran:** Spațiul `/montaj`. Camerele rulează ca live în stânga, contorul de înregistrare din bara de sus avansează cu punctul verde activ, cronologia de jos se umple cu secvențe pe unghiuri.
- **Ce face Operatorul:** Nu apasă nimic în primele 15 secunde; lasă imaginea vie și contorul să vorbească singure.
- **Ce spune Prezentatorul:**
  > „La un festival, momentul bun se întâmplă acum, pe scenă — dar clipul vertical ajunge pe telefonul echipei de social media abia a doua zi, când publicul a plecat deja acasă. Noi am construit **Greffier**: un regizor automat care urmărește camerele unui concert și scoate clipuri verticale gata de postat cât încă se cântă.”
- **Tranziție:** Prezentatorul indică spre panoul de surse din stânga; Operatorul plimbă cursorul pe insignele de sincronizare.

---

### Secvența 2 — Detectarea în direct (`0:20 – 1:00`, 40 s)

- **Ce se vede pe ecran:** În stânga, camerele au insigna `prinsă` cu decalajul afișat (ex. `+3,71 s`, `+5,17 s`). Jos, curba de potențial urcă pe un moment muzical/de sală. În dreapta-sus apare **Cartonașul fazei** cu titlu, scor din 100 (cele 5 criterii), încredere și motivul într-o propoziție.
- **Ce face Operatorul:** Indică scurt decalajele surselor, apoi face clic pe faza apărută în „Fazele serii” ca să îi deschidă cartonașul și să o evidențieze pe cronologie.
- **Ce spune Prezentatorul:**
  > „Ce vedeți acum e real, în timp real: Greffier a sincronizat camerele singur pe sunet, la milisecundă, fără timecode scump. Împarte imaginea pe unghiuri, ascultă energia piesei și a sălii și ridică curba de potențial. Uitați — tocmai a prins o fază, i-a dat scorul pe cinci criterii și a scris într-o propoziție de ce merită tăiată. Fără să atingem nimic, motorul a pornit deja montajul.”
- **Tranziție:** Când clipul intră în coadă și apare în Program (în jur de `0:58–1:00`), Operatorul pornește sunetul și trece cronologia pe modul **Clipul**.

---

### Secvența 3 — Clipul vertical și „De ce așa” (`1:00 – 1:40`, 40 s)

- **Ce se vede pe ecran:** Monitorul 9:16 din **Program** redă clipul vertical (1080 × 1920), cu subiectul ținut în cadru și marcajul „montat automat cu AI”. În dreapta, tabelul **„De ce așa”** arată fiecare cadru pe măsuri și motivul alegerii. Jos, cronologia în modul **Clipul** urmărește redarea.
- **Ce face Operatorul:** Pornește redarea clipului (cu sunet, ~12–15 secunde), apoi dă pauză sau lasă redarea pe mute, face clic pe două rânduri din „De ce așa” ca să arate saltul exact la cadru, și apasă tasta **A** (Aprobă) — butonul devine **Aprobat** verde.
- **Ce spune Prezentatorul:**
  > „Clipul e gata: format 9:16, tăiat pe bătăi între unghiuri, cu subiectul urmărit automat în cadru. Și nu e o cutie neagră — lângă el avem tabelul *De ce așa*: fiecare tăietură e pe început de măsură, cu motivul clar, de la camera reală până la încadrarea virtuală când un unghi nu ține fața întreagă. Un singur clic — sau tasta A — și clipul e aprobat.”
- **Tranziție:** Operatorul ridică telefonul (sau comută pe fereastra telefonului reflectat pe ecran) și apasă pe butonul **Telefon** din bara de sus dacă vrea să arate codul QR.

---

### Secvența 4 — Telefonul producătorului (`1:40 – 2:10`, 30 s)

- **Ce se vede pe ecran:** Pagina `/telefon` (flux vertical, video pe tot ecranul, scor, motiv, butoane **Aprobă** / **Respinge** și butonul mare **Asta!**). În paralel, pe laptop, linia coral `Asta!` apare instant în cronologie.
- **Ce face Operatorul:** Arată clipul proaspăt apărut pe telefon, derulează scurt și apasă **Asta!** pentru a marca un alt moment live. Revine o secundă la `/montaj` ca juriul să vadă marcajul `Asta!` apărut pe cronologie.
- **Ce spune Prezentatorul:**
  > „Producătorul nu stă legat de laptop. Pe telefon, printr-un simplu cod QR din rețeaua locală, primește clipurile ca un flux vertical, în câteva secunde. Le aprobă sau le respinge din mers, iar dacă vede ceva tare pe scenă, apasă **Asta!** — și momentul intră instant în cronologia de pe laptop pentru montaj.”
- **Tranziție:** Operatorul deschide fie chatul (dacă A11 e gata), fie tabul **Subtitrări** / **Livrare**.

---

### Secvența 5 — Control editorial rapid (`2:10 – 2:40`, 30 s)

- **Traseu principal `[Depinde de A10 (stiluri/texte live) și A11 (chat live)]`:**
  - **Ce face Operatorul:** Trimite în chat o cerere scurtă (*„fă-l mai scurt și pune mai mult public”*). Cât se reface, comută stilul vizual pe clipul anterior.
  - **Ce spune Prezentatorul:**
    > „Omul rămâne șeful editorial. Dacă vrei alt ritm, scrii direct în chat — de exemplu *mai scurt, mai mult public* — iar Greffier reface montajul. Între timp, poți schimba stilul grafic al textelor fără să refaci tăieturile.”
- **Traseu de rezervă (100% funcțional astăzi, fără A10/A11):**
  - **Ce face Operatorul:** Deschide `/subtitrari` (5 s — arată editarea pe loc și cele două stiluri alături), apoi trece în `/livrare` (15 s — arată **Kitul serii** cu clipurile aprobate, textele de postare cu marcajul AI și excluderea automată a clipurilor cu restricție de drepturi).
  - **Ce spune Prezentatorul:**
    > „Omul rămâne mereu la control: în *Subtitrări* corectezi pe loc textul și alegi stilul, iar în *Livrare* ai deja *Kitul serii* — doar clipurile aprobate și cu drepturi curate, împreună cu textele de postare și marcajul transparent de montaj AI.”
- **Tranziție:** Operatorul dă clic pe fila **Perete** (`/perete`) și apasă **F** (Ecran complet).

---

### Secvența 6 — Dovada: Peretele de clipuri și cifrele (`2:40 – 3:20`, 40 s)

- **Ce se vede pe ecran:** `/perete` în **mod ecran complet** pentru proiector: grila de clipuri verticale 9:16 cu thumbnail-uri reale, scor, durată, oră și contoarele `generate` / `aprobate`. Apoi click scurt pe un clip pentru previzualizare (și `Compară cu sursa` dacă suntem pe server live cu proxy), apoi `/cifre` (cifrele măsurate ale serii și suprapunerea cu momentele reluate).
- **Ce face Operatorul:**
  - `2:40 – 3:02`: Arată peretele complet (`F` — ecran complet), filtrează rapid pe **Aprobate**, sortează după **Scor descrescător**, deschide un clip în previzualizare (4 s), închide (`Esc`) și iese din ecran complet (`Esc`).
  - `3:02 – 3:20`: Deschide `/cifre` și indică cifrele reale măsurate `[cifrele de 60 min și p90 depind de A13; dacă lipsesc, citim exclusiv cifrele măsurate real în STATE-A: sincronizare sub 1,4 ms, randare ~2,7–4,9 s, latență real-time 22,8–37,8 s]`.
- **Ce spune Prezentatorul:**
  > „Asta este dovada volumului de muncă făcut automat: **Peretele de clipuri** — zeci de clipuri verticale generate în timpul serii, filtrate instant după stare și scor, gata de verificat pe proiector. Iar în **Cifre** nu ghicim: vedeți latența reală, timpul de randare și suprapunerea fazelor cu momentele reluate de public. Când o cifră nu e măsurată, aplicația spune deschis că lipsește — nu inventăm rezultate.”
- **Tranziție:** Operatorul revine rapid la `/montaj` (panoul Surse) sau `/livrare` (drepturi).

---

### Secvența 7 — Aplicabilitatea în industrie și drepturile (`3:20 – 3:50`, 30 s)

- **Ce se vede pe ecran:** Panoul **Surse** din `/montaj` (sau **Setări → Starea surselor**) cu sursele sincronizate și etichetele de drepturi (`al nostru`, `cu acord scris`, `material organizator: doar previzualizare`).
- **Ce face Operatorul:** Indică sursele și eticheta de drepturi, arătând că materialul `doar previzualizare` blochează exportul.
- **Ce spune Prezentatorul:**
  > „Greffier se integrează direct în fluxul existent: merge și pe o singură transmisie montată, și pe mai multe camere separate, și pe filmări trimise de pe telefon `[încărcarea live depinde de A12]`. Fiecare sursă poartă eticheta ei de drepturi — materialul fără acord de publicare rămâne blocat la previzualizare. Greffier poate rula 100 % local, pe laptop, iar fiecare clip poartă marcajul *montat automat cu AI*. Pentru un festival sau pentru artiștii Global Records, asta înseamnă conținut de calitate de agenție, livrat în timpul concertului, nu a doua zi.”
- **Tranziție:** Operatorul revine pe `/perete` în ecran complet (`F`) ca fundal vizual puternic pentru încheiere.

---

### Secvența 8 — Încheierea (`3:50 – 4:00`, 10 s)

- **Ce se vede pe ecran:** `/perete` în ecran complet — peretele de clipuri verticale al serii.
- **Ce face Operatorul:** Nu mai mișcă mouse-ul; lasă peretele stabil pe proiector.
- **Ce spune Prezentatorul:**
  > „Ca să meargă la următorul festival ne trebuie un singur cablu din regia de transmisie și un laptop. Greffier face restul, cât încă se cântă. Mulțumim — vă ascultăm întrebările.”

---

## 2. Cele 3 minute de întrebări (după `4:00`)

- **Demonstrație la cerere (dacă motorul live rulează):** Prezentatorul poate spune: *„Dacă vreți să vedeți o decizie concretă, putem deschide orice clip din perete direct în Montaj și vedem cadru cu cadru de ce a fost tăiat așa.”*
- **Operator:** Rămâne pe `/perete` sau `/montaj`, pregătit să apese **Deschide în Montaj** sau să arate `/cifre` ori `DECLARATIONS.md` dacă juriul întreabă de licențe/AI.
- **Două lucruri de spus deschis, dacă se întreabă (din secțiunea 12.3 a planului):**
  1. Scorul este o evaluare transparentă pe 5 criterii, verificată față de momentele reluate de public — nu o „garanție de viralitate”.
  2. La o transmisie deja montată, profilul UGC poate împrumuta cadre de public din aceeași piesă, iar interfața marchează explicit fiecare cadru împrumutat cu ora lui reală.

---

## 3. Ce facem dacă ceva nu răspunde la timp (Plase de siguranță)

| Situație | Semn | Reacție imediată (Operator) | Ce spune Prezentatorul |
|---|---|---|---|
| **Faza sau clipul live întârzie peste `1:05`** | La `1:05` nu a apărut clip nou în Program | Nu așteaptă! Dă clic pe cel mai bun clip deja generat din „Clipurile serii” (pregătit din repetiție) și îl redă imediat. | Continuă firesc: *„Uitați un clip montat automat chiar mai devreme în aceeași seară…”* |
| **Internetul pică sau API-ul Claude e lent** | Procesul `brain` întârzie sau bara de sus arată eroare de rețea | Motorul trece pe modul `local` sau `recorded` (răspunsuri înregistrate); bara de sus afișează clar modul activ. Nu încearcă să repornească serverul pe scenă. | *„Chiar și fără internet, motorul rulează 100% local pe laptop — nu depindem de conexiunea din backstage.”* |
| **Randarea se blochează sau dă `render_busy`** | Clipul rămâne pe `Se randează…` | Nu apasă de două ori. Trece direct la clipurile deja gata din `/perete` și `/livrare`. | Păstrează ritmul spre `/perete` fără să menționeze eroarea decât dacă juriul întreabă. |
| **Telefonul nu se conectează (hotspot / Wi-Fi locație)** | Pagina `/telefon` nu se încarcă pe mobil | Deschide într-un tab pregătit pe laptop `http://127.0.0.1:5173/telefon` într-o fereastră îngustă (390 px) lângă `/montaj` și apasă **Asta!** de acolo. | *„Rețeaua din sală blochează conexiunile locale, așa că vă arăt exact interfața de telefon rulând alături de Montaj.”* |
| **Laptopul sau serverul nu răspunde deloc** | Ecran blocat sau crash total | Comută instant (Cmd+Tab) pe **video-ul demo de rezervă** (înregistrat dimineața, pregătit dinainte în player). | *„Avem înregistrarea capturii live de dimineață — vă arăt exact același flux cap-coadă.”* |

---

## 4. Sumar dependențe rămase de la Cristi (Agent A)

La data scrierii acestui scenariu (blocul B13, după commitul `a9t` pe `origin/work-a`):
- **Funcționează deja în motor:** captura ca live (A1), clip la comandă (A2), sincronizarea pe sunet (A3), secvențe și unghiuri CLIP (A4), bătăi și semnale audio AST (A5), faze cu scor și marcaje `Asta!` (A6), montaj pe bătăi (A7), randare automată 1080×1920 cu verificare (A8/A8U), reîncadrare pe subiect + cameră virtuală + tăieturi line și cine cântă (A9/A9T).
- **Depind încă de Cristi:**
  - **A10:** subtitrări pe vorbă, stiluri multiple aplicate live pe server (`POST /api/clips/<id>/texts`, `/style`).
  - **A11:** chat funcțional pe server (`POST /api/chat`) care reface montajul la cerere.
  - **A12:** încărcarea live de unghiuri noi și filmări de pe telefon (`POST /api/uploads`, `PUT /api/uploads/<id>/file`).
  - **A13:** proba lungă de 60 de minute, `docs/cifre.md`, percentila 90 a latenței, secunde de captură pierdute și suprapunerea măsurată pe o hartă reală a momentelor reluate.
