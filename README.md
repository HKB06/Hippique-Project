# 🐎 HippiquePredictor — méthode (trot attelé)

Analyse automatisée des courses de **trot attelé françaises** selon la méthode Pour chaque course, l'outil fournit :

1. **1 cheval recommandé**
2. **2 opposants**
3. un **indice de confiance /10**
4. une **explication synthétique**

Le moteur est **hybride** : un moteur de scoring déterministe en Python
implémente les 4 piliers et l'ensemble des critères de la méthode, et un export
« prompt V5 + dossier structuré » permet de confier l'analyse à une IA externe.

## Sources de données

- **turf.bzh** (API v1, licence Premium) — source principale : programme, ELO,
  note IA, indicateurs, historique, cotes en direct, stats driver/entraîneur.
- **PMU** (API publique non officielle) — complément : corde, type de départ,
  réduction kilométrique et commentaire de course (manière de finir), ferrure.

## Méthode (fidèle au prompt V5)

- **Piliers majeurs** : engagement · chronos (record + RK en conditions proches
  + RK dans les 3 premiers + rendement de distance) · forme (musique, manière de
  finir, chrono en progrès) · marché (baisse progressive vs tardive, écart à la
  Cote_BZH).
- **Très importants** : distance idéale · aptitude au parcours (conjoint :
  hippodrome + distance + corde + départ) · type de départ (autostart / volté).
- **Confirmation** : qualité de l'opposition · ferrure · récupération · retour
  après break · état de piste · profil de course.
- **Départage** : driver · entraîneur · association · niveau de l'épreuve.

Principes : analyse **comparative** au lot, aucune donnée isolée n'élimine un
cheval, une donnée manquante devient un critère **non évaluable** (jamais 0), et
la confiance monte avec la **convergence** de signaux indépendants. Le monté
n'est jamais mélangé à l'attelé (information complémentaire seulement).

## Installation

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Copier `.env.example` vers `.env` et renseigner la clé turf.bzh :

```
TURFBZH_API_KEY=tbz_live_xxxxxxxx
```

## Utilisation

### Application Streamlit (recommandé)

```powershell
.\.venv\Scripts\streamlit.exe run streamlit_app.py
```

Choix de la date, mode **course précise** ou **journée complète**, enrichissement
« smart » (profond en course unique, allégé en journée), verdict V5, classement
complet et dossier détaillé par cheval.

### Ligne de commande

```powershell
python main.py                          # tout le trot attelé FR du jour
python main.py --course R4C3            # une course précise
python main.py --date 2026-11-25 --course R4C3 --prompt
python main.py --hippodrome vincennes   # filtre hippodrome
python main.py --fast                   # survol rapide d'une journée
python main.py --json out/jour.json     # export JSON
```

Options principales : `--no-enrich`, `--no-actor-stats`, `--enrich-depth N`,
`--no-history`, `--no-france-filter`, `--prompt`.

## Déploiement en ligne (Streamlit Community Cloud)

L'app peut être publiée gratuitement et se met à jour à chaque `git push`.

