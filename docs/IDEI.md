# Idei pentru aplicație (discuție Tudor + Cristi, 9 decembrie 2026)

Strânse dintr-o discuție pe chat. Sunt idei, nu decizii finale, în afară de cele marcate **decis**.

## 1. Două moduri ale aplicației

### Modul de bază (utilizatorul obișnuit)

- Rămâne cum e acum: după concert încarci filmarea și primești clipul vertical, editat și tăiat pe ritm.
- Tudor: pentru un utilizator obișnuit, varianta de acum e deja foarte bună.
- Cristi: se pot rula separat tipuri diferite de clipuri. Aplicația extrage fiecare lucru în parte (de exemplu doar artistul) și îl împarte în clipuri.
- Fiecare clip se poate descărca separat.

### Modul avansat / „studio” (festivaluri, cluburi)

- Ideea lui Tudor: acum aplicația lucrează doar pe piese și taie când artistul vorbește între piese. Modul studio ar prinde **tot ce se întâmplă pe scenă**: momente amuzante, „aura farming”, interacțiuni cu publicul, adică genul de lucruri care prind pe social media.
- Toate camerele care filmează sau transmit live la festival trimit automat imaginea și în calculatorul unde rulează programul.
- La setup alegi doar camerele care contează (Cristi: „pretty much”).
- Programul analizează continuu, de exemplu ultimele ~5 minute, în timp ce imaginea continuă să intre. Face clipurile fără pauză.
- Claude dă fiecărui moment un **scor de viralitate** și face clipuri gata de postat, aproape în timp real.
- Comparația lui Tudor: ca un greffier care notează tot ce se întâmplă în sala de judecată, dar care în același timp editează și postează pe social media, cât procesul încă merge. Adică „o a doua echipă de filmare”, completă.
- Tehnic: poate fi făcut „agentic”, cu un orchestrator care rulează în fundal, fără interfață.
- Ce se setează la camere și la reguli e tot partea de setup.

### Pentru concurs

- Întrebare deschisă (Cristi): prezentăm aplicația pentru utilizatorul obișnuit, sau strict pentru festivaluri?

## 2. Unelte de editare

- Editare de subtitrări.
- Un chat în care spui ce vrei la video și aplicația face.

## 3. Aspectul clipurilor

- **Decis:** designul clipurilor (animații etc.) e **stabilit de noi**, nu generat de AI.
- Facem niște reguli de bază, pe care fiecare client le poate personaliza.
- Venim cu un punct de pornire. Fiecare client îl dezvoltă de acolo, sau îl facem noi pentru el.

## 4. Ce înseamnă tehnic (observațiile lui Cristi)

- Partea în timp real e mai complicată.
- Fluxul live de la un festival mare are foarte multe cadre, de pe mai multe camere în același timp, și nu toate needitate.
- Modul studio nu mai merge ca aplicație web. Trebuie făcută o aplicație propriu-zisă, instalată pe calculator.
- Partea de AI merge prin API. De urmărit cât consumă.
- La teste folosim abonamentul, cât ne jucăm.

## De verificat înainte de concurs

- Art. 9.5: fără date personale ale oamenilor reali trimise în unelte AI. Ce spune artistul (transcrierea) poate intra aici. De întrebat organizatorul.
- Art. 9.1: filmarea pentru demo trebuie să aibă acordul scris al trupei.
- Art. 4.6: echipamentele în plus (camere, placă de captură) se declară la confirmarea participării.
