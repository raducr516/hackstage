# Plan de lucru pe ore pentru HACKSTAGE

Planul acoperă cele 24 de ore de construcție, de sâmbătă 12 decembrie la 10:00 până duminică 13 decembrie la 10:00. E scris pentru felul în care lucrăm: tot codul îl scriu agenții AI, iar oamenii pornesc sesiunile, judecă rezultatul și prezintă. Agentul A este Opus 5.5 pe high sau xhigh și duce partea grea. Agentul B lucrează pe low sau medium, face partea ușoară și e opțional. L-am scris pe 11 decembrie 2026, seara, după ce am recitit planurile din `docs/` (al meu, al lui Codex, al lui Gemini) și regulamentul descărcat din nou azi. Planul se ocupă doar de construcție. Filmările le caută echipa de research, iar planul presupune că sunt pe laptop când se ajunge la teste.

Documentul nu conține cod, comenzi sau prompturi. Regulamentul cere ca proiectul să fie construit la eveniment (art. 5.2), iar pagina concursului spune că putem veni cu ideea, cercetarea și planul de atac. Schemele exacte, comenzile și promptul Redactorului se scriu sâmbătă, după fișele de mai jos.

Dacă ai zece minute, citește secțiunile 1, 3, 4 și tabelul din secțiunea 8.

Cuvinte folosite. *Seara* este o rulare a aplicației pe un concert. *Sursa* este un fișier sau un flux video care intră în aplicație. *Unghiul* este felul cadrului: Larg, Apropiat, Public sau Aerian. *Secvența* este o bucată continuă dintr-o sursă, între două tăieturi ale regiei. *Faza* este un moment care merită clip. *Cadrul* este o bucată din clipul montat. *Montajul* este lista de cadre a unui clip. *Redactorul* este Claude, chemat prin API, care citește jurnalul și judecă fazele. *Ceasul serii* este timpul comun pe care sunt așezate toate sursele. *Copia stabilă* este versiunea care rulează la masă pentru evaluatori; *copia de lucru* e cea în care se construiește.

## 1. Pe scurt

1. Regulamentul s-a schimbat din nou față de copia din 10 decembrie. Predarea se face până duminică la 10:00 fix, deci noi trimitem la 09:15. Echipele pentru demo le alege o echipă de evaluare care trece pe la mese, iar juriul notează doar demo-ul live, inclusiv funcționalitatea. Programul de pe Discord cere o primă versiune gata între 20:00 și 22:00 sâmbătă. Detalii în secțiunea 2.
2. Construim o aplicație de montaj automat pentru concerte, cu nume de lucru „Grefier”. Sursele intră ca și cum concertul ar fi în desfășurare. Aplicația le aliniază pe sunet, împarte transmisia pe unghiuri, urmărește sala și scena, găsește fazele, le dă un scor cu motiv și montează singură clipul vertical, tăiat pe bătăi între unghiuri. Omul aprobă de pe laptop sau de pe telefon și poate cere schimbări în cuvinte.
3. Lucrul e împărțit în 18 blocuri pentru agentul A și 17 pentru agentul B, cu șase puncte de control. La fiecare punct de control există ceva care merge și se poate arăta. Prima versiune completă, de la sursă la clip, e gata la 20:00.
4. Aplicația se construiește în trei trepte: drumul complet până la 20:00, clipul bun și telefonul până la 02:00, dovezile și finisajul până la 05:00. După 05:00 nu mai intră funcții noi. La 08:00 codul îngheață.
5. De la voi am nevoie, până sâmbătă la 09:00, de deciziile din secțiunea 3 și de pregătirile din secțiunea 4. Cea mai importantă pregătire e instalarea lui `ffmpeg-full`: varianta de ffmpeg de pe laptop nu poate scrie text pe imagine.

## 2. Ce s-a schimbat față de planul din 10 decembrie

Regulamentul l-am descărcat din nou pe 11 decembrie. Copia e în [`hackstage-rules-2026-12-11.txt`](hackstage-rules-2026-12-11.txt).

| Subiect | Ce știam pe 10 decembrie | Ce e valabil acum | Urmarea în plan |
|---|---|---|---|
| Predarea (art. 5.5, 2.2) | între 10:00 și 11:00 duminică | până duminică la 10:00, la încheierea construcției; ce vine după termen nu intră în jurizare | îngheț la 08:00, trimitere la 09:15, verificare la 09:30 |
| Selecția pentru demo (art. 5.6) | jurații trec pe la mese | o „Echipă de evaluare intermediară” trece pe la mese și alege treptat, spre termenul de predare; textul spune și „maximum 11 echipe”, și că numărul nu e limitat | copia stabilă merge la masă de la 13:30 sâmbătă până la demo; duminică dimineața cineva treaz stă lângă ea |
| Funcționalitatea (art. 6.2) | urmărită de juriu în timpul lucrului | „demonstrat în demo-ul live” | demo-ul rulează aplicația adevărată, cu trei plase de siguranță |
| Juriul (art. 6.1) | 11 membri | 12 membri | nimic |
| Mâncarea (art. 5.4) | băuturi și gustări asigurate | organizatorul „poate oferi”, fără mese garantate | luați mâncare și apă |
| Repo-ul (art. 5.5) | acces de citire pentru juriu | în plus, proiectul predat rămâne accesibil organizatorului cel puțin 12 luni | repo-ul nu se șterge și nu se mută după concurs |
| Prima versiune | nu exista | programul de pe Discord: gata între 20:00 și 22:00, echipele sunt chemate să o prezinte | punctul de control C3 la 20:00 e construit pentru asta |

Deciziile voastre din 10 și 11 decembrie, care schimbă planul vechi:

| Decizia | Ce înlocuiește | Urmarea în plan |
|---|---|---|
| Nu aducem camere și microfoane; lucrăm pe filmări | vitrina cu camerele pe noi, replica din pitch care devine clip | sursele sunt fișiere redate ca live; partea de captură rămâne aceeași pe care ar folosi-o o cameră |
| Filmările le caută echipa de research în timpul concursului; materialul de la Beach, Please! se poate folosi (ați spus-o pe 11 decembrie) | canalul doi „dacă organizatorul confirmă” și alegerea concertelor dinainte | planul nu alege filmări; spune doar ce le cere construcția (secțiunea 6.7); filmările rămân pe laptop și nu intră în repo |
| Fără camere virtuale; reconstruim evenimentul din ce s-a filmat | camere decupate dintr-un cadru larg | transmisia montată se împarte pe unghiuri după secvențe; unghiuri noi se adaugă prin aliniere pe sunet |
| Contează tăieturile, montajul din mai multe unghiuri, sincronizarea piesei și alegerea fazei; vorbitul nu e obligatoriu | accentul pe vorbe între piese și subtitrări | sincronizarea și montajul pe bătăi vin înaintea subtitrărilor; subtitrările rămân doar pentru vorbă |
| Interfața în stil program de montaj (Premiere) | consola cu jurnal | spațiul de lucru „Montaj” e ecranul principal, după schița `model-1-montaj.png` |
| Tot codul îl scrie AI-ul | roluri A și B pentru oameni | A și B sunt agenți; oamenii au sarcinile din coloana lor |

## 3. Decizii luate în plan, de confirmat până sâmbătă la 09:00

Am ales o variantă pentru fiecare, ca planul să nu aștepte un răspuns. Dacă nu spuneți nimic, rămâne varianta din coloana a doua. Excepția e D8: pentru bani am nevoie de un „da” spus de voi.

| Nr. | Decizia | Varianta din plan | Dacă alegeți altfel |
|---|---|---|---|
| D1 | Limbajul | motorul în Python, interfața în TypeScript; Rust doar ca strat opțional de aplicație de desktop (blocul B14) | nucleul în Rust costă, după estimarea mea, 3-4 ore din timpul lui A; cad chatul prin Redactor, unghiul adăugat și cadrele împrumutate |
| D2 | Numele | „Grefier”, ca în schițe | se schimbă un text în interfață și în README |
| D3 | Modelul Redactorului și banii | `claude-opus-5-5` la evaluare, la repetiții și la demo; răspunsuri înregistrate la dezvoltare; plafon de 60 $ în consola Anthropic și 6 $ pe oră în aplicație | pentru orele în care copia stabilă doar rulează la masă puteți alege Haiku 5.5, mult mai ieftin (0,10 $ față de 4 $ pe milionul de tokeni de intrare), sau răspunsuri înregistrate |
| D4 | Filmările | nu se hotărăsc aici: le aduce echipa de research, iar aplicația le primește prin preseturi | nimic de schimbat în plan |
| D5 | Interfața | schița „Montaj” în stil Premiere; componente shadcn și Watermelon UI, plus un efect sau două din Magic UI | B1 și B4 urmează altă schiță, dacă alegeți alta până la 10:00 |
| D6 | Agenții | A: Opus 5.5 pe high, cu xhigh la blocurile marcate; B: Sonnet 5.5 pe medium sau Opus 5.5 pe low; pe conturi diferite, dacă se poate | cu un singur agent, orarul e cel din secțiunea 14 |
| D7 | Cine prezintă | de hotărât; prezentatorul doarme între 00:30 și 04:00 | |
| D8 | Apeluri plătite către Claude din aplicație, în ziua concursului | aștept un „da”; până atunci aplicația merge pe scorul local, cu motive scrise din șabloane, iar A6 construiește clientul fără să îl cheme | cu „da”, Redactorul rulează în limitele de la D3 |

De ce am schimbat recomandarea la D1. Azi am recomandat nucleu în Rust și un proces Python pentru AI. După ce am pus tot lucrul pe ore, am renunțat la nucleul în Rust din trei motive. Sursele sunt fișiere redate ca live, deci decodarea, tăierea și encodarea le face ffmpeg, iar codul nostru nu atinge cadre la rezoluție mare. Fiecare rundă de erori de compilare costă timp și credite, iar prima versiune trebuie arătată la 20:00. Părțile de AI (CLIP, AST, beat_this, Whisper) sunt oricum în Python. Rust rămâne acolo unde nu poate bloca nimic: fereastra de aplicație de desktop din jurul aceleiași interfețe, făcută cu Tauri, dacă la 05:15 totul e verde.

## 4. Înainte de sâmbătă, ora 10:00

Sunt unelte, modele și conturi. Niciun rând de cod al proiectului nu se scrie înainte de 10:00.

1. Instalați `ffmpeg-full` cu Homebrew. Varianta `ffmpeg` de pe laptop nu are libass și nici drawtext, deci nu poate pune text sau subtitrări pe imagine. După instalare verificați că are filtrul `subtitles` și encoderul `h264_videotoolbox`. Pachetul nu se leagă în PATH; aplicația îl va căuta la calea lui din Homebrew.
2. Descărcați modelele în cache-ul obișnuit, cu programele bibliotecilor, fără cod de-al nostru: AST antrenat pe AudioSet (sunetele sălii), beat_this (bătăi), RT-DETRv2 R18 (oameni în imagine), Whisper large-v3-turbo în varianta MLX (vorbă). CLIP ViT-L/14 e deja pe laptop.
3. Încălziți cache-urile de pachete, ca instalarea de sâmbătă să nu depindă de internetul sălii: un mediu Python de probă cu `uv` în care instalați lista din secțiunea 6.4, apoi îl ștergeți; un proiect Vite de probă pentru npm, apoi îl ștergeți; browserul Chromium pentru Playwright.
4. Filmările nu țin de acest plan. Le aduce echipa de research, iar planul presupune că, la primul test cu video (A1, la 10:40), există pe laptop cel puțin o filmare. Ce le cere construcția e în secțiunea 6.7.
5. Dacă răspunsul la D8 e da, faceți o cheie API nouă pentru aplicație, cu limită de cheltuială pusă în consola Anthropic. O puneți în `.env` abia sâmbătă.
6. Pregătiți conturile Claude Code pentru A și B și, dacă aveți, un cont de rezervă. Regulamentul permite orice unealtă AI pe conturi proprii (art. 5.3).
7. Laptopul: e un MacBook Air M5 cu 24 GB, fără ventilator, deci la sarcină continuă încetinește. Puneți-l pe ceva care lasă aer sub el. Are 90 GB liberi, de ajuns. Amânați actualizările de sistem și porniți „Nu deranja”.
8. În bagaj: încărcătoare, prelungitor, adaptor pentru proiector, căști (clipurile se judecă și după sunet), telefonul cu internet mobil pentru hotspot, mâncare și apă.
9. Dacă vreți fereastra de desktop de la D1, instalați `rustup` diseară. Altfel nu e nevoie de Rust.
10. De întrebat la check-in: cum se predă proiectul și ce conturi primesc acces la repo; ce rezoluție și ce intrare are proiectorul și dacă sunetul laptopului se aude în sală; dacă putem ține laptopul pe hotspotul nostru; ce materiale sunt „indicate” pentru eveniment; dacă video-ul demo predat poate arăta filmările folosite la eveniment.

## 5. Ce construim

### 5.1 Aplicația

Sursele unui concert intră în laptop și sunt tratate ca un concert în desfășurare: aplicația vede doar ce s-a întâmplat până „acum”. Din ele scoate, fără om, clipuri verticale de 10-35 de secunde cu fazele serii.

Interfața are patru spații de lucru, ca într-un program de montaj, și o pagină de telefon:

- Montaj: sursele sincronizate, monitorul de program cu clipul 9:16, tabelul „De ce așa” cu motivul fiecărei tăieturi, lista clipurilor serii și cronologia cu pistele pe unghiuri.
- Detectare: semnalele sălii și ale scenei, curba de potențial viral, jurnalul serii, fazele în așteptare.
- Subtitrări: textele de pe clip, corectarea pe loc, cele două stiluri puse alături.
- Livrare: coada de clipuri pe stări, drepturile fiecăruia, kitul serii, codul QR pentru telefon.
- Telefonul: clipurile gata, aprobare dintr-o atingere, butonul „Asta!” și chatul cu editorul.

### 5.2 Trei feluri de intrare, un singur motor

| Intrarea | Ce e | Ce face aplicația cu ea |
|---|---|---|
| Transmisie montată | un singur fișier sau flux în care regia festivalului a ales deja câte o cameră pe rând; așa sunt concertele publicate de festivaluri | găsește tăieturile regiei, pune fiecare secvență pe pista unghiului ei (Larg, Apropiat, Public, Aerian) și montează din ele |
| Camere separate | 2-4 fișiere sau fluxuri care au filmat același moment, fiecare cu sunetul ei | le aliniază pe sunet și alege, la fiecare bătaie, unghiul în care subiectul se vede cel mai bine |
| Unghi adăugat | un clip scurt al aceluiași moment, venit din altă parte | îl așază pe ceasul serii prin aliniere pe sunet și îl folosește acolo unde acoperă faza |

