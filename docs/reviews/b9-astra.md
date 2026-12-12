## Probleme critice

1. **Editările nesalvate dispar automat când intră un clip nou.**  
   `web/src/pages/Subtitrari.tsx:309–331`, `web/src/store/state.ts:291–321`  
   Un `clip.created` poate schimba selecția chiar în timp ce operatorul scrie. Editorul resetează toate câmpurile și anulează cererea în curs. Aceeași pierdere apare la schimbarea manuală a clipului.  
   **Reparație:** păstrează editările separat pentru fiecare pereche `started_at + clip.id`. Blochează selecția automată cât există modificări nesalvate. Golește editările la schimbarea serii.

2. **Un `clip.updated` poate duce la suprascrierea corecturilor venite de pe server.**  
   `web/src/pages/Subtitrari.tsx:309–353, 488–495`  
   Editorul se reinițializează exclusiv când se schimbă cheia clipului. Dacă A10 trimite subtitrări noi pentru același clip, câmpurile rămân vechi, iar `isDirty` devine adevărat chiar fără intervenția operatorului. Următoarea aplicare poate trimite datele vechi peste cele noi.  
   **Reparație:** păstrează versiunea inițială a datelor, actualizează automat câmpurile nemodificate și semnalează conflictele pentru cele editate local.

3. **Jurnalul produce subtitrări false în modul live.**  
   `web/src/lib/subtitles.ts:56–73`, `engine/signals/analyze.py:318–320, 377–378`  
   Motorul actual scrie în jurnal mesaje precum „2:13 Se vorbește (fără muzică).”. B9 le transformă în replici și le poate trimite către A10 ca subtitrări reale.  
   **Reparație:** folosește jurnalul doar pentru identificarea intervalelor cu vorbire. Textul trebuie să provină din transcrierea A10 sau din introducerea manuală.

4. **Interfața confirmă aplicarea înainte să existe clipul corectat.**  
   `web/src/lib/api.ts:167–168, 192–193`, `web/src/pages/Subtitrari.tsx:534–538, 597–605`  
   Orice `2xx`, inclusiv `202 Accepted` fără clip, produce mesaj de succes și actualizare locală. Dacă randarea ulterioară eșuează, operatorul crede că modificarea a fost aplicată. Criteriul B9 de 8 secunde rămâne neverificat.  
   **Reparație:** diferențiază cererea acceptată de randarea terminată. Confirmă succesul după primirea versiunii corespunzătoare prin `clip.updated`, cu eroare explicită dacă randarea eșuează.

## Probleme de gravitate mare

5. **Aplicarea textelor și schimbarea stilului pot concura.**  
   `web/src/pages/Subtitrari.tsx:483–495, 535–539, 559–583, 598–605`  
   Gărzile împiedică două apăsări pe aceeași comandă, dar permit simultan `/texts` și `/style`. Prima cerere poate trimite stilul vechi. Verificarea `curClip === reqClip` poate ignora al doilea răspuns, deși afișează succes.  
   **Reparație:** serializează modificările pentru același clip și dezactivează ambele comenzi cât există o cerere în curs.

6. **Replicile pot depăși durata clipului.**  
   `web/src/lib/subtitles.ts:40–42, 78–84`, `web/src/pages/Subtitrari.tsx:463–474`  
   Am reprodus în memorie un clip de 10 secunde cu replica `9,94–10,00`. Rezultatul trimis către API este `9,9–10,1`. Introducerea manuală a începutului la secunda 10 produce finalul 10,2. A10 poate respinge cererea cu `422`.  
   **Reparație:** limitează începutul la `durata − durata_minimă`, validează finalul după rotunjire și repetă validarea înainte de POST.

