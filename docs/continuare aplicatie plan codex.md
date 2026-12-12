# continuare aplicatie plan codex

## Ce face modul Studio

Artistul se oprește între piese, cineva din public îi strigă ceva, iar toboșarul răspunde cu o singură lovitură. Clipul bun începe cu întrebarea, arată toboșarul la timp și lasă loc pentru râsul din sală. Până începe piesa următoare, clipul poate fi deja în lista de publicare. În tot acest timp, laptopul continuă să înregistreze fiecare cameră selectată.

Studio este modul pentru cluburi și festivaluri descris în [IDEI.md](IDEI.md). Modul existent pornește de la un fișier și un interval ales. Prototipul produce o listă de cadre (`edl.json`), o traiectorie pentru decupaj și un export 1080×1920. Planul proiectului raportează aproximativ 2,2 minute de procesare pe minut de material pe Mac-ul M5 testat. În Studio, unitatea de montaj devine **momentul**. Poate începe în timpul unei piese și se poate termina în pauza de după ea. [Stadiul prototipului](PLAN.md) · [Fluxul actual](../src/autodirector/pipeline.py)

## Ce funcționează deja și ce aș îmbunătăți întâi

Am rulat suita existentă pe codul prototipului și au trecut toate cele 32 de teste. Am confruntat rezultatele cu rapoartele celor două piese și am inspectat patru imagini din exportul vertical la momentul cu toboșarul descris mai jos. Cele două piese provin de la aceeași trupă și aceeași cameră. Comportamentul în alt club și latența unui concert live rămân de măsurat.

| Funcție | Ce este deja verificabil |
|---|---|
| Analiză muzicală și regie | Pipeline-ul separă instrumentele, estimează ritmul, urmărește muzicienii, atribuie roluri și explică fiecare schimbare de cadru. Cele două exporturi au duratele de 179 s și 102 s. Rapoartele găsesc 37, respectiv 18 tăieturi, toate pe ritmul **detectat**. [Verificare „Learn to Fly”](../out/sld_learn_to_fly/verify.json) · [Verificare „Man! I Feel Like a Woman!”](../out/sld_man_i_feel/verify.json) |
| Rolul lui Claude | Integrarea opțională existentă identifică rolurile muzicienilor din imagini și salvează răspunsul. Scorul editorial al unui moment, transcrierea și alegerea limitelor clipului sunt funcții de construit. Răspunsurile salvate oferă deja un model de lucru pentru teste repetabile fără cost pe rulare. [Integrarea actuală](../src/autodirector/hosted.py) |
| Imagine și livrare | Camera virtuală urmărește subiectul, netezește mișcarea și limitează zoomul. Exportul produce MP4 vertical H.264 cu audio AAC și un al doilea video de diagnostic. Viewer-ul existent permite verificarea deciziilor după procesare. [Camera virtuală](../src/autodirector/camera.py) · [Viewer](../viewer/README.md) |

### 1. Scurtarea timpului până la MP4

Pe fragmentul de 179 s, etapa care scrie clipul vertical **și** videoul de diagnostic a durat 106,92 s. Pe fragmentul de 102 s a durat 76,82 s. Prima optimizare de încercat este un export de livrare care scrie doar verticalul și sare peste desenarea suprapunerilor de diagnostic. La nevoie, editorul poate genera ulterior diagnosticul din aceleași decizii. **Probă:** randăm aceleași două liste de cadre în ambele moduri, cu aceeași sursă și aceiași parametri. Comparăm timpul etapei, numărul de cadre, durata audio și cadrele verticale decodate. Măsurăm apoi separat o rulare completă de la zero și una cu analiza în cache. Câștigul de timp rămâne de măsurat. [Randare](../src/autodirector/render.py) · [Timpi pentru 179 s](../out/sld_learn_to_fly/timings.json) · [Timpi pentru 102 s](../out/sld_man_i_feel/timings.json)

### 2. Alegerea unui cadru în care se vede cine cântă

Între **158,42 și 162,72 s** în „Learn to Fly”, lista de montaj alege toboșarul. Detecția lui acoperă 33% din acel plan. În export se vede cum basistul intră în prim-plan și îl acoperă parțial. Totuși, verificarea globală raportează centrul subiectului în decupaj în 99,78% dintre cadrele verificate. Verificatorul sare peste cadrele fără detecție, iar centrul încadrării singur spune puțin despre vizibilitatea feței sau a instrumentului.