Toate trei ajung în același loc: intervale de acoperire pe ceasul serii, fiecare cu sursa, unghiul, decalajul și încrederea lui. Montajul alege din intervalele care acoperă clipa respectivă.

La transmisia montată există, în fiecare clipă, o singură imagine reală. Ca să avem între ce alege, montajul poate împrumuta cadre de public, largi sau aeriene din același cântec, de la cel mult 90 de secunde distanță. Un cadru apropiat, în care se văd buzele artistului, nu se mută niciodată în timp. Fiecare împrumut apare în tabelul „De ce așa” cu ora lui reală, iar profilul are un comutator care îl oprește.

### 5.3 Cele trei trepte

| Treapta | Termen | Ce merge la capătul ei |
|---|---|---|
| 1. Drumul complet | sâmbătă, 20:00 | surse ca live, sincronizare, secvențe pe unghiuri, semnale și jurnal, fază cu scor și motiv, montaj pe bătăi, clip vertical cu marcaj AI, aprobare în spațiul Montaj |
| 2. Clipul bun și telefonul | duminică, 02:00 | decupajul urmărește subiectul, texte și două stiluri, telefonul cu „Asta!”, chatul, surse separate, unghi adăugat, spațiile Detectare, Subtitrări și Livrare |
| 3. Dovezi și finisaj | duminică, 05:00 | rulare lungă fără oprire, cifre măsurate, peretele de clipuri, reparațiile de calitate |

Între 05:00 și 08:00 se întărește demo-ul și se repetă. Între 08:00 și 09:15 se pregătește predarea.

### 5.4 Unde e în plan fiecare lucru cerut

| Ce ați cerut | Blocuri |
|---|---|
| sincronizarea piesei pe toate filmările | A3, A12, B2 |
| reconstruirea evenimentului din ce s-a filmat | A4 (secvențe pe unghiuri), A12 (unghi adăugat), B11 |
| alegerea fazei care poate fi virală, cu scor și motiv | A4, A5, A6, B5, B10 |
| tăieturi pe bătăi și un clip din mai multe unghiuri | A7, A8, A12, B4, B6 |
| clip vertical care ține subiectul în cadru | A9 |
| aspectul clipului hotărât de noi, pe profil de client | A10, B9 |
| subtitrări și corectarea lor | A10, B9 |
| chat în care spui ce vrei la clip | A11, B8 |
| aprobare pe telefon și butonul „Asta!” | A6, B5, B8 |
| fără oprire | A1, A13 |
| cât consumă API-ul | A6, A13, B12 |
| interfață în stil program de montaj | B1, B4, B6 |

### 5.5 Ce nu construim în cele 24 de ore

Postarea directă prin API-urile TikTok și Instagram, mai multe scene urmărite în paralel, memoria de turneu, generarea de imagini sau voci cu AI, separarea sunetului pe instrumente, subtitrări pe versurile cântate, conturi de utilizator. Dacă un jurat întreabă, răspunsul e în planul din 10 decembrie, secțiunea 12.

## 6. Arhitectura fixată

### 6.1 Procesele

Totul rulează pe laptop. Fiecare rând e un proces separat, pornit și urmărit de un supraveghetor.

| Procesul | Ce face | Ce nu are voie |
|---|---|---|
| captura | câte un ffmpeg pe sursă: scrie arhiva pe disc, o copie mică pentru analiză și pentru afișare, sunetul pentru analiză; ține indexul segmentelor | să aștepte după altcineva |
| analiza | secvențe și unghiuri, semnale video și audio, bătăi, oameni în imagine, jurnalul | să citească arhiva la rezoluție mare |
| creierul | declanșarea fazelor, Redactorul, starea fazelor, montajul | să blocheze captura sau analiza cât așteaptă un răspuns |
| randarea | o coadă cu un singur clip în lucru: tăiere, decupaj, text, verificare | să pună în coadă un fișier neverificat |
| serverul | API-ul, WebSocket-ul, fișierele pentru interfață și telefon | să țină stare proprie: totul e în baza de date |

Starea stă într-o bază SQLite în mod WAL. Procesele scriu rânduri, serverul le urmărește și le împinge interfeței. Nu avem broker de mesaje.

```mermaid
flowchart LR
  S["Surse: fisiere redate ca live"] --> C["Captura: arhiva, copie mica, sunet"]
  C --> A["Analiza: secvente, unghiuri, semnale, batai"]
  A --> J["Jurnalul serii"]
  J --> F["Creierul: faze cu scor si motiv"]
  R["Redactorul, prin API"] <--> F
  T["Telefonul: Asta! si chat"] --> F
  F --> M["Montajul pe batai"]
  C --> M
  M --> X["Randarea si verificarea"]
  X --> Q["Coada de clipuri"]
  Q --> I["Spatiul Montaj"]
  Q --> T
```

### 6.2 Dosarele proiectului de concurs

Proiectul se face într-un dosar nou, de exemplu `~/hackstage/grefier`, în afara lui `~/auto-director`. Numele din cod sunt în engleză, textele din interfață și documentele în română.

| Cale | Ce conține | Cine scrie |
|---|---|---|
| `engine/capture`, `sync`, `shots`, `signals`, `journal`, `moments`, `edit`, `render`, `queue`, `chat`, `profiles`, `core` | motorul, câte un modul pe responsabilitate | A |
| `engine/tests` | testele motorului | A |
| `web/` | interfața (Vite, React, TypeScript, Tailwind) și pagina de telefon | B |
| `fixtures/` | câte un exemplu valid din fiecare obiect al contractului | A |
| `tools/` | testul scurt, evaluarea, verificările de predare | A |
| `data/` | ce produce fiecare copie când rulează: arhive, clipuri, baza de date; ignorat de git | nimeni nu îl urcă |
| `presets/` | preseturile serilor: surse, unghiuri, drepturi, poziții de pornire, viteză; fără fișiere video | A |
| `profiles/` | cele două profiluri, ca fișiere de date | A; zonele rezervate le scrie B |
| `~/hackstage-date/`, în afara repo-ului | filmările, probele, fișierul de adevăr, răspunsurile înregistrate; un singur dosar pentru toate copiile | oamenii, B0, B3, A6 |
| `docs/` | acest plan, regulamentul, schițele, apoi `cifre.md` și `date.md` | B, oamenii |
| `CONTRACT.md`, `STATE-A.md`, `STATE-B.md`, `DECLARATIONS.md`, `README.md` | înțelegerea dintre module, starea lucrului fiecărui agent (în fișe scrie simplu `STATE.md`), declarațiile cerute de art. 5.2, prezentarea proiectului | A scrie contractul; fiecare agent își scrie starea |
| `run`, `smoke` | pornirea într-o comandă; testul scurt | A |

### 6.3 Contractul, în cuvinte

Forma exactă o scrie A în blocul A0, în `CONTRACT.md`. Aici e doar ce trebuie să conțină fiecare obiect.

- Sursa: identificator, nume, felul intrării (fișier, dispozitiv, adresă de flux), unghiul declarat sau „transmisie”, eticheta de drepturi, poziția de pornire, decalajul față de ceasul serii, încrederea și starea sincronizării (caută, prinsă, pierdută), regiunile de evitat din imagine (banda promoțională de jos, logoul din colț), starea capturii.
- Segmentul: sursa, numărul, începutul și sfârșitul pe ceasul serii, fișierul.
- Secvența: sursa, începutul, sfârșitul, unghiul, încrederea, miniatura. Secvențele sunt intervalele de acoperire din care alege montajul.
- Linia de jurnal: timpul, tipul (sunet, muzică, scenă, vorbă, marcaj, sistem), sursa sau unghiul, textul scurt, valorile, încrederea. Jurnalul doar crește.
- Faza: identificator stabil, tipul, începutul, vârful, sfârșitul, starea (detectată, în așteptare, gata, montată, expirată, lăsată), subiectul, scorul pe cinci părți, încrederea, motivul într-o propoziție, textul de sus, textul de postare, semnalele de siguranță, originea (Redactor, local, marcaj, chat).
- Profilul: regulile de montaj (ponderile scorului, pragul, lungimile, cadre împrumutate sau nu) și stilul (fonturi, culori, banda cu numele, zonele rezervate, textul marcajului). Schimbarea stilului reface doar stratul de text. Schimbarea regulilor reface montajul.
- Montajul: faza, profilul, tempo, capetele clipului, sursa de sunet și lista de cadre. Fiecare cadru are sursa, începutul și sfârșitul pe ceasul serii, unghiul, durata în bătăi, dacă e împrumutat, traiectoria decupajului, vizibilitatea și motivul.
- Clipul: faza și montajul din care vine, profilul și stilul, fișierele (curat, final, poster), starea (se randează, gata, de văzut, aprobat, respins, trimis), eticheta de drepturi, textele care se pot corecta, timpii măsurați.
- Datele pentru interfață, fixate tot în contract: bătăile și tempoul, seriile de semnale și curba de potențial, cererea și răspunsul din chat, costul și plafonul, starea proceselor, cifrele serii.

Convenția de timp: timpul serii este timpul sursei plus decalajul ei. O sursă căreia îi lipsesc primele 1,37 secunde are decalajul +1,37.

Etichetele de drepturi: „al nostru”, „cu acord scris”, „material organizator: doar previzualizare”. A treia blochează descărcarea și partajarea și pune un colț cu „folosit doar la HACKSTAGE” pe clip.

### 6.4 Componente și licențe

Lista e cea din planul din 10 decembrie, adusă la zi. B verifică fiecare licență din metadatele pachetului în blocul B12, iar ce nu corespunde se înlocuiește.

| Rol | Componenta | Licența | Observații |
|---|---|---|---|
| captură, tăiere, randare | FFmpeg, varianta `ffmpeg-full` 9.1 din Homebrew | GPL-3.0; îl folosim ca program separat | cu libass și encoderul hardware al Mac-ului |
| limbaj și server | Python 3.11, FastAPI, uvicorn, pydantic, SQLite | PSF, MIT, BSD, MIT, domeniu public | Python 3.11 e versiunea pe care a mers deja torch pe acest laptop |
| calcul | numpy, scipy, soundfile | BSD | |
| modele | PyTorch, transformers | BSD-3, Apache-2.0 | rulează pe GPU-ul Mac-ului |
| unghiul cadrului | CLIP ViT-L/14 | MIT | la testul din 11 decembrie a nimerit unghiul în 80-85% din secvențe |
| sunetele sălii | AST antrenat pe AudioSet | BSD-3 | urale, aplauze, cântat, vorbire, muzică |
| bătăi | beat_this | MIT, cod și modele | fără madmom, care are modele doar pentru uz necomercial |
| oameni în imagine | RT-DETRv2 R18 | Apache-2.0 | fără Ultralytics YOLO, care e AGPL-3.0 |
| vorbă în text | Whisper large-v3-turbo prin mlx-whisper | MIT | doar pe porțiunile vorbite |
| Redactor | Claude, prin SDK-ul `anthropic` | serviciu plătit, pe cont propriu | cheia stă doar în `.env` |
| interfață | React, Vite, TypeScript, Tailwind, shadcn/ui, Watermelon UI, Magic UI, hls.js, zustand, lucide | MIT, cu excepția TypeScript și hls.js (Apache-2.0) și lucide (ISC) | din lista de pe Discordul concursului |
| fonturi | Archivo | OFL | are diacriticele românești; se verifică în A10 |
| teste de interfață | Playwright | Apache-2.0 | capturi la rezoluția proiectorului |
| opțional | Tauri (MIT sau Apache-2.0), un model mic imagine-text rulat local | de verificat la alegere | doar după 05:15, dacă totul e verde |

Demucs nu intră în proiect: nu avem nevoie de separare pe instrumente, iar ponderile lui sunt antrenate pe un set de date cu licență de cercetare.

### 6.5 Valori fixe

Agenții le iau de aici și nu le schimbă fără o linie în `STATE.md`.

- Clipul: 1080 × 1920, 30 de cadre pe secundă, H.264 și AAC, între 10 și 35 de secunde (profilul Label 15-35, profilul UGC 10-25).
- Segmentele arhivei: în jur de 2 secunde, decodabile independent. Copia mică: 640 de pixeli lățime, 25 de cadre pe secundă. Sunetul de analiză: 16 kHz, mono.
- Analiza video: 4 cadre pe secundă pe copia mică. Detecția de oameni: un cadru pe secundă continuu și 5 pe secundă doar pe fereastra clipului.
- Întârzieri: jurnalul la cel mult 15 secunde în urma prezentului; clipul gata la cel mult 90 de secunde după sfârșitul fazei, cu ținta de 60.
- Timpul de lucru pe un clip de 20 de secunde: cel mult 35 de secunde pentru un clip nou (tăiere și lipire 20, reîncadrare 8, strat de text 7); cel mult 8 secunde pentru schimbarea stilului sau a unui text; cel mult 30 de secunde pentru o re-tăiere cerută în chat.
- Duratele din fișe (expirări, ritmul apelurilor, ferestre de analiză) se măsoară pe ceasul serii, deci la viteză ×4 trec de patru ori mai repede. Excepție fac limitele de așteptare a rețelei, care sunt timp real.
- Sincronizarea: eroare de cel mult 40 de milisecunde, cu ținta de 20. Tăieturile cad pe bătaie, cu toleranța unui cadru.
- Scorul: 25 de puncte pentru primele două secunde, 25 pentru forța momentului, 20 pentru cât se înțelege fără context, 15 pentru reacția sălii, 15 pentru calitatea imaginii și a sunetului. Încrederea e separată, între 0 și 1. Un clip cu scor de cel puțin 70 și încredere de cel puțin 0,6 intră în coadă ca „gata”; sub aceste praguri intră ca „de văzut”. Fazele cu scor sub 50 nu se montează.
- Fiecare clip poartă textul „montat automat cu AI”, în imagine și în textul de postare (art. 9.2).
- Către Redactor pleacă doar text: jurnalul, candidații, consemnele. Imaginea și sunetul nu pleacă din laptop.
- Interfața e în română, cu virgulă zecimală și ore în format 21:39:52.
- Niciun fișier video sau audio, nicio cheie și niciun răspuns înregistrat nu intră în git. Un test din A0 păzește regula.
- Agenții nu deschid `~/auto-director`, ramura `macheta-watermelon` sau dosarele `design/`. Din proiectul vechi folosesc doar documentele copiate în `docs/`.

Pragurile din fișe (de exemplu încrederea minimă la sincronizare) sunt valori de pornire. Se reglează pe date și se notează în `STATE.md`.