1. Aller sur [share.streamlit.io](https://share.streamlit.io) et se connecter avec GitHub.
2. **Create app → Deploy a public app from GitHub** :
   - Repository : `HKB06/HippiqueDATA-`
   - Branch : `main`
   - Main file path : `streamlit_app.py`
3. **Advanced settings → Secrets** : coller (voir `.streamlit/secrets.toml.example`)
   ```toml
   TURFBZH_API_KEY = "tbz_live_xxxxxxxx"
   ```
4. **Deploy**. L'URL publique est de la forme `https://<nom>.streamlit.app`.

La clé API reste dans les *Secrets* (jamais dans le dépôt). En local, elle est
lue depuis `.env` ; en ligne, depuis les Secrets.

## Structure

```
src/hippique/
  config.py              # configuration (.env)
  clients/               # turfbzh.py, pmu.py, http_cache.py
  collect.py             # fusion turf.bzh + PMU -> dossier de course
  engine.py              # moteur de scoring V5 (4 piliers + critères)
  prompt_v5.py           # texte de la méthode + instructions données
  output.py              # rendu console / JSON / prompt IA
  cli.py                 # interface ligne de commande
main.py                  # point d'entrée CLI
streamlit_app.py         # application web
paristurf_capture.py     # capture auto d'UNE édition (impression navigateur -> PDF)
paristurf_batch.py       # capture auto EN LOT de plusieurs éditions
paristurf_extract.py     # 1 dossier de PDF/images -> JSON + Word
paristurf_extract_all.py # OCR/export en lot de tous les dossiers inbox/<date>
editions_paristurf.json  # liste des éditions (date + URL du lecteur)
```

---

# 📰 Outil Paris-Turf (abonné) : capture + extraction

> **Cadre d'usage.** Tu es **abonné payant** à l'édition numérique Paris-Turf.
> Ces scripts **ne scrapent aucun site** : ils se contentent de **rejouer tes
> propres gestes** (Ctrl+P → « Enregistrer en PDF » → page suivante) via la
> fonction d'impression **officielle** de ton navigateur, sur **ton** édition
> déjà ouverte et affichée. C'est exactement ce que tu ferais à la main, en
> automatique. Le contenu capturé (`inbox/`, `*.pdf`, `out/`) est **ignoré par
> git** et ne doit jamais être partagé publiquement.

## 1. Ce qu'il faut sur la machine (à installer)

| Élément | Détail |
|---|---|
| **OS** | **Windows 10/11** (la capture utilise le presse-papiers + détection de fenêtres Windows). L'extraction/OCR seuls marchent partout. |
| **Google Chrome** | Connecté à ton compte Paris-Turf, **fenêtre maximisée**. |
| **Abonnement Paris-Turf** | Actif (c'est TON accès payant). |
| **Python 3.12** | [python.org](https://www.python.org/downloads/) — coche « Add Python to PATH ». |

Puis, dans le dossier du projet (PowerShell) :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-paristurf.txt
```

`requirements-paristurf.txt` installe tout le nécessaire :
- **pyautogui** + **pygetwindow** → pilotage clavier/souris et détection des fenêtres.
- **PyMuPDF** → lecture/validation/comparaison des PDF.
- **python-docx** → livrable Word.
- **rapidocr-onnxruntime** → OCR (aucun binaire système à installer, tout en pip).

## 2. Réglages préalables (une seule fois)

1. **Destination d'impression = « Enregistrer au format PDF ».**
   Ouvre une page du lecteur, fais **Ctrl+P**, mets la destination sur
   **« Enregistrer au format PDF »** / « Save as PDF », puis **Échap**.
   Chrome mémorise ce choix.
2. **⚠️ Calibrer le bouton « page suivante » (indispensable sur un nouveau PC).**
   Le script clique sur la flèche **« > »** du lecteur. Sa position dépend de la
   **résolution d'écran**. La valeur par défaut `--next-xy 1858 600` vaut pour un
   écran **1920×1080** avec Chrome **maximisé**. Pour trouver la bonne valeur sur
   ta machine, lance ceci puis **place le curseur sur la flèche « > »** avant la
   fin du compte à rebours :

   ```powershell
   .\.venv\Scripts\python.exe -c "import pyautogui,time;[print(f'{s}...') or time.sleep(1) for s in range(5,0,-1)];print('Position du bouton > :',pyautogui.position())"
   ```

   Note les deux nombres affichés et utilise-les avec `--next-xy X Y`.

> 🛑 **Arrêt d'urgence** : à tout moment, jette la **souris dans le coin
> HAUT-GAUCHE** de l'écran → le script s'arrête net (failsafe pyautogui).

## 3. Capturer UNE édition

Ouvre l'édition voulue dans Chrome, place-toi sur la **1re page**, puis :

```powershell
.\.venv\Scripts\python.exe paristurf_capture.py --date 2026-11-24
# écran non 1920x1080 : ajoute la position calibrée du bouton ">"
.\.venv\Scripts\python.exe paristurf_capture.py --date 2026-11-24 --next-xy 1858 600
```

Tape `O` + Entrée, puis **clique dans Chrome** pendant le compte à rebours et ne
touche plus à rien. Le script s'**arrête tout seul** en fin d'édition (détection
de page identique, tolérante au ré-encodage). Les PDF arrivent dans
`inbox/2026-11-24/pNN.pdf`.

## 4. Capturer PLUSIEURS éditions (3 mois d'historique)

`paristurf_batch.py` enchaîne les éditions listées dans `editions_paristurf.json`
(chaque entrée = `date` + `url` du lecteur). Il ouvre chaque URL via la barre
d'adresse, capture toute l'édition, puis passe à la suivante. **Reprise possible**
grâce au marqueur `.done` déposé dans chaque dossier terminé.

```powershell
# 1) TEST sur les 2 éditions les plus récentes (valide la navigation + capture)
.\.venv\Scripts\python.exe paristurf_batch.py --limit 2

# 2) Tout l'historique depuis le 1er septembre, en sautant ce qui est déjà fait.
#    --no-failsafe = run SANS surveillance (un frôlement de souris ne tue plus le batch)
.\.venv\Scripts\python.exe paristurf_batch.py --from 2026-09-01 --skip-existing --no-failsafe

# 3) Une plage précise / écran différent
.\.venv\Scripts\python.exe paristurf_batch.py --from 2026-11-01 --to 2026-11-29 --next-xy 1858 600
```

> **Ordre de traitement** : du plus récent au plus ancien. **Ne touche pas au
> PC pendant l'exécution** (il pilote clavier/souris). Compte ~3–4 min par
> édition ; ~90 éditions ≈ plusieurs heures → prévois de le lancer quand tu n'as
> pas besoin de la machine, par tranches (`--from`/`--to`) si besoin.
>
> **Run sans surveillance** : ajoute `--no-failsafe`. Par défaut, pyautogui
> stoppe tout si la souris touche un coin de l'écran (pratique pour un test, mais
> fatal pour un long lot où la souris peut bouger). Avec `--no-failsafe`, ce
> garde-fou est **désactivé** ; l'**arrêt** se fait alors par **Ctrl+C** dans le
> terminal (la reprise se fait en relançant la commande avec `--skip-existing`).

**Mettre à jour la liste des éditions** : `editions_paristurf.json` est fourni et
couvre déjà plusieurs mois. Pour ajouter une édition récente, copie l'URL du
lecteur depuis la barre d'adresse de Chrome (forme
`https://kiosque.paris-turf.com/reader/<idPublication>/<idEdition>`) et ajoute un
objet `{"date": "AAAA-MM-JJ", "url": "...", "label": "..."}`.

## 5. Extraire en JSON + Word

```powershell
# un seul dossier
.\.venv\Scripts\python.exe paristurf_extract.py --in inbox/2026-11-24 --date 2026-11-24 --ocr

# TOUT ce qui a été capturé (saute les éditions déjà extraites)
.\.venv\Scripts\python.exe paristurf_extract_all.py
```

Sorties dans `out/paristurf/<date>.json` (texte intégral, page par page, prêt à
trier) **et** `<date>.docx` (Word lisible).

- **PDF de l'édition** → extraction fiable (le lecteur étant en images, l'OCR est
  activé automatiquement pour en tirer le texte).
- L'OCR peut être **long** (plusieurs minutes par édition) : lance
  `paristurf_extract_all.py` tranquillement, il reprend là où il s'est arrêté.

Le dossier `inbox/` et les `*.pdf` sont **ignorés par git** (contenu payant).