Propun ca regia să evalueze vizibilitatea pe **durata următorului plan**, inclusiv suprapunerea cu alt muzician. Poate scurta cadrul, alege planul larg sau, în Studio, trece pe o cameră cu vedere liberă. În raport afișăm separat durata fără detecție și durata cu subiect vizibil în decupaj. **Probă:** revizuim intervalul de mai sus alături de un prim-plan curat. Pe primul, editorul trebuie să poată urmări accentul de tobe sau să înțeleagă scena din planul larg. Pe al doilea, o singură detecție ratată nu trebuie să provoace o tăietură. [Lista de cadre și acoperirea detecției](../out/sld_learn_to_fly/edl.json) · [Calculul indicatorului](../scripts/verify.py)

### 3. Păstrarea replicilor chiar în modul de import existent

Astăzi operatorul alege începutul și durata fragmentului. Regia schimbă cadrele după bătăile detectate și închide ultimul cadru la sfârșitul intervalului ales. În codul verificat, o pauză dintre piese poate rămâne în export dacă a fost inclusă la import. Lipsește selecția automată care înțelege că replica merită propriul clip.

Putem valida această parte pe un concert înregistrat, înainte de integrarea camerelor live. Se transcrie local dialogul cu timpi, se marchează începutul replicii și sfârșitul reacției, iar intervalul este trimis randării verticale. **Probă:** aceeași înregistrare conține finalul unei piese, o întrebare, răspunsul publicului și începutul piesei următoare. Clipul trebuie să includă primul cuvânt și reacția completă chiar dacă în pauză nu există niciun beat. Cele două piese de referință rămân probe pentru montajul muzical. [Intrarea pe fișier](../src/autodirector/pipeline.py) · [Deciziile de tăiere](../src/autodirector/director.py)

### 4. Detectarea unui export incomplet înainte de livrare

Dacă decodorul termină devreme, randarea scrie un avertisment. Când encoderele ies cu succes, etapa poate fi înregistrată ca terminată, iar cache-ul verifică existența fișierelor. Un MP4 scurt ar putea astfel ajunge la artist. Propun să scriem într-un fișier temporar, să verificăm pista audio, pista video și durata față de intervalul solicitat, apoi să marcăm exportul ca gata. **Probă:** întrerupem decodarea la jumătatea unui fragment. Clipul incomplet trebuie să rămână în afara listei de livrare. La reluare apare un singur export complet. O diferență normală de rotunjire de un cadru la capătul intervalului este acceptabilă. [Finalizarea randării](../src/autodirector/render.py) · [Cache-ul etapelor](../src/autodirector/common.py)

### 5. Prim-planuri mai clare din aceeași cameră

Cele mai strânse decupaje din cele două piese măresc imaginea sursă de aproximativ 2,41 ori pentru a umple verticalul de 1080×1920. Prototipul calculează deja mărirea pentru fiecare plan. Propun să folosim această valoare în alegerea încadrării. Dacă un prim-plan cere prea multă mărire, încercăm un plan mediu cu artistul și instrumentul în cadru. **Probă:** exportăm ambele variante pentru aceleași momente, le comparăm pe telefon și alegem limita de mărire la care se mai disting fața și gestul. Păstrăm rezultatul ca setare pentru camera respectivă. [Încadrări în „Learn to Fly”](../out/sld_learn_to_fly/edl.json) · [Încadrări în „Man! I Feel Like a Woman!”](../out/sld_man_i_feel/edl.json)

## Traseul unei seri

1. **Înainte de concert**, tehnicianul alege camerele, le denumește după unghi, selectează mixul audio și salvează configurația sălii. La următoarea pornire, laptopul se reconectează automat la sursele configurate. Proba de sunet verifică imaginea, sincronizarea, discul și capacitatea laptopului la numărul de camere ales.
2. **În timpul concertului**, fiecare sursă scrie continuu în segmente locale. În paralel, aplicația ține un jurnal cu ce s-a spus, ce s-a văzut și când a reacționat publicul. Ultimele cinci minute sunt contextul disponibil. Primul moment poate fi detectat după primele secunde ale serii.
3. **Când apare un moment**, aplicația rezervă imediat materialul relevant. Claude evaluează momentul și propune începutul, finalul și unghiurile. Dacă artistul pregătește o glumă, momentul rămâne deschis până la poantă și la reacție. Două camere care surprind același gest contribuie la un singur montaj.
4. **Când clipul e gata**, apare cu previzualizare verticală, subtitrări unde există vorbire și o explicație scurtă a selecției. Artistul îl poate descărca, aproba sau respinge. Dacă a activat publicarea automată pentru concert și contul respectiv, clipurile eligibile intră direct în coada de publicare.