### 6.6 Situații pe care testele trebuie să le prindă

| Situația | Ce se așteaptă | Blocul care o testează |
|---|---|---|
| sursă cu număr variabil de cadre, în AV1 sau fără sunet | refuzată la pornire, cu mesaj limpede | A1 |
| lumini stroboscopice | nu apar tăieturi false și nici faze din fulgere | A4, A6 |
| porțiune fără ritm (vorbă, pauză între piese) | marcată „fără ritm”; montajul taie pe secunde și pe granițe de secvență | A5, A7 |
| fază la marginea înregistrării, sau două faze suprapuse | fereastra se scurtează; fazele se unesc | A6, A7 |
| Redactorul întârzie, lipsește, refuză sau trimite timpi greșiți | decizia locală merge mai departe; nimic nu se taie din date nevalidate | A6 |
| o sursă cade în timpul serii | acoperirea ei se oprește, restul merge, golul e în jurnal | A1, A12, A13 |
| banda promoțională sau logoul din sursă | rămân în afara decupajului sau sub banda șablonului | A9, A10 |
| text lung sau cu diacritice | se rupe pe rânduri și se vede corect | A10 |

### 6.7 Ce le cere construcția de la filmări

Filmările le aduce echipa de research, iar planul nu îi face programul. Construcția are nevoie doar de următoarele, în dosarul `~/hackstage-date/`:

- de la primul test cu video (A1): o filmare de concert de câteva minute, montată din mai multe unghiuri, cu sunet;
- pentru probe (B0): oamenii spun din ce filmare și de la ce minut se taie proba de 3 minute și proba de 10 minute. Proba de 3 minute conține o fază limpede, cu cel puțin un minut de concert înaintea ei;
- pentru proba lungă (A13): filmări care adunate au cel puțin 60 de minute;
- pentru A12: material cu surse cu adevărat separate ale aceluiași moment. Fără el, blocul își testează doar mecanica, cum scrie în fișă.

Orice format e bun la intrare. Unealta de pregătire scrisă în B0 convertește filmarea în H.264 cu AAC și număr constant de cadre, o verifică și îi face presetul.

## 7. Cum lucrează agenții

### 7.1 Un bloc, o sesiune

Fiecare bloc din secțiunile 9 și 10 se execută într-o sesiune nouă de Claude Code. Contextul rămâne mic, deci sesiunea costă mai puțin și greșește mai rar. Omul pornește sesiunea cu trei lucruri: identificatorul blocului, calea acestui plan și cerința de a citi întâi fișierele de stare și `CONTRACT.md`. La 10:00, oamenii scriu răspunsurile la D1-D8 în capul fișierului `STATE-A.md`.

La începutul blocului, agentul citește secțiunile 3, 6 și 7 din plan, fișa blocului și secțiunile pe care fișa le numește, cele două fișiere de stare și `CONTRACT.md`. Nu citește alte fișe.

La sfârșitul blocului, agentul:

1. rulează testele blocului și testul scurt;
2. scrie în `STATE.md` ce merge, ce nu merge, cifrele măsurate, cum se pornește și ce a amânat;
3. face commit și împinge ramura;
4. se oprește. Nu începe blocul următor în aceeași sesiune.

Fiecare fișă are o linie „Gata când” cu lucruri care se pot observa sau măsura. Agentul scrie întâi testul care verifică acea linie, apoi codul. La blocurile care produc imagine, agentul extrage o planșă cu câte un cadru din fiecare bucată a clipului și se uită la ea înainte să declare blocul gata. Planșele se fac la rezoluție mică și, pe cât se poate, din cadre cu scena, fără fețe din public în prim-plan (art. 9.5).

### 7.2 Ora de oprire

Fiecare bloc are o oră de sfârșit. Dacă la acea oră linia „Gata când” nu e îndeplinită, agentul mai are 15 minute. După ele aplică varianta redusă din linia „Dacă întârzie”, notează în `STATE.md` ce a rămas și predă. Orarul nu are nicio oră liberă. Rezerva vine din punctele de control, din blocurile elastice A11 și A12 și din variantele reduse.

### 7.3 Două copii și două ramuri

- `main` este copia stabilă. Se schimbă doar la punctele de control, după ce testul scurt trece, și primește o etichetă (`c1` până la `c6`, cu `c5b` la 02:45, apoi `final`). Din ea rulează aplicația de la masă.
- A lucrează pe ramura `work-a`, B pe `work-b`, în două dosare separate (worktree). B nu modifică `engine/`, A nu modifică paginile din `web/`. `CONTRACT.md` îl schimbă doar A și anunță schimbarea în fișierul lui de stare.
- B nu așteaptă punctele de control ca să vadă lucrul lui A. La începutul fiecărui bloc, B aduce în ramura lui ultima stare a ramurii `work-a` și își leagă interfața la serverul copiei lui A, la portul notat în `STATE-A.md`. Când serverul lui A e oprit, B lucrează pe exemple.
- Fiecare agent își scrie starea în fișierul lui, `STATE-A.md` sau `STATE-B.md`, ca să nu apară conflicte la unire. Unde o fișă spune `STATE.md`, e vorba de fișierul agentului care lucrează.
- La fiecare punct de control, A unește cele două ramuri în `main`. Conflictele le rezolvă A.
- Fiecare copie are propriul `data/`, propriul mediu și propriul port. Filmările, probele, fișierul de adevăr și răspunsurile înregistrate stau în `~/hackstage-date/`, un singur dosar pentru toate copiile.
- Copia stabilă nu se oprește pentru lucru. Cât nu se uită nimeni, Redactorul ei merge pe răspunsuri înregistrate (D3).

### 7.4 Testul scurt

Același la fiecare punct de control, pornit cu `smoke`. Redă proba de 3 minute la viteză de patru ori mai mare, plus un extras de 30 de secunde cu două surse decalate, făcut în A3 din probă și dintr-o copie a ei decalată. Verifică ce există la acel moment al zilei: de la C1 că sursele sunt indexate, că decalajul e găsit și că un clip făcut la comandă trece verificarea; de la C2 că apare cel puțin o fază în fereastra notată de om; de la C3 că faza ajunge singură clip în coadă, la 1080 × 1920, cu sunet, cu durata între 10 și 35 de secunde. Durează sub două minute și rulează pe răspunsuri înregistrate. Testul crește odată cu aplicația: A3 îi adaugă verificările de la C1, A6 pe cele de la C2, A8 pe cele de la C3, iar blocurile de după își adaugă fiecare verificarea lui.

### 7.5 Ce face fiecare agent când se blochează

Dacă un test pică de trei ori la rând din același motiv, agentul se oprește din încercat variante, scrie cauza presupusă în `STATE.md` și trece la varianta redusă. Dacă lipsește o decizie care e a oamenilor (un prag de gust, alegerea unei faze, bani), pune întrebarea într-o singură linie și continuă cu ce nu depinde de răspuns.

### 7.6 Skilluri și unelte

A încarcă skillul `claude-api` înainte de blocul A6 și scrie clientul Redactorului după documentația de acolo, fără să ghicească numele din SDK. B încarcă skillurile de design înainte de orice pagină și `dataviz` înainte de grafice. Un bloc se execută pas cu pas în sesiunea lui, cu skillul `executing-plans`. Varianta cu câte un subagent pe fiecare pas nu se folosește, fiindcă arde credite. Amândoi rulează cu permisiuni largi doar în dosarul proiectului.

### 7.7 Ce fac oamenii

Oamenii nu scriu cod. Echipa de research aduce filmările (secțiunea 6.7). Ceilalți pornesc sesiunile la orele din tabel, se uită la fiecare punct de control, judecă clipurile pe telefon cu căștile pe urechi, aleg faza de demo, vorbesc cu evaluatorii și cu organizatorul, repetă prezentarea și predau. Unul dintre ei e treaz în orice moment și stă lângă laptop (art. 12.1). În tabelul de mai jos, Omul 1 este cel care prezintă.

## 8. Orarul pe ore

Blocurile sunt descrise în secțiunile 9 (agentul A) și 10 (agentul B). C1-C6 sunt punctele de control din secțiunea 11.

### Sâmbătă, 12 decembrie

| Ora | Agentul A | Agentul B | Oamenii |
|---|---|---|---|
| 08:00-10:00 | | | check-in între 08:00 și 09:30, instalare la masă, verificarea internetului și a hotspotului, întrebările din secțiunea 4; deschiderea între 09:30 și 10:00 |
| 10:00-11:00 | A0 Pornirea, până la 10:40; apoi A1 Captura ca live | B0 Scheletul interfeței și probele, până la 10:45; apoi B1 Spațiul Montaj | creează dosarul gol și repo-ul privat, copiază în `docs/` planul, regulamentul și schițele, scriu răspunsurile la D1-D8, spun din ce filmare și de la ce minut se taie probele, pornesc cele două sesiuni |
| 11:00-12:00 | A1 până la 11:35; apoi A2 Clip la comandă | B1 | Omul 2 notează pe hârtie proba de 3 minute: fiecare tăietură cu unghiul ei, fazele bune, tempoul |
| 12:00-13:00 | A2 până la 12:15; apoi A3 Sincronizarea pe sunet | B1 până la 12:30; apoi B2 Date vii | foaia cu proba e gata la 12:30; masa, pe rând |
| 13:00-14:00 | A3 până la 13:15; C1 până la 13:30; apoi A4 Secvențe, unghiuri, semnale video | B2 până la 13:15; C1 până la 13:30; apoi B3 Adevărul de referință | C1: se uită la sursele sincronizate și la clipul făcut la comandă; copia stabilă pornește la masă |
| 14:00-15:00 | A4 până la 14:45; apoi A5 Semnale audio, bătăi, jurnal | B3 până la 14:30; apoi B4 Cronologia | se uită la filmările disponibile și notează fazele bune, cu ora |
| 15:00-16:00 | A5 până la 15:45; apoi A6 Fazele și Redactorul | B4 | dacă D8 e da, pun cheia API în `.env` și verifică plafonul din consolă, înainte de 15:45 |
| 16:00-17:00 | A6 | B4 până la 16:30; apoi B5 Cartonașul fazei | |
| 17:00-18:00 | C2 până la 17:15; apoi A7 Montajul pe bătăi | C2 până la 17:15; apoi B6 Program și „De ce așa” | C2: citesc motivele și scorurile primelor faze și spun dacă seamănă cu ce au notat ei |
| 18:00-19:00 | A7 până la 18:45; apoi A8 Randarea montajului | B6 | masa, pe rând; Omul 1 pregătește textul de un minut |
| 19:00-20:00 | A8 până la 19:30; apoi C3 | B7 Verificarea pe ecran mare, până la 19:30; apoi C3 | C3: se uită la primul clip pe telefon, cu sunet; hotărăsc ce arată la prima versiune |
| 20:00-21:00 | A9 Reîncadrarea pe subiect | B8 Pagina de telefon | prezintă prima versiune când sunt chemați, de pe copia stabilă |
| 21:00-22:00 | A9 până la 21:30; apoi A10 Stiluri, texte, subtitrări | B8 până la 21:45; apoi B9 Spațiul Subtitrări | prima versiune, dacă n-au fost chemați încă |
| 22:00-23:00 | A10 până la 22:45; apoi C4 | B9 până la 22:45; apoi C4 | C4: scriu lista de defecte ale clipului, cel mult zece, în ordinea în care strică; notează două momente de căutat în proba de 10 minute, cu intervalul lor, pentru A11 |
| 23:00-00:00 | A11 Chatul și re-tăierile | B10 Spațiul Detectare | aleg pe telefon mărimile și culorile celor două stiluri; încearcă telefonul cap-coadă |

### Duminică, 13 decembrie

| Ora | Agentul A | Agentul B | Oamenii |
|---|---|---|---|
| 00:00-01:00 | A11 până la 00:30; apoi A12 Surse separate și unghi adăugat | B10 până la 00:30; apoi B11 Livrare, setări, „Adaugă un unghi” | la 00:30, Omul 1 se culcă; Omul 2 pornește sesiunile |
| 01:00-02:00 | A12 | B11 | |
| 02:00-03:00 | C5 până la 02:15; apoi A13 Fără oprire, proba lungă, cifre | C5 până la 02:15; apoi B12 Cifre, README, declarații | C5; la 02:45, după eticheta `c5b`, Omul 2 pornește proba lungă pe copia stabilă |
| 03:00-04:00 | A13 până la 03:45; apoi A14 Reparațiile de calitate | B12 până la 03:45; apoi B13 Prezentarea și peretele de clipuri | între 03:15 și 03:45, Omul 2 se uită pe telefon la clipurile probei lungi și scrie lista de defecte pentru A14 |
| 04:00-05:00 | A14 | B13 | la 04:00, Omul 1 se trezește și preia; Omul 2 doarme până la 06:30 |
| 05:00-06:00 | C6 până la 05:15; apoi A15 Întărirea pentru demo | C6 până la 05:15; apoi B14 Finisajul pe proiector | C6: Omul 1 hotărăște ce intră în demo și alege presetul; de aici nu mai intră funcții noi |
| 06:00-07:00 | A15 până la 06:30; apoi A16 Repetiții | B14 până la 06:30; apoi B15 Video-ul demo | de la 06:30 sunt amândoi; prima repetiție cronometrată, înregistrată pentru video-ul demo |
| 07:00-08:00 | A16 | B15 | repetițiile a doua și a treia; la 07:30 înregistrarea de rezervă |
| 08:00-09:00 | îngheț la 08:00; A17 Predarea | B16 Documentele finale | citesc README și declarațiile; dau acces la repo conturilor primite |
| 09:00-10:00 | A17 până la 09:15 | B16 până la 09:15 | trimit la 09:15; la 09:30 deschid linkurile dintr-un cont străin; rezervă până la 10:00 |
| 10:00-11:00 | | | anunțul echipelor pentru demo; copia stabilă merge la masă; o repetiție la rece |
| de la 11:00 | | | demo: 4 minute, apoi 3 minute de întrebări |

## 9. Fișele agentului A

Fiecare fișă spune ce predă blocul, cum se face, când e gata și ce se taie dacă întârzie. Pașii sunt în ordinea de lucru. Testele din „Gata când” se scriu înaintea codului.

### A0. Pornirea

10:00-10:40 · efort high · tot proiectul

Predă: scheletul proiectului, contractul scris, exemplele, profilurile minime și un server care răspunde cu exemplele, ca B să aibă pe ce lucra la 10:45.

