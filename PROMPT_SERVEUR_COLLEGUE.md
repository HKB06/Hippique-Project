# Prompt à donner à l'IA du serveur (réception des éditions Paris-Turf)

> Copie-colle tout le bloc ci-dessous à ton IA. Elle construira un service de
> réception sur ton serveur, puis devra te renvoyer les **infos de connexion**
> (URL, IP/port, TOKEN…) listées à la fin — ce sont elles qui permettront à ton
> partenaire d'automatiser l'envoi des fichiers.

---

## Contexte

Je reçois chaque jour, d'un partenaire, l'édition quotidienne du journal hippique
*Paris-Turf* sous forme de **fichiers PDF** (les pages de l'édition numérique).
Pour chaque jour, il m'enverra **un dossier nommé avec la date** (`AAAA-MM-JJ`)
contenant **~25 PDF** nommés `p01.pdf`, `p02.pdf`, … `pNN.pdf` (chaque PDF = une
double-page de l'édition, en images haute résolution).

Construis-moi, **sur mon serveur**, un petit service qui reçoit ces PDF
automatiquement et les range dans un dossier par date.

## Ce que tu dois construire

Un service HTTP (API) qui tourne en permanence sur mon serveur, avec :

- Un endpoint **`POST /ingest`**.
- **Authentification par jeton** : header `Authorization: Bearer <TOKEN>`
  (génère un TOKEN aléatoire long). Renvoyer **401** si absent/incorrect.
- Réception en **`multipart/form-data`**, champs :
  - `date` : date de l'édition, format `AAAA-MM-JJ` (obligatoire)
  - `files` : **un ou plusieurs** fichiers PDF (champ répété).
    **Conserve le nom d'origine** (`p01.pdf`…).
- **Comportement** : vérifier le token, valider la date, créer le dossier
  `storage/paristurf/<date>/` et y **enregistrer chaque PDF sous son nom
  d'origine**, **écraser** si déjà présent (idempotent). N'accepter que des `.pdf`.
- **Réponses** :
  - `200` → `{"ok":true,"date":...,"saved":[...],"count_total":N}`
    (N = nombre de PDF déjà présents pour cette date)
  - `400` si date/fichier invalide
  - `401` si token invalide
- Endpoint **`GET /status?date=AAAA-MM-JJ`** →
  `{"date":...,"files":[...],"count":N}` (pour que l'expéditeur sache ce qui est
  déjà reçu et **ne renvoie pas deux fois** — important, il y a beaucoup
  d'éditions à rattraper).
- Endpoint **`GET /health`** → `200 {"ok":true}`.
- Stack au choix (**Python FastAPI + uvicorn** recommandé), simple à lancer et
  qui **reste allumé** (systemd/service ou équivalent).

## Volumétrie / robustesse

Chaque PDF pèse ~1 à 6 Mo (soit ~100-150 Mo par édition). L'expéditeur enverra
probablement **les PDF un par un** (une requête par fichier, plus fiable et
reprenable). Prévois donc d'accepter **au moins ~30 Mo par requête** (plus si tu
préfères gérer un dossier entier en une fois).

## Sécurité

- Expose le service sur un port dédié (ex. **8080**) **joignable depuis
  l'extérieur** (ouverture/redirection du port sur la box/pare-feu).
- Idéalement en **HTTPS** ; si certificat auto-signé, préviens-moi.
- Garde le **TOKEN** secret. (Option : restreindre à l'IP publique de
  l'expéditeur si je te la fournis.)

## Format des fichiers reçus (pour info)

Ce sont des PDF d'images (pages du journal), un par double-page, nommés
`p01.pdf` … `pNN.pdf`, regroupés par date comme ceci :

```
storage/paristurf/2026-11-24/p01.pdf
storage/paristurf/2026-11-24/p02.pdf
...
storage/paristurf/2026-11-24/p25.pdf
```

## Test rapide (à me confirmer une fois en place)

```bash
curl -X POST "http://<MON_IP>:<PORT>/ingest" \
  -H "Authorization: Bearer <TOKEN>" \
  -F "date=2026-11-24" \
  -F "files=@p01.pdf" \
  -F "files=@p02.pdf"

curl "http://<MON_IP>:<PORT>/status?date=2026-11-24" \
  -H "Authorization: Bearer <TOKEN>"
```

## Ce que tu DOIS me renvoyer (indispensable pour l'envoi automatique)

1. L'**URL complète** de l'endpoint :
   `http(s)://<IP_PUBLIQUE_ou_DOMAINE>:<PORT>/ingest`
2. L'**IP publique + le port**, en confirmant que le port est **ouvert depuis
   l'extérieur**
3. Le **TOKEN** d'authentification
4. **HTTP ou HTTPS** (et si certificat auto-signé)
5. Les **noms exacts des champs** si tu as changé quelque chose (`date`, `files`)
6. La **taille maximale** acceptée par requête
