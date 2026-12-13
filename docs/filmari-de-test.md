# Filmările de test

Filmările nu stau în git, fiindcă sunt mari (fiecare cameră are în jur de 150 MB). Stau în două arhive atașate depozitului, la **Releases → „Filmările de test”**. **Sursa filmărilor: cinestudy.** Cinestudy permite oricui să le folosească, cu menționarea sursei atunci când sunt publicate. Aici sunt puse doar pentru testarea aplicației.

| Arhiva | Ce conține | La ce folosește |
|---|---|---|
| `filmari-byam.zip` (640 MB) | „Before You Accuse Me”: patru camere și mixul de sunet | demo-ul și testul scurt `./smoke` |
| `filmari-camino.zip` (516 MB) | „Camino Fuente”: patru camere și mixul de sunet | a doua piesă, opțional |

## 1. Pune filmările la locul lor

Aplicația le caută în `~/hackstage-date/`.

```sh
mkdir -p ~/hackstage-date && cd ~/hackstage-date
gh release download filmari-test -R raducr516/hackstage -p "filmari-byam.zip"   # sau descarcă arhiva din pagina Releases
unzip filmari-byam.zip
```

După despachetare trebuie să existe:

```
~/hackstage-date/cinestudy/BYAM cam 1_1.mp4
~/hackstage-date/cinestudy/BYAM cam 2_1.mp4
~/hackstage-date/cinestudy/BYAM cam 3_1.mp4
~/hackstage-date/cinestudy/BYAM cam 4_1.mp4
~/hackstage-date/cinestudy/Before You Accuse Me (Mix).wav
```

Numele fișierelor nu se schimbă: presetele le caută exact așa. Pentru alt dosar, pune `export GREFFIER_MEDIA=/calea/ta` înainte de comenzi; în el trebuie să fie tot dosarul `cinestudy/`.

## 2. Verifică instalarea

```sh
./smoke
```

Durează în jur de două minute și nu face niciun apel plătit. La prima rulare își face singur proba de 3 minute din cele patru camere, deci durează ceva mai mult.

## 3. Pornește o seară

În două terminale, din rădăcina depozitului:

```sh
./run presets/byam-patru-camere-mix.json --speed 1     # motorul, pe portul 8701
npm --prefix web run dev                               # interfața, http://localhost:5173
```

Filmările sunt redate ca și cum ar fi în direct, la viteză reală. Clipurile apar singure în coadă: primul după circa un minut și jumătate, al doilea după circa două minute și jumătate.

| Preset | Ce pornește |
|---|---|
| `presets/byam-patru-camere-mix.json` | patru camere și mixul; cel folosit la demo |
| `presets/byam-trei-camere-mix.json` | trei camere și mixul |
| `presets/byam-o-camera.json` | o singură cameră, cu sunetul ei |
| `presets/camino-trei-camere-mix.json` | a doua piesă; cere `filmari-camino.zip` |

## 4. Cu Claude sau fără

Fără nicio cheie, aplicația lucrează doar cu măsurătorile ei locale: clipurile ies, dar camerele nu sunt privite de Claude, clipul nu primește „ultimul cuvânt”, iar textul de sus e cel local. Clipurile sunt mai slabe așa. Când aplicația nu e sigură cine cântă, arată cadrul cu toți interpreții în loc de prim-planul unuia singur, iar cadrul acela iese mic pe ecranul vertical.

Pentru varianta completă, pune în rădăcina depozitului un fișier `.env` (e ignorat de git):

```
ANTHROPIC_API_KEY=cheia-ta
GREFFIER_D8=da
```

Modelul folosit e Claude Opus 5.5. O seară de patru minute cu patru camere a costat la măsurătoare 1,14 $ (31 de cereri). Pleacă de pe laptop doar cadre mici din clipuri, fără sunet și fără fișierele sursă. Testele și `./smoke` nu fac niciodată apeluri, cu sau fără cheie.

## 5. Cu filmările tale

Ai nevoie de cel puțin o filmare cu sunet, de un minut sau mai lungă: fazele se găsesc din muzică și din reacția publicului.

Cheia Claude nu vine cu depozitul. Fără o cheie proprie în `.env` (secțiunea 4), clipurile ies, dar nu la calitatea de la demo: nimeni nu se uită la cadre, clipul nu primește „ultimul cuvânt” și nu se reface când are un cadru prost. Pentru o probă cinstită pe filmările tale, pune cheia.

```sh
.venv/bin/python -m tools.prepare_media --name "Seara mea" --rights own --speed 1.0 camera1.mov camera2.mp4 mix.wav
./demo ~/hackstage-date/pregatite/preset.json      # pornește seara și scrie un rând când e live (cu cheia din .env)
./demo reset                                        # o oprește și curăță seara
```

Interfața se pornește cu `npm --prefix web run dev` și se deschide la `http://localhost:5173/montaj`. Primul clip intră în coadă la un minut sau două de la pornire. Fără cheie Claude, seara se pornește cu `./run ~/hackstage-date/pregatite/preset.json --speed 1` și lucrează doar cu măsurătorile locale (vezi secțiunea 4).

- **Primul fișier e înregistrarea principală**: sunetul ei e sunetul serii. Celelalte sunt camere care au filmat același moment. Se aliniază singure pe sunet, deci trebuie să conțină sunetul aceleiași înregistrări. Merge și cu o singură filmare.
- **Filmările din alt moment sau fără sunet** (publicul, o dronă) se dau cu `--fill public.mp4 drona.mp4`. Intră doar ca imagini scurte de umplutură, peste sunetul filmării principale.
- **`--rights own`** spune că filmările sunt ale tale, deci clipurile se pot descărca. Fără el, unealta pune eticheta cea mai strictă, iar clipurile rămân doar de previzualizat.
- **Textele de pe clip**: în `preset.json` se pot adăuga `"artist"` și `"event"`, care apar în banda cu numele, și `"top_text": false`, pentru un clip fără rândul de text de sus.

Unealta convertește orice format (inclusiv HEVC de pe telefon și 4K), verifică fișierele și scrie lista serii în `~/hackstage-date/pregatite/preset.json`.

Cât merge seara, o filmare se poate adăuga și din interfață, cu „Adaugă o cameră”: aplicația o convertește dacă e nevoie, o aliniază pe sunetul serii și o folosește la clipurile următoare. Dacă nu are sunet comun cu seara, intră ca imagine de umplutură. O cameră se scoate tot de acolo.

## 6. Re-tăieri prin chat

Pe pagina de telefon (butonul „Telefon” din bara de sus, apoi codul QR) se poate cere în cuvinte un clip nou dintr-unul existent: „fă-l mai scurt”, „începe cu două secunde mai devreme”, „mai mult din cadrul larg”, „pune stilul UGC”. Clipul nou apare în coadă în câteva secunde, iar originalul rămâne. Cererile simple merg fără cheie; cele formulate liber trec prin Claude.

## 7. O seară lungă

```sh
GREFFIER_DATA=$PWD/data/proba-lunga ./run presets/proba-lunga.json
```

Înlănțuie cele două piese și le reia până trec 62 de minute, la viteză reală. Cere ambele arhive. Cifrele serii se scot cu `.venv/bin/python -m tools.figures --data data/proba-lunga`.

Limite cunoscute acum:

- dintr-o filmare scurtă, în care niciun moment nu iese în evidență, iese un singur clip, făcut din porțiunea cea mai puternică;
- o cameră al cărei flux moare în timpul serii rămâne căzută; aplicația merge mai departe cu celelalte.