Cum:
1. Omul creează dosarul gol și repo-ul privat. Primul commit conține doar `docs/` cu planul, regulamentul și schițele.
2. `.gitignore` pentru `data/`, `.env`, fișiere video și audio, medii virtuale, `node_modules`. Un test care pică dacă lista de fișiere urmărite de git conține video, audio sau ceva ce arată a cheie.
3. Proiect Python 3.11 cu `uv`, pachetul `engine` cu modulele din 6.2, goale. Dependențele grele (torch, transformers) se instalează acum, în fundal, cât se scrie contractul.
4. `CONTRACT.md`: ceasul serii și convenția de semn, obiectele din 6.3 cu câmpurile și stările lor, datele pentru interfață, numele evenimentelor trimise pe WebSocket, forma erorilor.
5. `fixtures/`: 3 surse, 12 secvențe, 40 de linii de jurnal, 2 faze, un montaj cu 8 cadre, 3 clipuri și câte un exemplu mic pentru bătăi, semnale, chat, cost, starea proceselor și cifre. Un test validează exemplele pe schemele din cod, ca exemplele să nu rămână în urma contractului.
6. `profiles/`: profilurile Label și UGC, deocamdată doar cu regulile de montaj (ponderi, prag, lungimi, cadre împrumutate sau nu). Stilul îl adaugă A10.
7. Serverul: starea de sănătate, starea întreagă citită din exemple (în „mod exemplu”) și un WebSocket care redă evenimentele din exemple.
8. `STATE-A.md` și `STATE-B.md` cu rubricile din 7.1, `DECLARATIONS.md` cu primele rânduri, scripturile `run` și `smoke` (deocamdată doar pornesc serverul și rulează testele). Ramura se împinge imediat, ca B să o poată aduce la el.

Gata când:
- `run` pornește serverul, iar starea de sănătate răspunde;
- testele trec: scheme, exemple, igiena repo-ului;
- B deschide `CONTRACT.md` și `fixtures/` și are tot ce îi trebuie pentru B1.

Dacă întârzie: exemple doar pentru surse, secvențe, faze, montaj și clipuri; celelalte se adaugă în blocul care produce datele, iar contractul le descrie oricum de acum.

### A1. Captura ca live

10:40-11:35 · efort high · `engine/capture`, `engine/core`

Predă: o seară pornită din 1-4 surse, fiecare cu procesul ei de ffmpeg, și indexul segmentelor pe ceasul serii.

Cum:
1. Intrarea se descrie prin fel (fișier, dispozitiv, adresă de flux), adresă și poziție de pornire. Azi se implementează fișierul; celelalte două trec prin aceeași comandă, cu alt argument de intrare. O sursă poate fi doar sunet, cum e mixul de la pupitru.
2. La pornire, sursa e verificată. O sursă video are H.264 cu număr constant de cadre și are sunet; o sursă de sunet are doar sunet. Altfel e refuzată cu un mesaj care spune ce lipsește și trimite la unealta de pregătire din B0.
3. Un proces ffmpeg pe sursă citește în ritm real, sau de patru ori mai repede pentru teste, și scrie trei lucruri: arhiva (copie fără recodare, în segmente independente), copia mică (640 de pixeli, 25 de cadre pe secundă, segmente de o secundă, redabilă în browser) și sunetul de analiză (16 kHz, mono, bucăți de 2 secunde).
4. Indexatorul urmărește ce apare pe disc și scrie în baza de date fiecare segment cu începutul și sfârșitul lui pe ceasul serii. Durata reală a unui segment se citește din fișier; la copiere fără recodare, segmentele se taie doar pe cadre-cheie și pot ieși de 2-5 secunde.
5. Captura nu depinde de server. Dacă serverul e oprit și repornit, ffmpeg continuă, iar indexatorul recitește ce a apărut între timp.
6. Punctele de intrare: pornirea și oprirea serii dintr-un preset (un fișier din `presets/` cu sursele, unghiurile, drepturile, pozițiile de pornire și viteza), lista surselor cu starea lor, adresa copiei mici pentru fiecare sursă.

Gata când:
- trei surse pornite la viteză ×4 au fiecare, după 30 de secunde, cel puțin 100 de secunde de copie mică și de sunet indexate, fără goluri mai mari de 0,1 secunde; dacă există o singură filmare, cele trei surse sunt aceeași filmare pornită din trei poziții;
- serverul oprit 10 secunde și repornit nu pierde niciun segment;
- copia mică se redă în Chrome (un test Playwright vede timpul de redare crescând);
- o sursă AV1 sau fără sunet e refuzată cu mesaj;
- în `STATE.md` e notată încărcarea procesorului cu trei surse la viteză reală.

Dacă întârzie: fără intrările de tip dispozitiv și flux, fără pragul de disc.

Atenție la: sunetul de 16 kHz e doar pentru analiză, clipul își ia sunetul din arhivă; sursele de 60 de cadre pe secundă rămân așa în arhivă.

### A2. Clip la comandă

11:35-12:15 · efort high · `engine/render`, `engine/queue`

Predă: drumul de randare, de la un interval ales până la un clip verificat în coadă. Blocul există ca să aflăm devreme dacă ffmpeg, textul pe imagine și encoderul hardware merg pe acest laptop.

Cum:
1. La pornire se caută binarul `ffmpeg-full` și se verifică filtrul de subtitrări și encoderul hardware. Dacă lipsesc, aplicația se oprește cu un mesaj care spune ce trebuie instalat.
2. Clipul se taie din arhivă: se lipesc doar segmentele necesare și se taie exact la cadru. Dacă în 15 minute tăierea din arhivă nu iese exactă, sursele de tip fișier se citesc direct din fișierul original, iar arhiva rămâne pentru camere și fluxuri. Alegerea se notează în `STATE.md`.
3. Decupaj 9:16 centrat, scalare la 1080 × 1920, 30 de cadre pe secundă, H.264 cu encoderul hardware la aproximativ 8 Mbit/s, AAC la 160 kbit/s, fișier pregătit pentru redare imediată.
4. Marcajul „montat automat cu AI” se pune ca strat de text, printr-un fișier de subtitrări generat. Așa se verifică acum și drumul textului.
5. Clipul se scrie într-un fișier temporar. Intră în coadă doar dacă verificarea trece: are video și sunet, are 1080 × 1920, durata cerută cu toleranța unui cadru, prima secundă nu e neagră. Abia apoi e redenumit și primește starea „gata”.
6. Se salvează un poster și timpul de randare. Punctele de intrare: clip la comandă (sursa și intervalul, implicit ultimele 20 de secunde), lista clipurilor, aprobare și respingere. Fiecare schimbare pleacă pe WebSocket.

Gata când:
- un clip de 20 de secunde trece verificarea și se redă în browser;
- o randare întreruptă la jumătate nu lasă nimic în coadă și nici fișier temporar;
- randarea a 20 de secunde durează cel mult 12 secunde.

Dacă întârzie: fără poster și fără verificarea primei secunde.

Atenție la: `ffmpeg` din PATH e varianta fără libass; se folosește doar calea lui `ffmpeg-full`.

### A3. Sincronizarea pe sunet

12:15-13:15 · efort xhigh · `engine/sync`

Predă: decalajul fiecărei surse față de ceasul serii, cu încredere, calculat din sunet; alinierea unui clip scurt pe toată arhiva.

Cum:
1. Din sunetul de analiză se scoate anvelopa de atacuri: fluxul spectral pe 32 de benzi logaritmice, la 100 de valori pe secundă, normalizat local.
2. Două anvelope se compară prin corelație încrucișată calculată cu FFT. Decalajul e poziția vârfului, rafinată prin interpolare. Încrederea e raportul dintre vârf și al doilea vârf aflat la peste 0,5 secunde distanță.
3. În timpul serii, pentru fiecare sursă care nu e referința, decalajul se recalculează la 10 secunde pe ultimele 30 de secunde. Starea trece în „prinsă” când două calcule la rând dau aceeași valoare, cu toleranța de 20 de milisecunde, și încrederea e cel puțin 4. Trece în „pierdută” când încrederea scade sub 2 de trei ori la rând.
4. Deriva se măsoară ca diferență între decalajul din primul minut și cel din ultimul.
5. Alinierea unui clip: anvelopa clipului se caută în anvelopa întregii arhive a sursei de referință. Rezultatul e intervalul de acoperire pe ceasul serii, cu încrederea lui.
6. Punctele de intrare: decalajul și starea fiecărei surse în lista surselor, plus alinierea unui fișier dat.
7. Extrasul de 30 de secunde cu două surse decalate se face acum, în `~/hackstage-date/`, iar testul scurt primește verificările de la C1.

Gata când:
- același fișier, decalat cu +1,37 și cu −2,50 secunde și recodat la alt debit, e găsit cu eroare de cel mult 20 de milisecunde și cu semnul din 6.3;
- cu zgomot adăugat peste sunet, eroarea rămâne sub 40 de milisecunde;
- un extras de 20 de secunde din minutul 7 e găsit la 420 de secunde, cu toleranța de 0,05;
- două înregistrări fără legătură dau încredere sub 2 și starea „caută”, fără decalaj inventat;
- cifrele reale sunt în `STATE.md`.

Dacă întârzie: decalajul se calculează o singură dată, după 30 de secunde, fără derivă și fără starea „pierdută”.

Atenție la: muzica repetitivă dă vârfuri false la un număr întreg de măsuri, de aceea al doilea vârf intră în încredere; semnul decalajului.

### C1. Punct de control

13:15-13:30. A unește ramurile, rulează testul scurt, pune eticheta `c1` și pornește copia stabilă. Ce trebuie să se vadă e în secțiunea 11.

### A4. Secvențe, unghiuri, semnale video

13:30-14:45 · efort high · `engine/shots`, `engine/signals`

Predă: pentru o transmisie montată, lista secvențelor cu unghiul fiecăreia; pentru orice sursă, semnalele video la 4 valori pe secundă și liniile de jurnal de tip „scenă”.

Cum:
1. Din copia mică se citesc 4 cadre pe secundă. Banda de jos a imaginii și celelalte regiuni de evitat ale sursei se exclud din analiză.
2. La 2 cadre pe secundă se calculează reprezentarea CLIP a cadrului. O graniță de secvență apare când distanța față de media ultimei secunde trece pragul în două eșantioane la rând. O singură valoare sărită, cum dă un stroboscop, nu face graniță. Secvența minimă are 1,5 secunde.
3. Unghiul secvenței se alege prin potrivirea mediei reprezentărilor cu descrieri în cuvinte pentru Larg, Apropiat, Public, Aerian și „altceva” (cadru negru, grafică). Descrierile se scriu acum. Încrederea e diferența dintre primele două potriviri. Secvențele „altceva” nu intră în montaj.
4. Pentru o sursă cu unghi declarat, clasificarea se sare; fiecare interval continuu de captură e o secvență.
5. Semnalele: mișcarea (media diferenței dintre cadre consecutive, raportată la mediana secvenței), luminozitatea, fulgerul (salt mare de luminozitate într-un singur cadru), culoarea caldă saturată (flăcări, torțe).
6. O linie de jurnal apare la unghi nou, la salt de mișcare și la salt de lumină, cel mult una la 2 secunde pe tip. Fiecare secvență primește o miniatură pentru cronologie.

Gata când, pe proba de 3 minute, față de foaia notată de om:
- cel puțin 85% din tăieturile regiei sunt găsite, cu toleranța de 0,5 secunde, și cel mult 15% din granițele găsite sunt false;
- unghiul e corect pe cel puțin 80% din durată;
- pe un fragment cu stroboscop, dacă filmările au unul, nu apar granițe la fiecare fulger;
- cele 3 minute se analizează în cel mult 35 de secunde.

Dacă întârzie: fără unghiul Aerian și fără culoarea caldă.

Atenție la: ecranele LED din spatele scenei arată alte camere și pot păcăli clasificarea; modelul se încarcă o dată, la pornirea procesului.

### A5. Semnale audio, bătăi, jurnal

14:45-15:45 · efort high · `engine/signals`, `engine/journal`

Predă: semnalele sunetului, bătăile, jurnalul serii ca text și prima variantă a curbei de potențial viral.

Cum:
1. La 10 valori pe secundă: nivelul, fluxul spectral, energia pe trei benzi (bas, mijloc, înalte).
2. La o valoare pe secundă, pe ferestre de 5 secunde: probabilitățile AST pentru muzică, vorbire, urale și aplauze, cântat. Din ele iese indicele sălii.
3. Fiecare semnal se raportează la nivelul obișnuit al ultimelor 90 de secunde, calculat doar din trecut. În primele 90 de secunde ale unei seri, nivelul obișnuit se ia din preset, dacă presetul îl are salvat de la o rulare dinainte. Altfel, fazele din primul minut se judecă pe praguri fixe și primesc încredere mică.
4. Căderea (drop): un salt al basului după cel puțin 4 secunde cu bas scăzut.
5. Bătăile: beat_this pe ferestre de 30 de secunde, recalculat la 15 secunde, cu păstrarea continuității măsurii față de fereastra dinainte. Se salvează fiecare bătaie, cu marcajul de început de măsură, și tempoul. Unde nu e muzică, fereastra e marcată „fără ritm”.
6. Jurnalul: o linie scurtă la fiecare schimbare care contează, cu minutul și secunda, tipul și valorile, de exemplu că sala a urcat cu trei abateri peste nivelul ei și muzica a scăzut cu 9 dB.
7. Curba de potențial viral, la 2 valori pe secundă: suma ponderată a abaterilor (indicele sălii, saltul de nivel, mișcarea pe secvențele de public, fulgerele, căderea), cu ponderile într-un fișier de configurare.

Gata când, pe proba de 3 minute:
- vârful sălii notat de om are cel puțin 2,5 abateri și apare în jurnal la cel mult 6 secunde după ce s-a întâmplat, la viteză reală;
- tempoul e la cel mult 1 BPM de numărătoarea omului, iar 90% din bătăi sunt la cel mult 50 de milisecunde de cele calculate pe tot fișierul deodată;
- jurnalul celor 3 minute are între 30 și 90 de linii;
- pe o porțiune fără muzică apare marcajul „fără ritm”.

Dacă întârzie: fără AST, cu indicele sălii calculat din benzi; fără detectorul de cădere.

### A6. Fazele și Redactorul

15:45-17:00 · efort xhigh · `engine/moments`, `engine/core`

Predă: fazele serii, cu stare, scor pe părți, încredere și motiv; clientul Redactorului cu mod pe răspunsuri înregistrate și cu plafoane de cost; marcajul „Asta!”.

