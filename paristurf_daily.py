r"""Pipeline QUOTIDIEN Paris-Turf : decouvre les nouvelles editions, les capture, les envoie.

Concu pour une tache planifiee (8h / 20h), NON interactif.

Etapes :
  1. DECOUVERTE : interroge l'API publique des editions
     (/api/milibris/v1/titles/<titleId>/issues) -> dates + identifiants des
     dernieres editions. Aucune authentification requise pour cette liste.
  2. CAPTURE : pour chaque edition recente pas encore capturee en local
     (dossier inbox/<date> sans .done), ouvre le lecteur dans Chrome et imprime
     les pages en PDF (meme mecanique que paristurf_batch).
  3. ENVOI : pousse vers le serveur du partenaire ce qui manque (paristurf_send).

PREREQUIS pour la capture (GUI) :
  - Session Windows OUVERTE et NON VERROUILLEE a l'heure de la tache.
  - Chrome lance, connecte a Paris-Turf, fenetre maximisee.
  - Impression Chrome = 'Enregistrer au format PDF'.
Si la capture echoue (PC verrouille...), aucune perte : la prochaine execution
(ou un lancement manuel) rattrape les editions manquantes, puis l'envoi suit.

Exemples :
  .\.venv\Scripts\python.exe paristurf_daily.py              # 4 dernieres editions
  .\.venv\Scripts\python.exe paristurf_daily.py --limit 6
  .\.venv\Scripts\python.exe paristurf_daily.py --no-capture # envoi seul
  .\.venv\Scripts\python.exe paristurf_daily.py --no-send    # capture seule
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

import paristurf_capture as C
import paristurf_batch as B
import paristurf_send as S

ROOT = Path(__file__).resolve().parent
TITLE_ID = "848a2f88-27a8-4f5f-a659-58feabd86411"
ISSUES_URL = f"https://kiosque.paris-turf.com/api/milibris/v1/titles/{TITLE_ID}/issues"
READER_URL = "https://kiosque.paris-turf.com/reader/" + TITLE_ID + "/{mid}"
LOG = ROOT / "out" / "paristurf_daily.log"

# L'API refuse l'UA "python-requests" (403) -> on se presente comme un navigateur.
API_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"),
    "Accept": "application/json",
}


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def discover(limit: int, timeout: float = 30.0) -> list[dict]:
    """Liste les dernieres editions via l'API publique (plus recent d'abord)."""
    r = requests.get(ISSUES_URL, headers=API_HEADERS, timeout=timeout)
    r.raise_for_status()
    out = []
    for it in r.json()[:limit]:
        d, mid = it.get("date"), it.get("mid")
        if d and mid:
            out.append({"date": d, "mid": mid, "url": READER_URL.format(mid=mid)})
    return out


def activate_chrome() -> bool:
    w = C._get_window(re.compile(r"paris turf|chrome", re.I))
    if w:
        C._activate(w)
        time.sleep(0.4)
        return True
    return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pipeline quotidien Paris-Turf (decouverte + capture + envoi).")
    ap.add_argument("--limit", type=int, default=4, help="Nombre d'editions recentes a verifier (defaut 4).")
    ap.add_argument("--no-capture", action="store_true", help="Ne pas capturer (envoi seul).")
    ap.add_argument("--no-send", action="store_true", help="Ne pas envoyer (capture seule).")
    ap.add_argument("--lead", type=float, default=6.0, help="Delai avant capture (focus Chrome).")
    ap.add_argument("--nav-wait", type=float, default=B.Cfg.nav_wait)
    ap.add_argument("--print-wait", type=float, default=B.Cfg.print_wait)
    ap.add_argument("--page-wait", type=float, default=B.Cfg.page_wait)
    ap.add_argument("--max-count", type=int, default=B.Cfg.max_count)
    ap.add_argument("--next-xy", nargs=2, type=int, default=list(B.Cfg.next_xy))
    args = ap.parse_args(argv)

    log("=== Demarrage pipeline quotidien ===")

    # --- 1. DECOUVERTE ---
    try:
        editions = discover(args.limit)
    except Exception as exc:  # noqa: BLE001
        log(f"[ERREUR] decouverte API echouee : {exc!r}")
        return 1
    if not editions:
        log("Aucune edition renvoyee par l'API.")
        return 1
    log(f"Dernieres editions : {', '.join(e['date'] for e in editions)}")

    inbox = ROOT / "inbox"

    # --- 2. CAPTURE ---
    if not args.no_capture:
        try:
            import pyautogui
        except ImportError:
            log("[ERREUR] pyautogui manquant.")
            return 1
        pyautogui.FAILSAFE = False      # tache non surveillee
        pyautogui.PAUSE = 0.25

        cfg = B.Cfg()
        cfg.nav_wait = args.nav_wait
        cfg.print_wait = args.print_wait
        cfg.page_wait = args.page_wait
        cfg.max_count = args.max_count
        cfg.next_xy = tuple(args.next_xy)

        todo = [e for e in reversed(editions)          # ancien -> recent
                if not (inbox / e["date"] / ".done").exists()]
        if not todo:
            log("Capture : rien de nouveau (tout deja capture en local).")
        else:
            log(f"Capture : {len(todo)} a faire -> {', '.join(e['date'] for e in todo)}")
            if not activate_chrome():
                log("[warn] Fenetre Chrome introuvable ; tentative quand meme.")
            log(f"Demarrage capture dans {args.lead:.0f}s...")
            time.sleep(args.lead)
            for e in todo:
                date = e["date"]
                out_dir = inbox / date
                log(f"  -> capture {date}")
                try:
                    activate_chrome()
                    B.navigate_to(e["url"], cfg)
                    count, failed = B.capture_edition(out_dir, cfg)
                except Exception as exc:  # noqa: BLE001
                    C.close_stray_windows()
                    log(f"     [ERREUR] capture {date} : {exc!r}")
                    continue
                if count > 0 and not failed:
                    (out_dir / ".done").write_text(f"{count} pages\n", encoding="utf-8")
                    log(f"     {date} : {count} pages OK")
                else:
                    log(f"     {date} : {count} pages, echecs={failed} (sera retente)")

    # --- 3. ENVOI ---
    if not args.no_send:
        dates = [e["date"] for e in editions]
        d_min, d_max = min(dates), max(dates)
        log(f"Envoi vers le serveur (dates {d_min} -> {d_max})...")
        try:
            rc = S.main(["--from", d_min, "--to", d_max])
            log(f"Envoi termine (code {rc}).")
        except SystemExit as exc:
            log(f"[ERREUR] envoi interrompu : {exc}")
        except Exception as exc:  # noqa: BLE001
            log(f"[ERREUR] envoi : {exc!r}")

    log("=== Fin pipeline quotidien ===\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
