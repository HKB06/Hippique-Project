r"""Capture EN LOT de plusieurs editions Paris-Turf (abonne) en PDF.

Pour chaque edition de editions_paristurf.json : ouvre l'URL du lecteur dans
Chrome (barre d'adresse), capture toutes les doubles-pages (arret automatique en
fin d'edition), puis passe a l'edition suivante. Reprise possible (--skip-existing).

Prerequis (une seule fois) :
    - Chrome connecte a Paris-Turf, fenetre maximisee, au premier plan.
    - Destination d'impression = "Fichier PDF" (verifie via un Ctrl+P manuel).

Exemples :
    # test sur les 2 editions les plus recentes
    .\.venv\Scripts\python.exe paristurf_batch.py --limit 2

    # tout depuis le 1er septembre
    .\.venv\Scripts\python.exe paristurf_batch.py --from 2026-09-01 --skip-existing

    # une plage precise
    .\.venv\Scripts\python.exe paristurf_batch.py --from 2026-11-01 --to 2026-11-29

Ensuite, OCR de tous les dossiers :
    .\.venv\Scripts\python.exe paristurf_extract_all.py

STOP urgence : souris dans le COIN HAUT-GAUCHE de l'ecran.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import paristurf_capture as C  # reutilise les fonctions robustes deja validees

ROOT = Path(__file__).resolve().parent


class Cfg:
    """Reglages de capture (valeurs par defaut = celles validees sur le 24/11)."""
    print_wait = 2.8
    dialog_timeout = 7.0
    save_timeout = 15.0
    page_wait = 2.0
    nav_wait = 8.0
    min_image_dim = 500
    min_tiles = 4
    max_retries = 2
    max_count = 60
    next_xy = (1858, 600)
    save_xy = None
    first_xy = None


def capture_once(target: Path, cfg: Cfg) -> bool:
    import pyautogui
    C.close_stray_windows()
    target.unlink(missing_ok=True)
    C.set_clipboard(str(target))
    pyautogui.hotkey("ctrl", "p")
    C._wait_window(C.PREVIEW_RE, 6.0)
    time.sleep(cfg.print_wait)
    dlg = None
    for _ in range(4):
        if cfg.save_xy:
            pyautogui.click(cfg.save_xy[0], cfg.save_xy[1])
        else:
            pyautogui.press("enter")
        dlg = C._wait_window(C.SAVE_RE, cfg.dialog_timeout)
        if dlg:
            break
        time.sleep(0.8)
    if not dlg:
        return False
    C._activate(dlg)
    pyautogui.hotkey("ctrl", "a")
    pyautogui.hotkey("ctrl", "v")
    pyautogui.press("enter")
    conf = C._wait_window(C.CONFIRM_RE, 1.5)
    if conf:
        C._activate(conf)
        pyautogui.press("enter")
        time.sleep(0.4)
    return C.wait_for_pdf(target, cfg.save_timeout, cfg.min_image_dim, cfg.min_tiles)


def turn_page(cfg: Cfg) -> None:
    import pyautogui
    pyautogui.click(cfg.next_xy[0], cfg.next_xy[1])
    time.sleep(cfg.page_wait)


def navigate_to(url: str, cfg: Cfg) -> None:
    """Ouvre l'URL du lecteur via la barre d'adresse de Chrome."""
    import pyautogui
    C.close_stray_windows()
    C.set_clipboard(url)
    pyautogui.hotkey("ctrl", "l")        # focus barre d'adresse
    time.sleep(0.6)
    pyautogui.hotkey("ctrl", "a")
    pyautogui.hotkey("ctrl", "v")
    pyautogui.press("enter")
    time.sleep(cfg.nav_wait)             # laisse le lecteur charger la couverture
    if cfg.first_xy:                      # (optionnel) clic "Premiere page"
        pyautogui.click(cfg.first_xy[0], cfg.first_xy[1])
        time.sleep(cfg.page_wait)


def capture_edition(out_dir: Path, cfg: Cfg) -> tuple[int, list[str]]:
    """Capture toutes les doubles-pages de l'edition affichee (depuis la page 1)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    prev_path = None
    ok_count = 0
    failed: list[str] = []
    for i in range(cfg.max_count):
        target = out_dir / f"p{i + 1:02d}.pdf"
        ok = False
        for _ in range(cfg.max_retries + 1):
            ok = capture_once(target, cfg)
            if ok:
                break
            C.close_stray_windows()
        if not ok:
            failed.append(target.name)
            print(f"      !! {target.name} echec")
        else:
            if prev_path is not None and C.pdf_duplicate(prev_path, target):
                target.unlink(missing_ok=True)       # page identique = fin d'edition
                print(f"      fin detectee apres {ok_count} pages")
                break
            prev_path = target
            ok_count += 1
            print(f"      p{i + 1:02d} OK ({target.stat().st_size // 1024} Ko)")
        C.close_stray_windows()
        turn_page(cfg)
    return ok_count, failed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Capture en lot d'editions Paris-Turf.")
    ap.add_argument("--editions", default="editions_paristurf.json",
                    help="Fichier JSON des editions (date, url).")
    ap.add_argument("--from", dest="date_from", default=None, help="Date mini (AAAA-MM-JJ).")
    ap.add_argument("--to", dest="date_to", default=None, help="Date maxi (AAAA-MM-JJ).")
    ap.add_argument("--limit", type=int, default=None, help="Nombre max d'editions a traiter.")
    ap.add_argument("--skip-existing", action="store_true",
                    help="Ignorer les editions deja terminees (marqueur .done).")
    ap.add_argument("--lead", type=float, default=6.0,
                    help="Compte a rebours avant de demarrer (focus Chrome).")
    ap.add_argument("--nav-wait", type=float, default=Cfg.nav_wait,
                    help="Attente de chargement du lecteur apres navigation.")
    ap.add_argument("--print-wait", type=float, default=Cfg.print_wait)
    ap.add_argument("--page-wait", type=float, default=Cfg.page_wait)
    ap.add_argument("--max-count", type=int, default=Cfg.max_count)
    ap.add_argument("--next-xy", nargs=2, type=int, default=list(Cfg.next_xy))
    ap.add_argument("--first-xy", nargs=2, type=int, default=None,
                    help="(optionnel) coordonnees du bouton 'Premiere page'.")
    ap.add_argument("--yes", action="store_true", help="Pas de confirmation.")
    ap.add_argument("--no-failsafe", action="store_true",
                    help="Desactive l'arret d'urgence 'souris dans un coin' (pyautogui). "
                         "RECOMMANDE pour un gros lot sans surveillance : un frolement "
                         "de souris ne tuera plus le batch. Arret = Ctrl+C dans ce terminal.")
    args = ap.parse_args(argv)

    try:
        import pyautogui
    except ImportError:
        print("pyautogui manquant : pip install pyautogui", file=sys.stderr)
        return 1
    pyautogui.FAILSAFE = not args.no_failsafe
    pyautogui.PAUSE = 0.25

    cfg = Cfg()
    cfg.nav_wait = args.nav_wait
    cfg.print_wait = args.print_wait
    cfg.page_wait = args.page_wait
    cfg.max_count = args.max_count
    cfg.next_xy = tuple(args.next_xy)
    cfg.first_xy = tuple(args.first_xy) if args.first_xy else None

    eds = json.loads(Path(args.editions).read_text(encoding="utf-8"))
    if args.date_from:
        eds = [e for e in eds if e["date"] >= args.date_from]
    if args.date_to:
        eds = [e for e in eds if e["date"] <= args.date_to]
    eds = sorted(eds, key=lambda e: e["date"], reverse=True)  # recent -> ancien
    if args.limit:
        eds = eds[: args.limit]

    if not eds:
        print("Aucune edition dans la plage demandee.", file=sys.stderr)
        return 1

    inbox = ROOT / "inbox"
    print("=" * 66)
    print(f"Editions a capturer : {len(eds)}  ({eds[-1]['date']} -> {eds[0]['date']})")
    print(f"Destination         : {inbox}\\<date>\\pNN.pdf")
    print("Rappel : Chrome connecte, maximise, impression = 'Fichier PDF'.")
    if args.no_failsafe:
        print("STOP : Ctrl+C dans ce terminal  (garde-fou 'souris coin' DESACTIVE).")
    else:
        print("STOP urgence : souris dans le COIN HAUT-GAUCHE.")
    print("=" * 66)
    if not args.yes:
        if input("Lancer ? mets Chrome au premier plan puis O + Entree : ").strip().lower() \
                not in ("o", "oui", "y", "yes"):
            print("Annule.")
            return 0

    print(f"\nDemarrage dans {args.lead:.0f}s — clique dans Chrome...")
    for s in range(int(args.lead), 0, -1):
        print(f"  {s}...", end="\r", flush=True)
        time.sleep(1)
    print(" " * 20, end="\r")

    manifest = []
    t0 = time.time()
    empty_streak = 0
    try:
        for n, e in enumerate(eds, 1):
            date, url = e["date"], e["url"]
            out_dir = inbox / date
            done = out_dir / ".done"
            if args.skip_existing and done.exists():
                print(f"[{n}/{len(eds)}] {date} : deja fait, saute.")
                continue
            print(f"\n[{n}/{len(eds)}] === {date} ===")
            try:
                navigate_to(url, cfg)
                count, failed = capture_edition(out_dir, cfg)
            except KeyboardInterrupt:
                raise
            except Exception as exc:  # une edition qui plante ne doit PAS tuer le lot
                C.close_stray_windows()
                print(f"   [ERREUR] {date}: {exc!r} -> on passe a la suivante.")
                manifest.append({"date": date, "pages": 0, "failed": ["exception"]})
                count = 0
            else:
                if not failed:
                    done.write_text(f"{count} pages\n", encoding="utf-8")
                manifest.append({"date": date, "pages": count, "failed": failed})
                print(f"   -> {date} : {count} pages"
                      + (f", ECHECS {failed}" if failed else ""))
            # garde-fou : 2 editions de suite SANS page = probleme systemique -> stop
            if count == 0:
                empty_streak += 1
                if empty_streak >= 2:
                    print("\n[STOP] 2 editions de suite sans aucune page capturee.\n"
                          "       Verifie que Chrome est connecte a Paris-Turf et au\n"
                          "       premier plan, puis relance avec --skip-existing.")
                    break
            else:
                empty_streak = 0
    except KeyboardInterrupt:
        print("\n\nInterrompu (Ctrl+C). Pour REPRENDRE la ou tu en etais, relance "
              "la meme commande avec --skip-existing.")

    dur = int(time.time() - t0)
    (inbox / "batch_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nTermine en {dur // 60} min. {len(manifest)} editions traitees.")
    tot = sum(m["pages"] for m in manifest)
    ko = [m["date"] for m in manifest if m["failed"]]
    print(f"Total pages capturees : {tot}")
    if ko:
        print(f"Editions avec echecs (a reprendre) : {', '.join(ko)}")
    print("\nOCR de tout : .\\.venv\\Scripts\\python.exe paristurf_extract_all.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