Cum:
1. Declanșarea: un candidat apare când curba de potențial stă peste prag cel puțin 1,5 secunde sau când vine un marcaj „Asta!”. Fereastra lui începe cu 6-12 secunde înaintea vârfului, pe o graniță de secvență sau pe un început de măsură, ca să prindă cauza. Se termină când curba coboară sub pragul de jos, cel mult la 25 de secunde după vârf.
2. Stările: detectată, în așteptare (reacția n-a venit încă; expiră după un minut), gata, montată, expirată, lăsată. Candidații care se suprapun se unesc.
3. Scorul local, pe aceleași cinci părți ca în 6.5, calculat din semnale. Cu el aplicația merge și fără Redactor.
4. Redactorul primește doar text: partea fixă (rolul, cântarul scorului, profilul, forma răspunsului), jurnalul serii ca istoric care doar crește, apoi coada scurtă care se schimbă (candidații, consemnele, ce s-a tăiat, ce a aprobat și ce a respins omul). Întoarce o listă de faze, care poate fi goală. Pentru fiecare: începutul, vârful, sfârșitul, starea (gata sau mai aștept), tipul, subiectul, scorul pe părți, încrederea, motivul într-o propoziție, textul de sus, textul de postare, semnalele de siguranță. Promptul se scrie acum.
5. Cerințele pentru apel, după skillul `claude-api`: modelul de la D3 (secțiunea 3) cu efortul setat explicit (se pornește de la `low`), răspuns constrâns de schemă, fără alegere forțată de unealtă și fără parametri de eșantionare, cache automat și un punct de cache la sfârșitul părții fixe, verificarea motivului de oprire, inclusiv refuzul, cheia citită doar din mediu.
6. Validarea răspunsului înainte de orice tăiere: timpii există pe disc și nu sunt în viitor, durata e în limitele profilului, faza nu se suprapune cu un clip făcut.
7. Ritmul: un singur apel în lucru; declanșările care vin între timp se adună; apel de rutină la 45 de secunde dacă jurnalul are linii noi; dacă răspunsul nu vine în 20 de secunde, decizia locală merge mai departe și răspunsul întârziat doar completează textele.
8. Modul pe răspunsuri înregistrate: fiecare cerere și răspunsul ei se salvează în `~/hackstage-date/`, ca să le poată folosi toate copiile; testele și dezvoltarea rulează pe înregistrări, fără apeluri noi. Înregistrările se regăsesc după preset și după numărul apelului, fiindcă jurnalul diferă puțin de la o rulare la alta.
9. Costul: fiecare apel își scrie tokenii și prețul, din tabelul de prețuri verificat în dimineața concursului. Plafonul pe oră și cel total trec aplicația pe scorul local și lasă o linie de sistem în jurnal.
10. Dacă răspunsul la D8 nu e „da”: clientul se scrie la fel, dar nu se cheamă. Scorul local își împachetează rezultatul în aceeași formă ca răspunsul Redactorului, cu motivul scris din șabloane, iar înregistrările se fac din el. Testele care cer apel real se sar și se notează în `STATE.md`.
11. Testul scurt primește verificările de la C2.

Gata când:
- proba de 3 minute, pe răspunsuri înregistrate, dă o singură fază „gata”, care începe cu cel puțin 3 secunde înaintea vârfului și se termină după ce sala se liniștește;
- dacă D8 e „da”: al doilea apel real citește din cache (tokenii citiți din cache sunt peste zero);
- fără rețea, faza iese tot, cu originea „local”;
- un răspuns cu timp din viitor e respins și nu se taie nimic;
- două declanșări în 5 secunde fac un singur apel;
- un „Asta!” apăsat oriunde dă o fază cu originea „marcaj” în cel mult 10 secunde;
- un fragment cu stroboscop și fără reacția sălii nu dă nicio fază;
- dacă D8 e „da”: în `STATE.md` e mediana latenței pe 10 apeluri reale.

Dacă întârzie: Redactorul scrie doar motivul și textele; scorul și capetele rămân cele locale; fără consemne.

Atenție la: dacă mediana latenței trece de 12 secunde, ordinea devine „decizia locală pornește montajul, Redactorul completează”; aceeași fază propusă de două ori se recunoaște după interval.

### C2. Punct de control

17:00-17:15. Testul scurt, eticheta `c2`, copia stabilă adusă la zi.

### A7. Montajul pe bătăi

17:15-18:45 · efort xhigh · `engine/edit`

Predă: dintr-o fază, lista de cadre a clipului, cu unghiul ales la fiecare bătaie și cu motivul fiecărei alegeri.

Cum:
1. Capetele clipului: începe pe un început de măsură, cu cauza inclusă; se termină la sfârșit de măsură, după reacție; durata rămâne în limitele profilului.
2. Timpul clipului se împarte în sloturi de câte o bătaie. Pentru fiecare slot, candidații sunt secvențele care acoperă acea clipă și, dacă profilul permite, secvențe împrumutate de tip Public, Larg sau Aerian de la cel mult 90 de secunde distanță, fiecare folosită o singură dată.
3. Alegerea se face prin programare dinamică peste sloturi, cu un cost care adună: potrivirea unghiului cu tipul fazei și cu locul din fază (la deschidere, cadrul care prinde; la vârf, subiectul; la o bătaie după vârf, publicul), vizibilitatea și mărirea, repetarea aceluiași unghi, lungimea în afara intervalului de 2-8 bătăi, tăietura care nu cade pe început de măsură, împrumutul, încrederea mică la sincronizare sau la unghi.
4. Un cadru Apropiat nu se mută în timp. La transmisia montată nu se pune nicio tăietură proprie la mai puțin de 0,5 secunde de una a regiei.
5. Pentru lungimea cadrelor, tempoul se aduce în intervalul 80-160 BPM (se înjumătățește sau se dublează).
6. Fără ritm, sloturile au o secundă, iar tăieturile cad pe granițe de secvență sau, când există timpi pe cuvânt (după A10), pe granițe de cuvânt.
7. Motivul fiecărui cadru se scrie în română din termenul de cost care a decis, de exemplu „sala preia refrenul: vârful zgomotului” sau „cadru de public din 21:38:10, împrumutat”.
8. Același set de date dă mereu același montaj.

Gata când:
- pe acoperire sintetică, cu trei unghiuri simultane: toate tăieturile cad pe bătăi, niciun cadru nu are sub 2 sau peste 8 bătăi, clipul începe pe început de măsură, apar cel puțin două unghiuri, iar cadrul de după vârf e Public;
- pe o singură sursă cu secvențe succesive: granițele regiei sunt respectate, împrumuturile vin doar din tipurile permise și niciunul nu apare de două ori;
- o fază de vorbă, fără bătăi, dă un montaj valid;
- o fază aflată la 5 secunde de începutul înregistrării dă un montaj mai scurt, fără eroare;
- montajul fazei din proba de 3 minute are 5-9 cadre și se poate citi prin punctul de intrare al montajului.

Dacă întârzie: fără împrumuturi; alegere simplă, măsură cu măsură, a celui mai potrivit unghi.

### A8. Randarea montajului

18:45-19:30 · efort high · `engine/render`, legătura dintre procese

Predă: clipul montat, randat dintr-o singură trecere, și drumul automat de la fază la coadă.

Cum:
1. Fiecare cadru se taie din sursa lui la timpul din montaj, se decupează 9:16 (deocamdată centrat), se scalează, iar cadrele se lipesc într-o singură comandă, fără fișiere intermediare.
2. Sunetul vine continuu din sursa de sunet a montajului, cu intrare și ieșire line de 80 de milisecunde.
3. Clipul fără text se păstrează separat de cel cu text, ca schimbarea stilului să nu ceară altă randare completă.
4. Drumul automat: o fază „gata” cu scor de cel puțin 50 intră singură la montaj, apoi la randare, apoi în coadă. Clipul primește starea „gata” sau „de văzut”, după pragurile din 6.5. O singură randare o dată; restul așteaptă la rând, cele „gata” înaintea celor „de văzut”.
5. Se măsoară latența fiecărui clip, de la sfârșitul fazei până când e în coadă.
6. Testul scurt primește verificările de la C3.

Gata când:
- durata clipului e suma cadrelor, cu toleranța unui cadru;
- tăieturile din fișierul rezultat cad la timpii din montaj, cu toleranța unui cadru;
- sunetul nu are goluri și, în cadrele Apropiat, e la mai puțin de 40 de milisecunde de imagine;
- testul scurt complet trece: proba de 3 minute, la viteză ×4, pune un clip în coadă fără nicio apăsare;
- un clip de 20 de secunde se randează în cel mult 20 de secunde.

Dacă întârzie: clipurile „de văzut” nu se randează; rămân doar cele peste prag.

### C3. Punct de control: prima versiune

19:30-20:00. A unește ramurile, rulează testul scurt și proba de 10 minute la viteză reală, pune eticheta `c3` și pornește copia stabilă pe ea. De aici, oamenii prezintă prima versiune de pe copia stabilă, iar agenții lucrează mai departe pe ramurile lor.

### A9. Reîncadrarea pe subiect

20:00-21:30 · efort xhigh · `engine/edit`, `engine/signals`

Predă: pentru fiecare cadru al clipului, traiectoria decupajului vertical care ține subiectul în imagine; în jurnal, câți oameni sunt pe scenă.

Cum:
1. Pe fereastra fiecărui cadru se detectează oamenii la 5 cadre pe secundă, cu RT-DETRv2 R18, pe imagine micșorată.
2. Subiectul se alege după unghi și după tipul fazei: la Apropiat, persoana cea mai mare din zona centrală; la Larg, centrul de greutate al oamenilor de pe scenă; la Public, centrul mișcării. Subiectul nu se schimbă la fiecare cadru: o altă persoană îl înlocuiește doar dacă rămâne mai potrivită cel puțin o secundă.
3. Traiectoria se netezește: zonă moartă de 4% din lățime, viteză și accelerație limitate, capul în treimea de sus. Când detecția lipsește peste o secundă, decupajul revine lin spre centru.
4. Mărirea are limită. Dintr-o sursă 1080p, decupajul standard înseamnă deja o mărire de 1,78 ori; nu se strânge peste el. Din sursa 2160p se poate strânge până la aceeași mărire finală.
5. Regiunile de evitat ale sursei rămân în afara decupajului: banda promoțională de jos se scoate printr-o ușoară mărire ancorată sus, iar logoul din colț prin deplasare, când subiectul permite. Ce nu se poate evita se acoperă cu banda șablonului, în A10.
6. Fiecare cadru primește un scor de vizibilitate (cât din durată subiectul e detectat și întreg). Un cadru sub 60% e trimis înapoi la montaj, care îl scurtează sau îl înlocuiește.
7. Detecția continuă, la un cadru pe secundă, scrie în jurnal numărul de oameni de pe scenă și intrările sau ieșirile.
8. Opțional, la sfârșit: cadru împărțit în două, unul peste altul, pentru doi subiecți.

Gata când, pe șase cadre alese din probă (două din fiecare unghi):
- centrul subiectului stă în cele 60% din mijlocul decupajului în cel puțin 95% din cadrele cu detecție;
- decupajul nu depășește limita de viteză și de accelerație;
- reîncadrarea adaugă cel mult 8 secunde la un clip de 20 de secunde;
- pe planșa de cadre a clipului, capetele sunt întregi și banda promoțională nu se vede; planșa o verifică agentul, apoi omul.

Dacă întârzie: fără cadrul împărțit în două; unghiul Larg rămâne centrat.

Atenție la: fețele uriașe de pe ecranele LED sunt detectate ca oameni și trebuie ignorate la unghiul Larg; traiectoria se dă filtrului de decupaj ca valori pe porțiuni.

### A10. Stiluri, texte, subtitrări

21:30-22:45 · efort high · `profiles/`, `engine/render`, `engine/signals`

Predă: stilul celor două profiluri, stratul de text al clipului, schimbarea stilului fără altă analiză, subtitrări pe porțiunile vorbite.

Cum:
1. Profilurile Label și UGC au din A0 regulile de montaj. Acum primesc stilul: fonturile, culorile, banda cu numele, zonele rezervate butoanelor din TikTok și Instagram, textul marcajului AI. Aspectul îl hotărâm noi; AI-ul nu generează grafică.
2. Zonele rezervate se citesc din fișierele de profil, unde le-a scris B3. Dacă lipsesc, se folosesc margini prudente alese de mine: 12% sus, 25% jos, 14% în dreapta, 6% în stânga.
3. Stratul de text: textul de sus venit de la Redactor, banda cu artistul și evenimentul, marcajul „montat automat cu AI”, colțul „folosit doar la HACKSTAGE” pentru materialul organizatorului. Fonturile se dau explicit motorului de subtitrări, din dosarul proiectului.
4. Stratul se aplică peste clipul fără text. Schimbarea stilului sau a unui text reface doar acest pas. Schimbarea regulilor de montaj (de exemplu lungimile) trece din nou prin montaj și randare.
5. În același pas, nivelul sunetului e adus la −14 LUFS.
6. Subtitrări doar pe vorbă: când AST arată vorbire cel puțin 2 secunde și muzica e jos, porțiunea trece prin Whisper large-v3-turbo, cu timp pe cuvânt. Se afișează pe grupuri de 2-4 cuvinte, cu cuvântul curent evidențiat. Pe părțile cântate nu se pun subtitrări.
7. Punctele de intrare: schimbarea stilului unui clip, schimbarea profilului (care reface montajul) și corectarea textelor.

Gata când:
- schimbarea stilului pe un clip existent dă un fișier nou în cel mult 8 secunde, iar clipul fără text rămâne neatins;
- schimbarea profilului de la Label la UGC dă un montaj nou, în limitele de lungime ale UGC, în cel mult 35 de secunde;
- niciun text nu intră în zonele rezervate (verificare pe cutiile textului);
- ș, ț, ă, î și â se văd corect într-un cadru extras;
- un text de 60 de caractere se rupe pe cel mult trei rânduri și nu iese din imagine;
- marcajul AI e prezent în ambele stiluri;
- corectarea unui cuvânt dă un clip nou în cel mult 8 secunde;
- pe un fragment cu vorbă, dacă filmările au unul, subtitrarea apare la cel mult 150 de milisecunde de cuvânt.

Dacă întârzie: fără subtitrări pe vorbă; rămân textul de sus, banda și marcajul.

### C4. Punct de control

22:45-23:00. Testul scurt, eticheta `c4`, copia stabilă adusă la zi. Oamenii scriu lista de defecte ale clipului.

### A11. Chatul și re-tăierile

23:00-00:30 · efort high · `engine/chat` · bloc elastic

Predă: un set mic de operații pe clip și pe seară, cerute în cuvinte.