## Cum curge materialul prin laptop

| Componentă | Decizie de implementare |
|---|---|
| Intrări video și audio | Pentru primul club se alege ieșirea disponibilă la regie, de exemplu un flux SRT sau o intrare HDMI/SDI prin placă de captură. Dacă mixerul dă doar programul final, aplicația poate monta din acel semnal. Pentru alegerea unghiurilor sunt necesare ieșiri individuale de la camere. Mixul de sală sau de la consolă este pista audio principală. Un microfon de ambianță poate ajuta la detectarea reacțiilor. |
| Timp comun | Fiecare segment primește ID de cameră, început, final și poziție pe ceasul concertului. Se folosește timecode comun când există. Altfel, o bătaie din palme la probă fixează decalajul, iar sunetul comun permite corecții periodice. O cameră care revine după deconectare reintră în montaj după resincronizare. |
| Memorie pe disc | Câte un proces de captură pe sursă scrie segmente decodabile independent, de ordinul a două secunde. Un index local păstrează o fereastră mobilă de cel puțin cinci minute. Un candidat rezervă segmentele necesare până la export sau respingere. La 4 camere × 20 Mbit/s, cinci minute înseamnă aproximativ 3 GB, la care se adaugă materialul rezervat, copiile de analiză și exporturile. |
| Observare continuă | Un proces separat transcrie incremental pe laptop și păstrează timpii replicilor. Din imagini de rezoluție mică extrage mișcare, gesturi, vizibilitatea subiectului și schimbări de scenă. Din audio urmărește vorbire, pauze, muzică și reacții față de nivelul obișnuit al sălii. Eșantionarea vizuală periodică acoperă și momentele tăcute. |
| Decizie și montaj | Procesul de analiză citește segmentele finalizate. Cozile pentru Claude, export și publicare sunt independente de captură. Modelul propune o listă de cadre, iar aplicația verifică intervalele și sursele înainte să decupeze originalele. Randarea primește doar intervalul selectat. |

## Ce primește Claude și cum alege un moment

