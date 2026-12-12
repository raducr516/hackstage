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

Fără nicio cheie, aplicația lucrează doar cu măsurătorile ei locale: clipurile ies, dar camerele nu sunt privite de Claude, clipul nu primește „ultimul cuvânt”, iar textul de sus e cel local.

Pentru varianta completă, pune în rădăcina depozitului un fișier `.env` (e ignorat de git):

```
ANTHROPIC_API_KEY=cheia-ta
GREFFIER_D8=da
```

Modelul folosit e Claude Opus 5.5. O seară de patru minute cu patru camere a costat la măsurătoare 1,14 $ (31 de cereri). Pleacă de pe laptop doar cadre mici din clipuri, fără sunet și fără fișierele sursă. Testele și `./smoke` nu fac niciodată apeluri, cu sau fără cheie.

## 5. Cu filmările tale

```sh
.venv/bin/python -m tools.prepare_media --name "Seara mea" --speed 1.0 camera1.mov camera2.mp4 mix.wav
./run ~/hackstage-date/pregatite/preset.json --speed 1
```

Unealta convertește orice format (inclusiv HEVC de pe telefon), verifică fișierele și scrie lista serii. Camerele se aliniază singure pe sunet, deci toate fișierele trebuie să conțină sunetul aceleiași înregistrări.

Limite cunoscute acum:

- adăugarea și scoaterea unei camere din interfață sunt în lucru; până atunci se face cu comanda de mai sus;
- o filmare scurtă, în care niciun moment nu iese în evidență, poate să nu scoată niciun clip automat.