Cum:
1. Operațiile: scurtează la un număr de secunde sau la jumătate; mută începutul mai devreme sau mai târziu, pe bătaie; mai mult sau mai puțin dintr-un unghi; accent pe un subiect; alt stil; cu sau fără cadre împrumutate; un consemn pentru toată seara, care schimbă ponderile și tipurile de faze căutate; căutarea unui moment în jurnal.
2. Cererea se înțelege în două trepte. Formulările de bază sunt recunoscute prin reguli simple și merg fără rețea. Restul merg la Redactor, care alege operația și parametrii printr-un răspuns constrâns de schemă.
3. Operația schimbă montajul, nu analiza. Traiectoriile de decupaj ale cadrelor rămase neschimbate se păstrează, ca re-tăierea să încapă în 30 de secunde. Schimbarea stilului reface doar stratul de text.
4. Când cererea nu se poate îndeplini, răspunsul spune de ce, de exemplu că în interval nu există cadre cu publicul.
5. Fiecare cerere și rezultatul ei intră în jurnal.

Gata când:
- patru cereri în română dau operația așteptată și un clip nou în cel mult 30 de secunde: „fă-l mai scurt”, „începe cu două secunde mai devreme”, „mai mult public”, „fără cadre împrumutate”; cererea „pune stilul UGC” dă clipul nou în cel mult 8 secunde;
- cele două căutări notate de oameni la C4 pe proba de 10 minute întorc intervalul așteptat, cu toleranța de 5 secunde;
- o cerere imposibilă întoarce explicația și lasă clipul neschimbat.

Dacă întârzie: doar regulile simple, fără Redactor și fără căutare.

### A12. Surse separate și unghi adăugat

00:30-02:00 · efort xhigh · `engine/sync`, `engine/edit`, `engine/capture` · bloc elastic

Predă: o seară cu surse separate, mers cap-coadă; căderea unei surse fără oprirea serii; un clip scurt adăugat ca unghi.

De ce depinde: blocul are nevoie de material cu surse cu adevărat separate ale aceluiași moment (secțiunea 6.7). Dacă nu există, se construiește și se testează doar mecanica, pe două copii decalate ale aceleiași filmări, iar în prezentare nu se afirmă mai mult decât s-a testat.

Cum:
1. Un preset cu mai multe surse ale aceluiași moment: toate pornesc ca live, se sincronizează pe sunet, iar montajul alege între unghiuri simultane după vizibilitate. Sunetul clipului vine din sursa de referință.
2. Decalajul real dintre sunetul de referință și sunetul camerelor, de zeci de milisecunde, se compensează la tăiere.
3. Când procesul unei surse cade, acoperirea ei se oprește la ultimul segment, în jurnal apare o linie de sistem, iar montajele următoare nu o mai folosesc. Când revine, se resincronizează înainte să fie folosită.
4. Unghi adăugat: un fișier ales de om e aliniat pe arhiva serii (A3), primește interval de acoperire, unghi și drepturi și intră printre candidații montajului. Nu se mută în timp.
5. Dacă imaginea unghiului adăugat e aceeași cu a sursei (aceeași filmare publicată a doua oară), aplicația îl marchează „aceeași imagine” și nu îl tratează ca unghi nou. Comparația se face pe reprezentările CLIP ale cadrelor aliniate.

Gata când:
- cu material cu surse separate: un clip folosește cel puțin două surse, cu tăieturi pe bătăi, iar sunetul fiecărei surse e la mai puțin de 40 de milisecunde de referință;
- oprirea unei surse la minutul 2 lasă clipul de la minutul 3 să iasă fără ea și fără eroare; după repornire, sursa e din nou „prinsă” în cel mult 40 de secunde;
- un extras de 20 de secunde dintr-o altă sursă a aceluiași moment, decalat și recodat, e aliniat cu eroare de cel mult 40 de milisecunde și apare în montaj când acoperă vârful fazei;
- o copie recodată a sursei înseși, adăugată ca unghi, e marcată „aceeași imagine” și nu intră în montaj.

Dacă întârzie: rămân oprirea unei surse și marcajul „aceeași imagine”; alinierea unui unghi adăugat se arată în panoul de surse, fără să intre în montaj.

### C5. Punct de control

02:00-02:15. Testul scurt, eticheta `c5`, copia stabilă adusă la zi. Pe ea pornește proba lungă.

### A13. Fără oprire, proba lungă, cifre

02:15-03:45 · efort high · `engine/core`, `tools/`

Predă: supraveghetorul, regulile pentru momentele în care laptopul nu ține pasul, proba lungă pornită pe copia stabilă și primele cifre măsurate.

Cum:
1. Până la 02:45, pe ramura de lucru: supraveghetorul (fiecare proces își scrie pulsul, un proces mort e repornit, starea se vede în bara de sus) și strângerea cifrelor.
2. Când analiza rămâne cu peste 15 secunde în urmă, sare la prezent și lasă o linie de sistem despre golul sărit. Randările stau la rând. Captura nu se atinge.
3. Treptele de reducere, în ordine: detecția continuă de oameni la un cadru la două secunde, apoi recunoașterea vorbirii oprită, apoi analiza video la 2 cadre pe secundă.
4. Repornirile se testează pe copia de lucru, pe proba de 3 minute: fiecare proces e omorât o dată de mână.
5. La 02:45, un punct de control mic: testul scurt, unirea în `main`, eticheta `c5b`. Copia stabilă pornește de pe ea proba lungă: o listă de redare cu filmările disponibile, de cel puțin 60 de minute, la viteză reală. Dacă filmările nu ajung, lista se reia, iar clipurile pe oră se numără doar din prima trecere.
6. Proba merge fără intervenție până la C6. Cât merge, agentul nu pornește alte rulări grele pe laptop: scrie comparația cu publicul și pregătește `docs/cifre.md`.
7. Cifrele: clipuri pe oră, mediana și percentila 90 a latenței, secunde de captură pierdute, timpul mediu de lucru pe clip, costul Redactorului pe oră.
8. Comparația cu publicul: câte dintre primele trei vârfuri din harta „cele mai reluate momente” a unei filmări cad într-o fază găsită de aplicație. Se face doar dacă harta a venit odată cu filmarea; altfel se notează că lipsește.
9. `docs/cifre.md` se scrie la 03:45 cu cifrele de până atunci, exact cum au ieșit, și se aduce la zi la C6.

Gata când:
- pe copia de lucru, fiecare proces omorât de mână revine în cel mult 10 secunde;
- la 03:45, proba lungă are 60 de minute fără intervenție, cu zero segmente lipsă;
- mediana latenței e de cel mult 90 de secunde;
- timpul de lucru pe clip din ultimele 10 minute nu e cu peste 50% mai mare decât în primele 10 (laptopul nu are ventilator);
- `docs/cifre.md` există.

Dacă întârzie: fără treptele de reducere automate; comparația cu publicul o face B.

### A14. Reparațiile de calitate

03:45-05:00 · efort high, cu xhigh doar pe defectul cel mai greu · tot motorul

Predă: primele defecte de pe lista oamenilor, reparate, fiecare cu testul lui.

Cum:
1. Intrarea e lista scrisă de om după ce a văzut pe telefon clipurile probei lungi: cel mult zece defecte, ordonate după cât strică, fiecare cu clipul și secunda.
2. Defectele se iau în ordinea listei. Pentru fiecare se scrie întâi un caz de regresie: faza cutare trebuie să dea un montaj cu proprietatea cutare.
3. După fiecare reparație rulează testul scurt și cazurile de regresie de până atunci.
4. Nu intră nimic nou. Defecte obișnuite: început prea devreme sau prea târziu, tăietură în mijlocul unui gest, cadru împrumutat cu altă lumină, cap tăiat de decupaj, text peste față, aceeași fază de două ori, scoruri prea mari la faze banale.

Gata când: primele cinci defecte sunt închise sau amânate cu motiv scris, iar omul a notat în `docs/cifre.md` câte din zece clipuri ar posta fără nicio corectură.

### C6. Punct de control: gata cu funcțiile noi

05:00-05:15. Testul scurt, eticheta `c6`, copia stabilă adusă la zi. De aici intră doar reparații.

### AP. Postarea pe TikTok, Instagram și YouTube Shorts

Adăugată de oameni la 00:25 (13 dec.) · după A14, înainte de înghețarea funcțiilor · efort high · `engine/publish`, contract · interfața e a lui B

Predă: un clip aprobat ajunge pe conturile legate, fără să iasă din aplicație.

Cum:
1. Legarea contului, pe fiecare platformă, prin pagina ei de autentificare (OAuth). Cheile aplicațiilor de dezvoltator și jetoanele stau doar în fișiere ignorate de git.
2. Două moduri, alese de om pe fiecare cont: „aprob eu” (implicit) și „postează singur”. În modul al doilea pleacă singure doar clipurile care au primit „bun” la ultimul cuvânt și au drept de postare pe toate sursele; cele „de văzut” așteaptă mereu omul.
3. Fiecare postare are stare (la rând, se urcă, postat, eșuat cu motiv), intră în jurnal și poartă descrierea cu „Montat automat cu AI” și sursa filmării.
4. YouTube: `videos.insert` cu drepturile `youtube.upload`. TikTok: Content Posting API; o aplicație neauditată postează doar privat, pe un cont privat, cel mult 5 conturi în 24 de ore. Instagram: publicare de Reels prin container; urcarea directă a fișierului cere Facebook Login for Business, altfel clipul trebuie să stea la o adresă publică.
5. Testele folosesc servere false; nicio postare reală în teste sau în `./smoke`.

Gata când:
- cu aplicațiile de dezvoltator făcute de oameni, un clip ajunge pe fiecare platformă legată, ca postare privată sau ciornă, iar starea se vede în coadă;
- fără ele, drumul e verificat doar pe serverele false și asta e scris limpede în `STATE-A.md` și în instrucțiuni.

Dacă întârzie: întâi YouTube, apoi TikTok, apoi Instagram.


### AS. Intrarea de sunet și piesa atașată

Adăugată de oameni la 00:40 (13 dec.) · efort high · `engine/capture`, `engine/sound`, contract · interfața e a lui B

Predă: sunetul serii vine pe o intrare a lui, separată de camere; când nu există sunet bun, aplicația caută piesa și o pune sub imagine.

Cum:
1. Intrarea de sunet: pe lângă camere (placa de captură), seara are o sursă de sunet a ei, din pupitru sau din fișier, aleasă la pornire sau adăugată din interfață. Camerele se aliniază pe ea, iar clipurile îi folosesc sunetul.
2. Aplicația măsoară singură dacă sunetul e bun: nivel, distorsiune, cât e acoperit de zgomotul sălii. Ramura de mai jos pornește doar când nu există o sursă de sunet bună.
3. Căutarea piesei: sunetul camerei se compară cu piesele dintr-un dosar pus de oameni (fișierele primite de la artist sau de la casa de discuri). Rezultatul e piesa, locul din piesă și raportul de tempo, cu un grad de încredere.
4. Atașarea: sunetul piesei se pune sub imagine doar când potrivirea e sigură și tempoul filmării urmează înregistrarea (interpretare peste negativ sau set de DJ). Sub el rămâne puțin din sunetul sălii. Clipul poartă în jurnal și în stare că sunetul e cel al înregistrării.
5. Când potrivirea nu e sigură sau trupa cântă liber, sunetul camerei rămâne, iar jurnalul spune de ce.
6. Niciun model local nou. Niciun sunet nu pleacă de pe laptop fără acordul scris al oamenilor.

Gata când:
- o seară pornită cu o sursă de sunet separată o folosește la aliniere și în clipuri;
- pe o filmare cu sunet slab și cu piesa în dosar, clipul iese cu sunetul înregistrării, iar buzele rămân pe sunet pe toată durata lui;
- pe o filmare a cărei piesă nu e în dosar, clipul păstrează sunetul camerei și jurnalul spune de ce.

Dacă întârzie: întâi intrarea de sunet, apoi căutarea și atașarea din dosar.


### A15. Întărirea pentru demo

05:15-06:30 · efort high · `tools/`, `presets/` · citește și 12.3 și 12.4

Predă: presetul de demo, pornirea într-o comandă și cele trei plase de siguranță.

Cum:
1. Presetul de demo: sursele, pozițiile de pornire, profilul și consemnele. Seara pornește cu 60-90 de secunde înaintea prezentării, cât se schimbă echipele pe scenă, ca aplicația să aibă nivelul obișnuit al sălii. Poziția de pornire se alege astfel încât vârful fazei hotărâte de oameni să cadă în primele 15 secunde ale prezentării. Presetul păstrează și nivelurile salvate la repetiție, pentru cazul în care pornirea din timp nu e posibilă. Dacă filmarea e scurtă, presetul înlănțuie încă una, ca seara să nu se oprească în timpul prezentării.
2. Pornirea de la rece într-o singură comandă, în cel mult 30 de secunde, cu modelele încărcate înainte de primul cadru.
3. Resetarea: curăță baza de date și procesele vechi și păstrează clipurile de rezervă.
4. Fără internet: la pornirea presetului și înaintea fiecărui apel se face o verificare scurtă a conexiunii. Dacă pică, sau dacă un apel trece de 20 de secunde, presetul trece singur pe răspunsurile înregistrate la repetiție, iar bara de sus arată asta. Dacă la repetiții mediana latenței a trecut de 12 secunde, demo-ul merge de la început pe înregistrări.
5. Clipurile de rezervă: cele mai bune de la repetiții stau în coadă, cu eticheta „de la repetiție”.
6. Verificarea la 1920 × 1080, împreună cu B: nimic tăiat, textele se citesc de la 2 metri.
7. Opțional, 15 minute: camera laptopului ca a patra sursă, ca dovadă că o intrare vie merge pe același drum.

Gata când:
- presetul rulează de trei ori la rând, iar clipul apare între secundele 45 și 75 de la începutul prezentării;
- cu rețeaua oprită, la fel;
- după resetare nu rămâne niciun proces vechi;
- trei cicluri „oprește tot, pornește tot” trec fără intervenție.

### A16. Repetiții

06:30-08:00 · efort high

Trei repetiții cap-coadă cu oamenii, cronometrate la 4 minute. Toate se înregistrează, cu ecranul și sunetul: prima merge la B15 pentru video-ul demo, iar cea de la 07:30 rămâne video-ul de rezervă. Agentul urmărește jurnalele și repară doar ce se rupe. Se randează ultimele clipuri pentru perete. La 08:00, eticheta `final` și înghețul: din acest moment se schimbă doar documentele.

### A17. Predarea

08:00-09:15 · efort medium · documente și verificări

Predă: tot ce cere art. 5.5, trimis la 09:15.