7. **Derivarea din jurnal introduce replici din afara clipului și suprapuneri.**  
   `web/src/lib/subtitles.ts:56–67, 102–105`  
   Pentru intervalul `[10, 20]`, am verificat că sunt incluse și liniile de la 9,6 și 20,4. Două linii la 11 și 11,2 generează replicile `1–4,2` și `1,2–4,4`. Prima o ascunde aproape complet pe a doua.  
   **Reparație:** filtrează strict intervalul clipului, unește sau separă explicit replicile apropiate și folosește intervale fără suprapunere, cu capătul final exclus.

8. **Adăugarea manuală poate crea replici complet ascunse.**  
   `web/src/pages/Subtitrari.tsx:442–456, 463–476`  
   Dacă ultima replică ajunge la finalul clipului, fiecare apăsare pe „Adaugă replică” plasează încă una în ultima secundă. Modificarea timpilor permite și inversarea ordinii din listă.  
   **Reparație:** caută un interval liber, sortează cronologic și semnalează suprapunerile înainte de aplicare.

9. **Textele nu sunt garantate în zona sigură la niciuna dintre scări.**  
   `web/src/pages/Subtitrari.tsx:77–80, 135–175, 180–218, 786–790`  
   Containerele respectă geometria rezervată, dar conținutul poate depăși înălțimea lor. Titlul, numele și marcajul organizatorului pot intra peste subtitrare sau coloana TikTok. Cuvintele lungi din `inline-block` pot depăși lateral zona. UGC agravează problema prin majuscule.  
   **Reparație:** dimensionează textele în funcție de cadru, limitează titlul la trei rânduri și verifică dimensiunile efective ale tuturor textelor înainte de aplicare.

10. **Redarea se poate desincroniza la blocarea sau schimbarea sursei video.**  
    `web/src/pages/Subtitrari.tsx:113, 355–397`  
    Ambele apeluri `play()` ignoră erorile. Doar Label conduce sincronizarea. Dacă Label se blochează, UGC poate continua singur. Dacă se schimbă URL-ul păstrând aceeași durată și `hasVideo`, efectul poate rămâne legat de elementele video vechi.  
    **Reparație:** include sursa și cheia clipului în dependențele efectului, oprește ambele elemente la curățare și gestionează explicit `waiting`, `playing`, `ended` și erorile de pornire.

11. **Fallback-ul 404 ascunde și dispariția reală a clipului.**  
    `web/src/lib/api.ts:166, 191`, `web/src/pages/Subtitrari.tsx:524–532, 587–595`  
    Un `404 not_found` pentru un clip inexistent este tratat identic cu o rută A10 încă neimplementată. Interfața poate declara modificarea locală reușită și dezactiva reaplicarea.  
    **Reparație:** stabilește cu A10 coduri distincte pentru rută indisponibilă și clip inexistent. Folosește fallback-ul doar pentru primul caz. Mesajele contractuale `409/422` trebuie păstrate.

## Probleme de gravitate medie

12. **B9 presupune un contract A10 care încă nu există în 0.9.0.**  
    `web/src/lib/contract.ts:59–75`, `web/src/lib/subtitles.ts:13–17`, `web/src/pages/Subtitrari.tsx:493`, `CONTRACT.md:95, 143`  
    `Clip.subtitles` și cele două POST-uri sunt propuneri din `STATE-B.md`. Motorul actual livrează `style_id: "plain"`, dar B9 îl prezintă drept Label sau UGC activ și trimite acel stil inclusiv la simpla corectare a textului.  
    **Reparație:** formalizați schema în contractul A10, inclusiv răspunsurile și identificarea randării. Distingeți stilul efectiv de stilul previzualizat.

13. **Evidențierea cuvintelor inventează timpi egali.**  
    `web/src/lib/subtitles.ts:117–119`, `web/src/lib/contract.ts:59–64`  
    O replică de patru secunde cu patru cuvinte acordă fiecărui cuvânt exact o secundă, indiferent de vorbirea reală. Schema propusă nu poate transporta timpii pe cuvânt ceruți de A10.  
    **Reparație:** adăugați timpii individuali ai cuvintelor în schema comună și folosiți-i în previzualizare.

