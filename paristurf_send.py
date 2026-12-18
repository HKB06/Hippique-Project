r"""Envoi des PDF Paris-Turf captures vers le serveur du partenaire (API /ingest).

Parcourt inbox/<date>/ et pousse les PDF (pNN.pdf) vers l'API de reception, en
interrogeant d'abord /status pour NE RENVOYER QUE CE QUI MANQUE (reprise, pas de
doublon). Idempotent : relancable autant de fois qu'on veut.

SECURITE : le jeton est un SECRET. Il n'est JAMAIS ecrit dans le depot.
Fournis-le (par ordre de priorite) :
    1. --token <JETON>
    2. variable d'environnement  PARISTURF_TOKEN
    3. fichier local  paristurf_send.json  ->  {"url": "...", "token": "..."}
       (ou  paristurf_token.txt  contenant seulement le jeton)
Ces fichiers sont ignores par git.

URL du serveur (par ordre de priorite) : --url  >  PARISTURF_URL  >  paristurf_send.json["url"].

Exemples :
    # tout l'inbox, en ne renvoyant que ce qui n'est pas deja complet sur le serveur
    .\.venv\Scripts\python.exe paristurf_send.py --url http://IP:PORT --token XXX

    # un seul jour (ex. apres la capture du jour)
    .\.venv\Scripts\python.exe paristurf_send.py --date 2026-11-24

    # une plage + simulation (rien envoye)
    .\.venv\Scripts\python.exe paristurf_send.py --from 2026-09-01 --to 2026-09-30 --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

try:
    import requests
except ImportError:
    print("requests manquant : .\\.venv\\Scripts\\python.exe -m pip install requests", file=sys.stderr)
    raise SystemExit(1)

ROOT = Path(__file__).resolve().parent
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CONFIG_FILE = ROOT / "paristurf_send.json"
TOKEN_FILE = ROOT / "paristurf_token.txt"


# --------------------------------------------------------------------------- #
# Config (url + jeton) - le jeton ne doit jamais etre commite
# --------------------------------------------------------------------------- #
def _load_config_file() -> dict:
    if CONFIG_FILE.exists():
        try:
            # utf-8-sig : tolere un eventuel BOM (fichier cree sous Windows/PowerShell)
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] {CONFIG_FILE.name} illisible : {exc}", file=sys.stderr)
    return {}


def resolve_url(arg_url: str | None, cfg: dict) -> str | None:
    url = arg_url or os.environ.get("PARISTURF_URL") or cfg.get("url")
    return url.rstrip("/") if url else None


def resolve_token(arg_token: str | None, cfg: dict) -> str | None:
    if arg_token:
        return arg_token.strip()
    env = os.environ.get("PARISTURF_TOKEN")
    if env:
        return env.strip()
    if cfg.get("token"):
        return str(cfg["token"]).strip()
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text(encoding="utf-8-sig").strip()
    return None


# --------------------------------------------------------------------------- #
# Appels HTTP
# --------------------------------------------------------------------------- #
def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def check_health(base: str, timeout: float) -> bool:
    try:
        r = requests.get(f"{base}/health", timeout=timeout)
        return r.status_code == 200
    except Exception:
        return False


def get_status(base: str, token: str, date: str, timeout: float) -> dict:
    """Renvoie {'files': [...], 'count': N, 'complete': bool}. {} si rien / erreur douce."""
    try:
        r = requests.get(f"{base}/status", params={"date": date},
                         headers=_headers(token), timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        print(f"      [warn] /status injoignable ({exc!r})", file=sys.stderr)
        return {}
    if r.status_code == 401:
        raise SystemExit("401 : jeton invalide. Verifie --token / PARISTURF_TOKEN.")
    if r.status_code != 200:
        return {}
    try:
        data = r.json()
    except Exception:
        return {}
    return {
        "files": set(data.get("files", []) or []),
        "count": data.get("count"),
        "complete": bool(data.get("complete")),
    }


def send_batch(base: str, token: str, date: str, paths: list[Path],
               timeout: tuple[float, float], retries: int) -> tuple[bool, str]:
    last = ""
    for attempt in range(retries + 1):
        handles = []
        try:
            files = []
            for p in paths:
                fh = open(p, "rb")
                handles.append(fh)
                files.append(("files", (p.name, fh, "application/pdf")))
            r = requests.post(f"{base}/ingest", data={"date": date}, files=files,
                              headers=_headers(token), timeout=timeout)
            if r.status_code == 200:
                return True, ""
            if r.status_code == 401:
                raise SystemExit("401 : jeton invalide. Arret.")
            if r.status_code == 403:
                raise SystemExit("403 : IP non autorisee par le serveur (liste blanche). "
                                 "Donne ton IP publique au partenaire.")
            if r.status_code == 413:
                return False, "413 trop gros (reduire --batch / --max-mb)"
            last = f"HTTP {r.status_code}"
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001
            last = repr(exc)
        finally:
            for fh in handles:
                try:
                    fh.close()
                except Exception:
                    pass
        time.sleep(1.5 * (attempt + 1))
    return False, last


# --------------------------------------------------------------------------- #
def _natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def make_batches(paths: list[Path], max_files: int, max_bytes: int) -> list[list[Path]]:
    batches, cur, cur_sz = [], [], 0
    for p in paths:
        sz = p.stat().st_size
        if cur and (len(cur) >= max_files or cur_sz + sz > max_bytes):
            batches.append(cur)
            cur, cur_sz = [], 0
        cur.append(p)
        cur_sz += sz
    if cur:
        batches.append(cur)
    return batches


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Envoi des PDF Paris-Turf vers le serveur partenaire.")
    ap.add_argument("--url", default=None, help="Base de l'API, ex http://IP:PORT")
    ap.add_argument("--token", default=None, help="Jeton Bearer (sinon env/fichier).")
    ap.add_argument("--inbox", default=str(ROOT / "inbox"), help="Dossier des captures.")
    ap.add_argument("--date", default=None, help="N'envoyer que cette date (AAAA-MM-JJ).")
    ap.add_argument("--from", dest="date_from", default=None, help="Date mini (AAAA-MM-JJ).")
    ap.add_argument("--to", dest="date_to", default=None, help="Date maxi (AAAA-MM-JJ).")
    ap.add_argument("--limit", type=int, default=None, help="Nombre max de dates a traiter.")
    ap.add_argument("--resend-all", action="store_true",
                    help="Renvoyer meme les fichiers deja presents sur le serveur.")
    ap.add_argument("--batch", type=int, default=8, help="PDF max par requete (defaut 8).")
    ap.add_argument("--max-mb", type=float, default=150.0,
                    help="Taille max d'une requete en Mo (defaut 150).")
    ap.add_argument("--timeout", type=float, default=300.0, help="Timeout lecture (s).")
    ap.add_argument("--retries", type=int, default=3, help="Reessais par requete.")
    ap.add_argument("--dry-run", action="store_true", help="Afficher sans rien envoyer.")
    args = ap.parse_args(argv)

    cfg = _load_config_file()
    base = resolve_url(args.url, cfg)
    token = resolve_token(args.token, cfg)
    if not base:
        print("URL manquante : passe --url http://IP:PORT (ou PARISTURF_URL / "
              "paristurf_send.json).", file=sys.stderr)
        return 2
    if not token:
        print("Jeton manquant : passe --token XXX (ou PARISTURF_TOKEN / "
              "paristurf_send.json / paristurf_token.txt).", file=sys.stderr)
        return 2

    inbox = Path(args.inbox)
    if not inbox.is_dir():
        print(f"Inbox introuvable : {inbox}", file=sys.stderr)
        return 1

    # Liste des dates a traiter
    dirs = [d for d in inbox.iterdir() if d.is_dir() and DATE_RE.match(d.name)]
    if args.date:
        dirs = [d for d in dirs if d.name == args.date]
    if args.date_from:
        dirs = [d for d in dirs if d.name >= args.date_from]
    if args.date_to:
        dirs = [d for d in dirs if d.name <= args.date_to]
    dirs = sorted(dirs, key=lambda d: d.name, reverse=True)  # recent -> ancien
    if args.limit:
        dirs = dirs[: args.limit]
    if not dirs:
        print("Aucune date a envoyer (verifie --date/--from/--to et l'inbox).", file=sys.stderr)
        return 1

    print("=" * 66)
    print(f"Serveur : {base}")
    print(f"Dates   : {len(dirs)}  ({dirs[-1].name} -> {dirs[0].name})")
    print(f"Mode    : {'SIMULATION (dry-run)' if args.dry_run else 'ENVOI'}"
          + (" | resend-all" if args.resend_all else ""))
    print("=" * 66)

    if not args.dry_run and not check_health(base, 15):
        print(f"[ERREUR] Serveur injoignable sur {base}/health. "
              "Verifie l'URL/le port, et que le serveur du partenaire est allume.",
              file=sys.stderr)
        return 1

    max_bytes = int(args.max_mb * 1024 * 1024)
    tot_sent = tot_skipped = tot_failed = 0
    dates_incomplete: list[str] = []

    for n, d in enumerate(dirs, 1):
        date = d.name
        local = sorted((p for p in d.glob("*.pdf")), key=lambda p: _natural_key(p.name))
        if not local:
            continue
        st = {} if args.resend_all else get_status(base, token, date, 20)
        if st.get("complete") and not args.resend_all:
            print(f"[{n}/{len(dirs)}] {date} : deja complet sur le serveur ({st.get('count')}), saute.")
            tot_skipped += len(local)
            continue
        server_files = st.get("files", set())
        missing = local if args.resend_all else [p for p in local if p.name not in server_files]
        if not missing:
            print(f"[{n}/{len(dirs)}] {date} : rien a envoyer ({len(local)} deja presents).")
            tot_skipped += len(local)
            continue

        print(f"[{n}/{len(dirs)}] {date} : {len(missing)}/{len(local)} PDF a envoyer"
              + (f" (deja {len(server_files)} sur le serveur)" if server_files else ""))
        if args.dry_run:
            tot_sent += len(missing)
            continue

        for batch in make_batches(missing, args.batch, max_bytes):
            names = ", ".join(p.name for p in batch)
            ok, err = send_batch(base, token, date, batch,
                                 (15, args.timeout), args.retries)
            if ok:
                tot_sent += len(batch)
                print(f"      OK  {names}")
            else:
                tot_failed += len(batch)
                print(f"      !! ECHEC {names} -> {err}")

        # verification finale de l'etat de l'edition
        final = get_status(base, token, date, 20)
        if final.get("complete"):
            print(f"      -> {date} complet sur le serveur.")
        else:
            dates_incomplete.append(date)

    print("\n" + "=" * 66)
    print(f"Envoyes : {tot_sent}   |   deja presents/sautes : {tot_skipped}"
          f"   |   echecs : {tot_failed}")
    if dates_incomplete:
        print("Dates encore incompletes (relancer pour terminer) : "
              + ", ".join(dates_incomplete))
    if tot_failed:
        print("Des envois ont echoue : relance la meme commande (reprise automatique).")
    return 0 if tot_failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