Cum:
1. README: ce face aplicația, cum se pornește, ce am construit în cele 24 de ore, limitele spuse deschis, cifrele din `docs/cifre.md`.
2. `DECLARATIONS.md`, complet: bibliotecile cu licența fiecăreia, modelele, seturile de date și sursa lor, uneltele AI, ce parte e scrisă cu AI (tot codul, cu Claude Code, după acest plan) și faptul că planul a fost scris înainte, tot cu AI.
3. Verificările automate: nicio cheie în tot istoricul git, niciun fișier video sau audio, nimic din materialele organizatorului, niciun răspuns înregistrat.
4. Accesul de citire la repo pentru conturile comunicate de organizator.
5. Linkurile către repo, prezentare și video, deschise dintr-o fereastră fără cont.
6. Trimiterea la 09:15 și confirmarea la 09:30.

Gata când: lista din secțiunea 16 e bifată toată.

## 10. Fișele agentului B

B construiește interfața și face partea ușoară: date, cercetare, documente, verificări pe ecran. Lucrează pe exemplele din `fixtures/` până când A are datele vii, apoi trece pe ele. Efortul e medium unde nu scrie altceva. Reperul vizual e schița `model-1-montaj.png`; pentru Detectare, ideile din schița „Radar”; pentru telefon, „Telefonul producătorului”. Schițele sunt desene: din machetele vechi nu se copiază niciun rând de cod.

### B0. Scheletul interfeței și probele

10:00-10:45

Predă: proiectul `web/` gol, cu cele patru spații și pagina de telefon, unealta de pregătire a filmărilor și fișierele de probă.

Cum:
1. Proiect Vite cu React, TypeScript, Tailwind și shadcn/ui. Rutele: Montaj, Detectare, Subtitrări, Livrare, Telefon.
2. Tema din schiță: fundal gri închis, un singur accent galben, text alb-gri, fontul Archivo pus local. Bara de sus: numele serii, de cât timp se înregistrează fără întrerupere, câte clipuri sunt, costul AI față de plafon, starea proceselor.
3. Panouri care se pot redimensiona, ca într-un program de montaj.
4. Unealta de pregătire, în `tools/`: primește o filmare în orice format, o convertește în H.264 cu AAC și număr constant de cadre, verifică rezoluția și sunetul și îi scrie presetul. Oamenii o pot rula singuri când sosește o filmare nouă.
5. Din filmarea și de la minutele spuse de oameni se taie `proba-3min` și `proba-10min`, în `~/hackstage-date/`.

Gata când: interfața pornește și arată cele patru spații goale cu bara de sus; o filmare trecută prin unealtă e acceptată de A1; probele se redau.

### B1. Spațiul Montaj

10:45-12:30

Predă: ecranul principal, pe datele din `fixtures/`.

Cum:
1. Panoul „Surse sincronizate”: câte un monitor pe unghi, cu numele, starea, decalajul în secunde, eticheta de drepturi și ora cadrului.
2. Panoul „Program”: monitorul 9:16 cu ghidajele zonelor rezervate, titlul fazei, scorul scris mare, încrederea, cele cinci părți ale scorului, butoanele Aprobă, Respinge și Pe telefon.
3. Panoul „De ce așa”: tabelul cadrelor, cu măsura, unghiul, durata în bătăi și în secunde și motivul.
4. Panoul „Clipurile serii”: ora, faza, scorul, durata, starea, drepturile.
5. Locul cronologiei, deocamdată gol.
6. Un singur depozit de stare, alimentat din starea întreagă și din WebSocket. Tipurile TypeScript se scriu după `CONTRACT.md`. Video-ul viu se redă cu hls.js.

Gata când: cu serverul în „mod exemplu”, ecranul seamănă cu schița și nu are text suprapus la 1440 × 900 și la 1920 × 1080 (capturi Playwright).

### B2. Date vii

12:30-13:15

Predă: spațiul Montaj legat la motor, pentru C1.

Cum:
1. Meniul „Seară nouă” pornește un preset.
2. Monitoarele redau copiile mici ale surselor. La o transmisie montată, monitorul unghiului aflat în emisie e viu, iar celelalte arată ultimul lor cadru, cu ora.
3. Insigna de sincronizare trece din „caută” în „prinsă” și arată decalajul.
4. Butonul „Taie ultimele 20 s” cheamă clipul la comandă; clipul apare în Program și în listă.
5. Contorul de înregistrare și starea proceselor din bara de sus merg pe date reale.

Gata când: C1 se poate arăta fără nicio comandă din terminal, în afară de pornire.

### B3. Adevărul de referință

13:30-14:30 · efort low

Predă: datele față de care se măsoară A4-A6 și A13.

Cum:
1. Foaia omului cu proba de 3 minute (tăieturile cu unghiul lor, fazele, tempoul) devine un fișier în `~/hackstage-date/`.
2. Hărțile „cele mai reluate momente”, dacă au venit odată cu filmările, se pun în formă de listă de intervale cu intensitate.
3. `docs/date.md`: ce filmări folosim, de unde vin, durata, rezoluția, eticheta de drepturi. Se ține la zi de câte ori sosește o filmare. Din el se scrie partea de date a declarațiilor.
4. Zonele rezervate din ghidurile TikTok și Instagram, cu sursa, se scriu în fișierele din `profiles/`. E singura modificare a lui B acolo.

Gata când: A4 își poate rula măsurătorile pe fișierul de adevăr.

### B4. Cronologia

14:30-16:30

Predă: cronologia din josul spațiului Montaj, desenată pe canvas.

Cum:
1. Rigla de timp pe ceasul serii; când există tempo, și măsurile.
2. Curba de potențial viral, markerele fazelor și ale apăsărilor „Asta!”.
3. Câte o pistă pe unghi, cu blocurile secvențelor și miniaturile lor; pista de sunet cu forma de undă; capul de redare viu; zoom și derulare.
4. Două moduri: „seara”, cu tot ce s-a înregistrat, și „clipul”, cu montajul selectat așezat pe măsuri și cadrele alese pe pistele lor, ca în schiță.
5. Un clic pe o fază o selectează; un clic pe un cadru îl arată în Program.

Gata când: 10 minute de date de exemplu se derulează fluent pe laptop; un test compară poziția fiecărui bloc cu timpul lui; modul „clipul” arată montajul de exemplu.

Dacă întârzie: fără miniaturi și fără forma de undă; blocuri colorate pe piste.

### B5. Cartonașul fazei

16:30-17:00

Predă: faza, de la detectare până la „gata”, vizibilă în interfață.

Cum: cartonaș cu starea, scorul pe părți, încrederea, motivul, originea (Redactor, local, marcaj) și timpul scurs de la detectare; lista fazelor serii; butonul „Asta!” pe laptop; faza în așteptare e marcată discret în cronologie.

Gata când: la C2, o fază din proba de 3 minute apare singură, cu scor și motiv.

### B6. Program și „De ce așa”

17:15-19:00

Predă: clipul montat, arătat cu tot cu explicații, pe date vii.

Cum:
1. Clipul gata se încarcă singur în Program; cât se lucrează la el, se vede starea („se montează”, „se randează”).
2. Tabelul „De ce așa” vine din montajul real. Un clic pe un rând sare la acel cadru în clip și îl evidențiază în cronologie.
3. Aprobă și Respinge merg și din tastele A și R. Starea se schimbă în listă.
4. Cadrele împrumutate sunt marcate ca atare, cu ora lor reală.

Gata când: la C3, drumul de la fază la aprobare se face fără terminal.

### B7. Verificarea pe ecran mare

19:00-19:30 · efort low

Capturi ale celor patru spații la 1920 × 1080 și la rezoluția laptopului. Se repară ce depășește sau nu se citește de la 2 metri. B scrie ciorna textului de un minut pentru prima versiune; oamenii o corectează.

### B8. Pagina de telefon

20:00-21:45

Predă: telefonul omului de lângă scenă.

Cum:
1. Coada de clipuri ca flux vertical: video pe tot ecranul, scorul, motivul într-un rând, Aprobă și Respinge.
2. Butonul „Asta!”, mare, și câmpul de chat.
3. Legătura: la teste și la demo, laptopul trece pe hotspotul telefonului nostru, iar telefonul deschide adresa laptopului, cu un cod scurt în adresă. Rețeaua sălii nu e folosită pentru telefon (art. 5.8). Dacă hotspotul nu e permis, se folosește un tunel securizat către laptop, cu același cod. Codul QR apare în bara de sus și, din B11, în spațiul Livrare.
4. Clipurile cu eticheta „material organizator” au doar previzualizare. Cele „al nostru” au și salvare.

Gata când, pe un telefon adevărat: clipul nou apare în cel mult 3 secunde după ce e gata și se redă cu sunet; aprobarea se vede pe laptop în cel mult o secundă; „Asta!” ajunge ca marcaj în jurnal.

### B9. Spațiul Subtitrări

21:45-22:45

Lista textelor unui clip, cu timpul lor, editare pe loc și buton de aplicare, care cheamă corectarea din A10. Cele două stiluri puse alături pe același clip. Mărimile și culorile se aleg privind pe telefon.

Gata când: la C4, un cuvânt corectat în interfață apare în clip în cel mult 8 secunde.

### B10. Spațiul Detectare

23:00-00:30

Predă: ecranul care explică de ce a fost aleasă o fază.

Cum: semnalele ultimelor 2-5 minute (zgomotul sălii, mișcarea, lumina, energia muzicii, oamenii de pe scenă), cu vârful explicat prin linia de jurnal; scorul fazei curente, cum urcă în timp; jurnalul serii, cu căutare. Graficele se fac după skillul `dataviz`.

Gata când: pe proba de 10 minute, fiecare fază are un vârf vizibil în cel puțin un semnal și linia de jurnal care îl explică.

### B11. Livrare, setări, „Adaugă un unghi”

00:30-02:00

Predă: ultimele ecrane.

Cum:
1. Livrare: coada pe stări, drepturile fiecărui clip, kitul serii (clipurile aprobate, cu textele de postare), codul QR.
2. Setări: profilul (ponderi, prag, lungimi, cadre împrumutate) și stilul lui, plafonul de cost, modul local, modul pe răspunsuri înregistrate.
3. „Adaugă un unghi”: omul alege fișierul, vede decalajul găsit și încrederea, alege unghiul și drepturile. Dacă imaginea e aceeași cu a sursei, dialogul o spune.
4. Starea fiecărei surse, cu decalajul, deriva și golurile de captură.

Gata când: la C5, un unghi se adaugă și un profil se schimbă fără terminal. Dacă A12 a fost redus, dialogul arată doar decalajul găsit și încrederea.

### B12. Cifre, README, declarații

02:15-03:45 · efort low

Pagina „Cifre”, din ce măsoară A13, cu graficul suprapunerii peste momentele reluate. Ciorna README. `DECLARATIONS.md` adus la zi din metadatele pachetelor Python și npm, cu licența fiecăruia; lista modelelor, cu licența și sursa. Ce are o licență nepotrivită se semnalează lui A.

### B13. Prezentarea și peretele de clipuri

03:45-05:00 · efort low spre medium

Citește și secțiunea 12. Prezentarea de cel mult cinci pagini, pusă la un link, cum cere predarea. Scenariul de 4 minute, pe secunde, cu cine apasă ce. „Peretele”: o grilă cu toate clipurile serii, pentru minutul cu dovada. Foaia cu întrebările probabile ale juriului; răspunsurile le scriu oamenii.

### B14. Finisajul pe proiector

05:15-06:30

O trecere pe spațiere, aliniere, stări goale și stări de eroare, la 1920 × 1080. Tastele rapide. Pornirea pe tot ecranul. Opțional, doar dacă D1 o cere și toate testele sunt verzi: fereastra de desktop făcută cu Tauri în jurul aceleiași interfețe. Se renunță la ea după 45 de minute fără rezultat.

### B15. Video-ul demo

06:30-08:00 · efort low

Din înregistrarea primei repetiții, un video de cel mult 2 minute, cu titluri scurte. Capturi pentru README. Video-ul stă la un link privat, deschis doar juriului și organizatorului, fiindcă arată material care nu se publică în afara evenimentului. Dacă organizatorul a răspuns la check-in că video-ul nu poate arăta filmările, se face doar din interfață, cu clipurile acoperite.

### B16. Documentele finale

08:00-09:15 · efort low

Corectura README și a declarațiilor, verificarea linkurilor, verificarea accesului la repo dintr-un alt cont, lista de predare bifată împreună cu oamenii.

## 11. Punctele de control

La fiecare punct de control, A unește ramurile, rulează testul scurt, pune eticheta și aduce copia stabilă la zi. Oamenii se uită 10 minute și spun ce nu le place. Dacă testul scurt pică, copia stabilă rămâne pe eticheta dinainte.

| Punctul | Ora | Ce se vede la masă |
|---|---|---|
| C1 | sâmbătă, 13:30 | sursele merg ca live și sunt sincronizate pe sunet, cu decalajul afișat; un buton scoate un clip vertical în vreo 10 secunde |
| C2 | 17:15 | jurnalul curge; cronologia arată secvențele pe unghiuri și curba; apare cartonașul unei faze, cu scor și motiv |
| C3 | 20:00 | faza devine singură clip vertical, tăiat pe bătăi între unghiuri; tabelul „De ce așa”; aprobare. Aceasta e prima versiune |
| C4 | 23:00 | decupajul urmărește subiectul; clipul are text, marcaj și două stiluri; ajunge pe telefon; „Asta!” merge |
| C5 | duminică, 02:15 | chatul schimbă clipul; surse separate sunt sincronizate și montate, dacă există material; un unghi se poate adăuga |
| C6 | 05:15 | cifre măsurate pe un set întreg; peretele de clipuri; reparațiile de calitate făcute |
| îngheț | 08:00 | varianta de demo, repetată de trei ori |

## 12. Prima versiune și demo-ul

### 12.1 La masă, pentru evaluatori

Copia stabilă rulează pe un set, de la C1 până la demo. Când se oprește cineva, 20 de secunde: „Un regizor automat pentru concerte. Urmărește transmisia sau camerele unui festival și scoate clipuri verticale cu fazele bune cât încă se cântă. Ăsta e de acum un minut.” Apoi îl lăsați să apese „Asta!” sau să scrie în chat.

### 12.2 Prima versiune, între 20:00 și 22:00

Un minut, de pe copia stabilă de la C3:

1. sursa merge ca live, iar pistele pe unghiuri se umplu;
2. apare o fază, cu scor și motiv;
3. clipul montat se redă, cu tabelul „De ce așa” alături;
4. o propoziție despre ce urmează peste noapte: subiectul ținut în cadru, telefonul, chatul, cifrele.