14. **Anularea cererilor nu acoperă complet citirea răspunsului.**  
    `web/src/lib/api.ts:167, 192`, `web/src/pages/Subtitrari.tsx:520–548, 583–615`  
    `res.json().catch(() => null)` înghite inclusiv anularea în timpul citirii corpului. Un răspuns `2xx` anulat în această etapă poate fi interpretat ca succes. Identitatea controllerului este verificată doar în `finally`.  
    **Reparație:** propagă `AbortError` și verifică `signal.aborted` plus identitatea cererii înaintea oricărei actualizări.

15. **O replică este afișată înainte de timpul ei.**  
    `web/src/pages/Subtitrari.tsx:622–627`  
    La pauză, la secunda zero, apare prima replică chiar dacă începe la secunda 15. Operatorul vede un cadru diferit de cel care ar trebui randat.  
    **Reparație:** afișează exclusiv replica activă sau oferă separat o mostră de stil.

## Probleme în teste

16. **Testul ocolește explicit defectul de sincronizare WebSocket.**  
    `web/e2e/test_subtitrari_b9.py:112–128`  
    După `clip.updated`, schimbă clipul și revine la el pentru a forța reîncărcarea câmpurilor. Astfel poate trece cu defectul de la punctul 2 prezent.  
    **Reparație:** elimină schimbarea artificială și testează separat actualizarea cu și fără editări nesalvate.

17. **Testul zonelor sigure poate trece chiar dacă lipsesc texte sau acestea se suprapun.**  
    `web/e2e/test_subtitrari_b9.py:49–63, 145–173`  
    Elementele absente sunt ignorate prin `continue`. Nu se verifică intersecțiile dintre texte, iar titlul de 65 de caractere este testat doar pentru apariția avertismentului.  
    **Reparație:** cere prezența fiecărui element așteptat și verifică geometria după introducerea textelor lungi, cu marcajul organizatorului, în ambele stiluri și la ambele scări.

18. **Testul de sincronizare acceptă o abatere prea mare și măsoară o singură dată.**  
    `web/e2e/test_subtitrari_b9.py:394–407`  
    Acceptă 350 ms diferență, deși implementarea încearcă să corecteze peste 80 ms. Două videoclipuri pornite independent pot trece testul.  
    **Reparație:** măsoară repetat, provoacă intenționat un decalaj și verifică recuperarea, pauza, reluarea și finalul comun.

19. **Testele HTTP nu demonstrează finalizarea B9.**  
    `web/e2e/test_subtitrari_b9.py:230–311, 409–442`  
    Răspunsurile sunt simulate. Nu se verifică `clip.updated` după aplicare, fișierul rezultat, limita de 8 secunde, `405`, `422`, dublu-clicul, anularea sau schimbarea serii în timpul cererii.  
    **Reparație:** adaugă scenarii cu răspuns întârziat, evenimente WebSocket concurente și verificarea numărului de POST-uri. La integrarea A10, verifică efectiv cadrul randat.

## Texte vizibile

20. **Au rămas formulări de dezvoltare și conținut artificial.**  
    `web/src/pages/Subtitrari.tsx:452, 530, 593, 863, 1007`  
    „Replică nouă pe scenă” poate ajunge accidental în clip. „Pentru testare”, „Serverul nu aplică încă...” și „sincronizat” inclusiv când nu există video descriu implementarea sau promit o stare neverificată.  
    **Reparație:** replică goală cu placeholder, „Modificările sunt vizibile doar aici”, „Adaugă o replică” și indicator de sincronizare bazat pe starea reală.

---

**Verificare:** commitul `82b616b` este HEAD pe `work-b`. TypeScript a trecut cu `tsc --noEmit -p tsconfig.app.json`. Am reprodus cazurile-limită ale timpilor în memorie. Nu am rulat pytest deoarece testele scriu capturi și fișiere video. Nu am modificat fișiere și nu am făcut commit.