La fiecare interval scurt se adaugă observațiile noi în jurnal. Pentru un candidat se compune un pachet cu replica și timpii ei, observațiile vizuale pe cameră, reacția sălii și contextul relevant din ultimele cinci minute. O trecere periodică peste jurnal poate recupera un schimb de replici sau un gest discret pe care detectorul rapid l-a ratat. În producție, acolo unde materialul poate fi trimis, se pot include și câteva cadre etichetate cu sursa și timpul. În profilul HACKSTAGE se aplică regulile deja documentate în proiect. Analiza imaginilor rămâne locală, iar exemplul trimis la Claude folosește observații text fără date personale și replici fictive pentru demo. [Documentația Claude pentru imagini](https://platform.claude.com/docs/en/build-with-claude/vision) · [Condițiile demo-ului](PLAN.md)

Pentru fiecare propunere, Claude întoarce tipul momentului, începutul, punctul culminant, finalul, sursele preferate, scorul, încrederea și dovezile cu timpi. Poate decide că încă lipsește finalul sau că intervalul merită ignorat. Aplicația reunește propunerile din ferestre suprapuse după timp și eveniment. Un răspuns întârziat poate actualiza un candidat deschis. Un clip deja publicat își păstrează identitatea.

**Scorul de viralitate** este o prioritate editorială de la 0 la 100. Ca punct de pornire, se acordă până la 25 de puncte pentru cât de repede te prinde începutul, 25 pentru poantă sau forța gestului, 20 pentru cât de ușor înțelegi scena fără context, 15 pentru reacția observabilă și 15 pentru calitatea imaginii și a sunetului. Un artist care ține sala în tăcere înainte să lase microfonul poate obține scor mare și fără aplauze. Încrederea în observații se păstrează separat. Pragul de publicare se calibrează comparând selecțiile cu ale unui editor, pe mai multe concerte. Încrederea mică trimite clipul la revizuire.

**Montajul urmărește sensul momentului.** La dialog păstrează întrebarea, replica și reacția. La un gest fără cuvinte ține cadrul suficient ca spectatorul să-l vadă. La un accent muzical poate folosi tăietura pe ritm. Dacă prim-planul pierde subiectul, folosește camera largă. Pista audio rămâne continuă când se schimbă unghiul. Fonturile, animațiile și poziția subtitrărilor vin din șablonul ales pentru client.

## Ordinea de construcție și probele de acceptare

| Etapă | Ce se livrează | Cum știm că funcționează |
|---|---|---|
| 1. Captură continuă | O sursă reală și un fișier redat la viteza concertului, pentru probe repetabile. Segmente pe disc, index temporal și export manual al unui interval recent. | În timp ce se exportă un interval de 20 s, următoarele 20 s intră complet și pot forma al doilea clip. Se verifică timpii și conținutul la îmbinări. |
| 2. Primul clip ales de Claude | Jurnal incremental, candidați deschiși, scor cu motiv și export vertical automat dintr-o cameră. În testele repetabile se folosesc răspunsuri Claude salvate. | Pe o înregistrare autorizată și adnotată se verifică separat o glumă între piese, un gest tăcut, un moment muzical și un interval banal. Editorul verifică începutul, finalul și dacă subtitrarea redă replica. |
| 3. Regie multicameră | A doua cameră, mix comun și listă de cadre cu identificator de sursă. Configurația sălii se încarcă automat. | Un apel al artistului și răspunsul publicului apar într-un singur clip din două unghiuri. La deconectarea unuia, cel rămas continuă. Se verifică sincronul la începutul și la finalul probei. |
| 4. Publicare în timpul show-ului | Listă locală de clipuri cu stări distincte pentru randare, aprobare, trimitere și confirmare. Se integrează întâi o singură platformă, pe un cont autorizat. | Un clip aprobat ajunge o singură dată pe contul de test în timp ce intră alt moment. După timeout se verifică starea trimiterii anterioare înainte de reîncercare. Dacă platforma nu permite postare directă pentru cont, MP4-ul și textul rămân disponibile pentru publicare manuală. |
| 5. Probă în club | Rulare de două ore pe laptopul și cu sursele vizate, întâi în paralel cu regia sălii. | Se simulează întreruperea internetului, căderea unei camere, o randare lentă și repornirea procesului de analiză. Se compară segmentele capturate cu semnalul sursă, se măsoară întârzierile și se verifică reluarea fără clipuri duplicate. |

**Ținte propuse pentru pilot.** Pentru două camere 1080p și clipuri de 15–30 s, cel puțin 95% dintre exporturi să fie gata în 60 s de la finalul momentului. Se măsoară separat timpul până la confirmarea platformei. Obiectivul de continuitate este zero secunde lipsă din sursele sănătoase din cauza analizei, randării sau publicării. Rezultatele se raportează împreună cu modelul laptopului, sursele, rezoluția, durata și costul Claude pe oră. Pentru calitate, un editor marchează momentele înaintea testului. Se numără câte au fost găsite, câte clipuri ar posta și câte duble sau poante tăiate apar.

**Când laptopul sau rețeaua nu țin pasul**, captura are prioritate. Se reduc întâi cadrele trimise la analiză și numărul de randări simultane. Coada și starea clipurilor se salvează local, cu un plafon de apeluri și cost API pe oră. Fără internet, jurnalul și candidații continuă local, iar evaluarea și publicarea se reiau din coadă. La spațiu redus se eliberează segmentele expirate și se semnalează cât timp de captură mai încape. O sursă fără semnal sau un laptop oprit lasă un gol explicit în jurnal. Pentru continuitate inclusiv la pierderea laptopului, instalația de festival ar necesita un recorder independent.

**Prima demonstrație** încape într-o singură scenă. Artistul schimbă o replică cu sala, Claude identifică momentul, iar clipul vertical apare în timp ce pe monitorul live se vede deja următoarea piesă. O a doua selecție, din acea piesă, dovedește că prima randare a lăsat captura să continue. Pentru construcția de concurs, prototipul existent servește drept referință de comportament, conform delimitării din [planul HACKSTAGE](PLAN.md).

## Momentul serii pe telefonul artistului

Când artistul coboară de pe scenă și întreabă „Ați prins faza aia?”, își poate deschide telefonul și vedea clipul. Dacă a autorizat publicarea automată și platforma a confirmat-o, poate deschide direct postarea. Pariul pentru Studio este că aplicația poate recunoaște ce a fost aparte **pentru artistul acesta, în seara aceasta**.

Există deja produse care propun regie multicameră la concerte și generare automată de clipuri din transmisiuni live. Diferența pe care merită să o demonstrăm este alegerea editorială. Din douăzeci de momente bine filmate, pe care și l-ar dori artistul pe telefon și de unde trebuie să înceapă clipul ca să înțeleagă faza și cineva care a lipsit? [Orfeon](https://www.orfeon.live/) · [Anunțul AI Highlight Agent](https://en.atpress.com/news/643128)

### Ordinea propusă

1. **Închidem traseul până la telefon.** Prima instalație folosește un club, un artist, două camere și un cont social autorizat. La proba de sunet, artistul alege ce tipuri de momente pot fi publicate automat și care cer aprobare. În timpul show-ului primește fie clipul vertical, cu aprobare dintr-o atingere, fie linkul postării confirmate de platformă. Pentru fiecare moment înregistrăm când s-a încheiat, când a ajuns clipul pe telefon și când a devenit accesibilă postarea. O trimitere încă în curs rămâne vizibilă ca atare.
2. **Montăm cauza și reacția.** Solistul întinde microfonul, cineva cântă versul greșit, iar solistul izbucnește în râs. Râsul poate declanșa selecția. Din ultimele cinci minute, regia recuperează gestul în plan larg, păstrează răspunsul de pe microfonul de ambianță și trece la camera apropiată pentru reacție. Verificăm separat un schimb de replici, un gest fără cuvinte și o surpriză muzicală. Pentru fiecare, un spectator care n-a fost în sală trebuie să poată spune ce a declanșat reacția.
3. **Construim memoria de turneu.** La prima seară folosim setlistul și câteva clipuri alese de artist. Pentru serile următoare păstrăm, pe piesă, reperele muzicale, interacțiunile observate și ce momente a ales sau a respins artistul. Comparăm interpretările aceleiași piese după refren, pauză sau intrarea instrumentelor, astfel încât o diferență de tempo să nu pară o surpriză. De exemplu, artistul lasă sala să cânte refrenul în fiecare seară, dar la Cluj publicul continuă încă opt măsuri după ce trupa s-a oprit. Acele opt măsuri și reacția trupei dau motivul pentru selecție. Preferințele artistului ajustează propunerile viitoare, iar regulile de publicare rămân cele alese de el.

### Proba pe trei concerte consecutive

Lucrăm cu aceeași trupă. După fiecare show, înainte să vadă propunerile aplicației, artistul și persoana care îi gestionează contul social notează independent câte trei faze pe care ar fi vrut să le posteze. Pentru ca această comparație să rămână posibilă, în cele trei seri notificările ajung pe telefonul de probă al echipei. Folosim un cont de test pentru a verifica și publicarea automată. După ce listele au fost scrise, cei doi deschid selecția pe telefon.

| Ce urmărim | Cum judecăm proba |
|---|---|
| A prins ce a contat pentru artist? | Ținta este să regăsim în selecție cel puțin două dintre cele trei alegeri ale artistului **în fiecare seară**. Raportăm separat suprapunerea cu alegerile persoanei de social. Două unghiuri ale aceleiași faze contează o singură dată. |
| A montat clipul suficient de bine? | În fiecare seară, artistul alege cel puțin un clip pe care îl publică exact în forma livrată. Pentru celelalte notăm concret ce ar schimba, de exemplu „lipsește întrebarea” sau „ai tăiat înainte de reacție”. |
| Cât e de utilă selecția pe telefon? | Numărăm câte propuneri a răsfoit artistul până la primul clip pe care l-ar posta și câte a respins în total. În același raport trecem timpii de livrare pe telefon și de confirmare a postării. |
| Ajută memoria de turneu? | Pentru serile doi și trei comparăm selecția cu și fără istoricul concertelor, folosind aceeași filmare și același număr de propuneri. Artistul vede variantele fără etichete și indică ce selecție surprinde mai bine seara respectivă. |

Proba reușește când artistul își amintește faza preferată, o găsește pe telefon și ar publica montajul așa cum l-a primit.