La sfârșit, întrebați ce ar vrea să vadă dimineața. Răspunsul intră în lista de defecte de la C4.

### 12.3 Demo-ul de 4 minute

Omul 2 pornește presetul de demo cu 60-90 de secunde înainte ca Omul 1 să înceapă, cât se schimbă echipele pe scenă. Vârful fazei alese cade în primele 15 secunde ale prezentării, iar clipul e gata în jurul minutului 1.

| Timp | Ce spunem și ce facem | Ce se vede |
|---|---|---|
| 0:00-0:20 | deschiderea: la un festival, momentele bune ajung pe telefon a doua zi; aici ajung cât încă se cântă | spațiul Montaj; sursa merge ca live; contorul de înregistrare |
| 0:20-1:00 | ce face aplicația, arătat pe ecranul viu: unghiurile, sincronizarea, curba | faza e detectată în direct; cartonașul cu scor și motiv |
| 1:00-1:40 | clipul e gata; îl redăm și citim două motive din tabel | clipul vertical tăiat pe bătăi; „De ce așa”; Aprobă |
| 1:40-2:10 | telefonul: clipul e deja acolo; apăsăm „Asta!” pentru alt moment | pagina de telefon |
| 2:10-2:40 | chatul: „fă-l mai scurt și pune mai mult public”; cât se reface, schimbăm stilul pe clipul vechi | celălalt stil în câteva secunde; varianta scurtă apare până la 2:40 |
| 2:40-3:20 | dovada: clipurile făcute peste noapte dintr-un set întreg și cifrele măsurate | peretele de clipuri; cifrele |
| 3:20-3:50 | unde se folosește: pe transmisia pe care festivalul o are deja sau pe camere separate; drepturi pe fiecare sursă; marcajul AI | 10 secunde dintr-un preset cu surse separate; dacă A12 a fost redus, panoul de surse cu decalajele și drepturile |
| 3:50-4:00 | încheierea: ce trebuie ca să meargă la următorul festival | |
| întrebări | „cereți-ne orice moment din set”: îl căutăm în jurnal și îl tăiem pe loc | căutarea din chat |

Două lucruri de spus deschis, dacă se întreabă: scorul e o judecată pe criterii, verificată față de ce a reluat publicul, și nu o garanție de viralitate; la o transmisie montată, cadrele de public pot fi împrumutate din același cântec, iar aplicația arată ora lor reală.

### 12.4 Plasele de siguranță

1. Fără internet, sau cu Redactorul lent, presetul de demo trece singur pe răspunsurile înregistrate la repetiție, iar bara de sus o arată.
2. În coadă stau clipuri de rezervă de la repetiții, marcate ca atare.
3. Video-ul înregistrat la 07:30 se redă de pe laptop.

### 12.5 Cifrele pe care le spunem

Se iau din `docs/cifre.md`, cum au ieșit: clipuri pe oră de concert, mediana timpului de la sfârșitul fazei la clipul gata, secunde de captură pierdute, costul Redactorului pe oră, câte din primele trei momente reluate de public au fost găsite, câte din zece clipuri s-ar posta fără corectură.

## 13. Dacă rămânem în urmă

Se taie în ordinea aceasta, de la primul la ultimul: fereastra de desktop; camera laptopului ca sursă; cadrul împărțit în două; subtitrările pe vorbă; căutarea în jurnal; chatul prin Redactor (rămân regulile simple); unghiul adăugat în montaj; spațiul Subtitrări; spațiul Detectare (rămâne curba din cronologie); a doua probă lungă; cadrele împrumutate; sursele separate mers cap-coadă.

Nu se taie: captura fără oprire, sincronizarea pe sunet, secvențele pe unghiuri, faza cu scor și motiv, montajul pe bătăi, clipul vertical verificat și marcat, reîncadrarea de bază, spațiul Montaj cu cronologia, telefonul cu aprobare, modul pe răspunsuri înregistrate, plasele de demo, declarațiile, predarea la 09:15.

Trei situații cu decizia luată dinainte:

- Dacă la 20:00 nu există clip montat automat, A continuă A7 și A8 până merge, iar A9 se scurtează cu timpul pierdut. Prima versiune se arată cu faza detectată și cu clipul la comandă.
- Dacă la 23:00 lista de defecte are mai mult de cinci rânduri grave, A12 se taie întreg și timpul lui trece la reparații, înaintea lui A11.
- Dacă la 05:00 proba lungă n-a ținut 60 de minute, A15 începe cu stabilitatea, iar demo-ul se face pe un set scurt.

## 14. Varianta cu un singur agent

Dacă lucrează doar A, interfața o face tot el, pe medium, iar orarul devine cel de mai jos.

| Interval | Ce face A |
|---|---|
| 10:00-10:45 | A0 și scheletul interfeței din B0, cu unealta de pregătire și probele |
| 10:45-11:45 | A1 |
| 11:45-12:25 | A2 |
| 12:25-13:20 | A3 |
| 13:20-14:20 | interfața minimă: Surse, Program, lista de clipuri, tabelul „De ce așa”, lista secvențelor pe unghiuri în locul cronologiei |
| 14:20-14:35 | C1 |
| 14:35-15:45 | A4 |
| 15:45-16:40 | A5 |
| 16:40-17:55 | A6 |
| 17:55-18:20 | cartonașul fazei din B5 și C2 |
| 18:20-19:40 | A7 |
| 19:40-20:20 | A8 |
| 20:20-20:40 | C3, prima versiune, în fereastra 20:00-22:00 |
| 20:40-22:10 | B4: cronologia |
| 22:10-23:40 | A9 |
| 23:40-00:50 | A10 |
| 00:50-02:00 | telefonul din B8, cu aprobare și „Asta!”, și trei butoane de re-tăiere: mai scurt, mai devreme, mai mult public |
| 02:00-02:15 | C4 și C5 împreună |
| 02:15-03:45 | A13 |
| 03:45-05:00 | A14 |
| 05:00-05:15 | C6; de aici, nimic nou |
| 05:15-06:30 | A15 |
| 06:30-08:00 | A16 |
| 08:00-09:15 | A17, cu README și declarații |

Ce cade în această variantă: A12; chatul din A11, din care rămân cele trei butoane; spațiile Detectare, Subtitrări și Livrare (rămân curba din cronologie, corectarea textului în Program și codul QR în bara de sus); pagina de cifre (cifrele intră direct în README). Oamenii preiau fișierul de adevăr din B3, prezentarea și video-ul demo.

Prima versiune se arată fără cronologie: unghiurile apar ca listă. În demo, rândul cu chatul devine cele trei butoane, iar rândul cu surse separate arată drepturile și marcajul.

## 15. Creditele

- Blocurile cele mai scumpe sunt cele pe xhigh: A3, A6, A7, A9 și A12. A14 poate deveni scump dacă un defect e greu.
- Dacă prima sesiune pornește la 10:00, ferestrele de utilizare de 5 ore sunt 10-15, 15-20, 20-01, 01-06 și 06-11. Cea mai încărcată e 15-20: două blocuri pe xhigh și drumul spre prima versiune.
- A și B merg pe conturi diferite, dacă se poate. Altfel, B se oprește primul.
- Fiecare bloc pornește într-o sesiune nouă. În interiorul blocurilor nu se pornesc subagenți.
- Agenții nu citesc jurnalele întregi ale lui ffmpeg și nu deschid planșe la rezoluție mare. Testele repetate rulează pe răspunsuri înregistrate.

Când o fereastră se apropie de capăt, ordinea e: se oprește B; A coboară de la xhigh la high; blocurile elastice trec pe varianta redusă; se trece pe contul de rezervă. Dacă nu există cont de rezervă, până la resetare oamenii fac ce nu cere agent (lista de defecte, repetiția, prezentarea), iar aplicația rămâne pe ultima etichetă.

Banii pentru Redactor sunt separați de abonamente și au plafonul de la D3.

## 16. Predarea

Termenul e duminică la 10:00 (art. 5.5). Lista se bifează între 08:00 și 09:30.

- [ ] eticheta `final` pe `main`, pusă la 08:00
- [ ] README: ce face, cum se pornește, ce am construit în cele 24 de ore, limitele, cifrele
- [ ] `DECLARATIONS.md`: biblioteci cu licențe, modele, seturi de date, unelte AI, ce parte e făcută cu AI, faptul că planul a fost scris înainte
- [ ] verificările trec: nicio cheie în istoric, niciun video sau audio, nimic din materialele organizatorului, niciun răspuns înregistrat
- [ ] acces de citire la repo pentru conturile comunicate de organizator
- [ ] prezentarea, de cel mult cinci pagini, la un link
- [ ] video-ul demo, de cel mult 2 minute, la un link privat
- [ ] toate linkurile deschise dintr-un cont străin
- [ ] trimis la 09:15, confirmat la 09:30
- [ ] după anunțarea câștigătorilor: materialele organizatorului și clipurile făcute din ele se șterg, dacă organizatorul nu spune altfel (art. 9.3); repo-ul rămâne accesibil cel puțin 12 luni (art. 5.5)

## 17. Riscuri

| Riscul | Cum îl vedem | Ce facem |
|---|---|---|
| ffmpeg nu poate pune text pe imagine | A2 se oprește la pornire | `ffmpeg-full` instalat înainte de 10:00; de avarie, textul se pune ca imagini suprapuse |
| laptopul se încălzește și încetinește | timpul de randare crește în proba lungă | treptele de reducere din A13; o singură randare o dată; laptopul pe un suport cu aer |
| un agent strică ce mergea | testul scurt pică la un punct de control | sesiune nouă pe bloc, `STATE.md`, etichetele la care ne putem întoarce |
| cei doi agenți se calcă pe fișiere | conflicte la unire | ramuri și dosare separate; contractul îl schimbă doar A |
| se termină creditele | sesiunea nu mai pornește | ordinea din secțiunea 15 |
| internetul sălii e slab | instalările și apelurile întârzie | cache-urile încălzite dinainte; hotspot; răspunsuri înregistrate |
| Redactorul e lent sau scump | latența notată după A6; contorul de cost | decizia locală pornește montajul; efort mic; plafon pe oră |
| unghiul unei secvențe e greșit | secvențe pe pista greșită în cronologie | încrederea mică scoate secvența din montaj; pragul se reglează în A14 |
| filmările sosesc târziu sau nu au faze limpezi | la primul test cu video; între 14:00 și 15:00, când oamenii se uită la ele | construcția merge pe ce există; echipa de research primește înapoi cerințele din 6.7, cu ce a lipsit |
| clipul arată slab la 23:00 | lista de defecte de la C4 | A12 se taie și timpul lui trece la reparații |
| nu există material cu surse separate | la 00:30, când începe A12 | blocul testează doar mecanica; în prezentare spunem ce am testat |
| un evaluator trece când nimic nu merge | copia stabilă e oprită | copia stabilă nu se oprește pentru lucru; se schimbă doar la punctele de control |
| demo-ul live pică | la repetiții | cele trei plase din 12.4 |
| suntem întrebați ce am adus de acasă (art. 5.2) | la check-in sau la masă | istoricul git începe sâmbătă la 10:00; am adus planul, schițele, cercetarea și datele, toate trecute în declarații |

## 18. Față de planurile existente

Planurile lui Codex și Gemini și planul meu din 10 decembrie rămân neatinse. Acesta le pune pe ore și spune ce am păstrat din fiecare.

| De unde | Ce am păstrat | Unde e acum |
|---|---|---|
| Codex | unitatea de montaj e momentul; faza rămâne deschisă până vine reacția; propunerile suprapuse se unesc | A6 |
| Codex | scorul e separat de încredere | 6.5, A6 |
| Codex | clipul arată cauza și reacția | capetele ferestrei din A6 și A7 |
| Codex | probe de acceptare scrise ca lucruri care se pot observa | liniile „Gata când” din toate fișele |
| Codex | scriere în fișier temporar și verificare înainte de livrare; vizibilitatea judecată pe toată durata cadrului; limită de mărire | A2, A9 |
| Gemini | două viteze: analiză ușoară tot timpul, analiză fină doar pe clip | 6.5, A4, A9 |
| Gemini | regulile de „fără oprire” și supraveghetorul | A1, A13 |
| Gemini | transmisia deja montată cere detectarea tăieturilor | A4; a devenit intrarea principală |
| Gemini | șabloane fixe, zone rezervate, marcaj AI, corectarea subtitrărilor, chat de re-tăiere | A10, A11, B9 |
| Gemini | controlul costului: cache, plafon, răspunsuri înregistrate | A6 |
| planul meu din 10 decembrie | jurnalul serii citit întreg de Redactor; „doar text” către Claude; butonul „Asta!”; etichetele de drepturi; două copii, stabilă și de lucru; puncte de control; ordinea de tăiere | 6.3, 6.5, 7.3, 11, 13 |

Ce am schimbat față de planul meu din 10 decembrie: nu mai filmăm echipa și nu mai avem microfon, deci vitrina e copia stabilă care rulează pe un set; sincronizarea și montajul pe bătăi au trecut înaintea subtitrărilor; au apărut împărțirea transmisiei pe unghiuri, cadrele împrumutate și unghiul adăugat; orele de somn și rolurile sunt gândite pentru oameni care supraveghează agenți; predarea s-a mutat la 09:15.

## Surse

- Regulamentul, descărcat pe 11 decembrie 2026 de la https://hackstage.ai/rules; pagina concursului, https://hackstage.ai/.
- Programul de pe Discordul concursului, văzut pe 11 decembrie: check-in 08:00-09:30, start 10:00, prima versiune între 20:00 și 22:00.
- [`continuare aplicatie plan claude.md`](continuare%20aplicatie%20plan%20claude.md), [`continuare aplicatie plan codex.md`](continuare%20aplicatie%20plan%20codex.md), [`continuare aplicatie plan gemini.md`](continuare%20aplicatie%20plan%20gemini.md), [`IDEI.md`](IDEI.md).
- Schițele: „Radar” și „Telefonul producătorului” sunt în pull requestul 3; „Montaj”, în stil Premiere, e deocamdată doar pe laptop, în `design/nle/out/`.
- Ce am verificat pe laptop pe 11 decembrie: MacBook Air M5 cu 24 GB și 90 GB liberi; `ffmpeg` 9.0.2 fără libass; `ffmpeg-full` 9.1 disponibil în Homebrew; Node 26; Python 3.11; Rust neinstalat.
- Testul de împărțire pe unghiuri cu CLIP, făcut pe 11 decembrie pe setul INNA de 23 de minute.
- Modelele, prețurile și regulile de cache ale API-ului Claude, din documentația Anthropic consultată pe 11 decembrie; prețurile se verifică din nou sâmbătă dimineață.
