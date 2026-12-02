r"""Capture automatique des doubles-pages du lecteur Paris-Turf (abonne) en PDF.

Idee : on reproduit TES gestes (Ctrl+P -> Enregistrer -> nom du fichier -> Entree
-> page suivante) en boucle, via des combinaisons de touches. Aucun scraping :
on utilise la fonction d'impression officielle de ton navigateur sur TON edition.

Prerequis (une seule fois) :
    - Ouvre l'edition dans Chrome (lecteur plein ecran).
    - Fais un Ctrl+P a la main et verifie que la destination est "Fichier PDF"
      (Chrome la memorise ensuite).
    - Mets-toi sur la 1re page a capturer.

Lancement :
    .\.venv\Scripts\python.exe paristurf_capture.py --date 2026-11-24 --count 25 --start 2

    # si la fleche droite ne tourne pas les pages, utilise un clic sur le bouton ">" :
    #   repere les coordonnees (x,y) du bouton "page suivante" puis :
    .\.venv\Scripts\python.exe paristurf_capture.py --date 2026-11-24 --count 25 --start 2 --next click --next-xy 1858 611

Apres la capture :
    .\.venv\Scripts\python.exe paristurf_extract.py --in inbox/2026-11-24 --date 2026-11-24 --ocr

SECURITE : pour tout stopper en urgence, jette la souris dans le COIN HAUT-GAUCHE
de l'ecran (failsafe pyautogui) -> le script s'arrete immediatement.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Titres de fenetres (Windows FR + fallback EN)
SAVE_RE = re.compile(r"enregistrer sous|save as", re.I)
CONFIRM_RE = re.compile(r"confirmer.*enregistrement|confirm save|remplacer|replace", re.I)
PREVIEW_RE = re.compile(r"about:blank", re.I)


def set_clipboard(text: str) -> bool:
    """Place 'text' dans le presse-papiers (robuste, independant du clavier AZERTY).

    Retente quelques fois si le presse-papiers est momentanement verrouille par
    un autre processus, et NE LEVE PAS d'exception (pour ne pas tuer un gros lot).
    """
    safe = text.replace("'", "''")
    for _ in range(3):
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{safe}'"],
                check=True, capture_output=True, timeout=15,
            )
            return True
        except Exception:
            time.sleep(0.5)
    print("  [warn] presse-papiers indisponible (reessais epuises).", file=sys.stderr)
    return False


def pdf_is_valid_page(path: Path, min_dim: int, min_tiles: int) -> bool:
    """Une vraie page du lecteur = mosaique de plusieurs tuiles d'image haute-res.

    Une capture parasite (page web normale, apercu...) n'a qu'1 image et/ou
    beaucoup de texte selectionnable -> on la rejette.
    """
    try:
        import pymupdf
    except ImportError:
        # pas de pymupdf : on se rabat sur la taille du fichier (> 400 Ko)
        return path.stat().st_size > 400 * 1024
    try:
        doc = pymupdf.open(str(path))
        try:
            for pno in range(doc.page_count):
                big = 0
                for img in doc.get_page_images(pno):
                    info = doc.extract_image(img[0])
                    if max(info.get("width", 0), info.get("height", 0)) >= min_dim:
                        big += 1
                if big >= min_tiles:
                    return True
            return False
        finally:
            doc.close()
    except Exception:
        return False


def pdf_signature(path: Path) -> str | None:
    """Empreinte du contenu rendu (pour detecter une page identique = fin d'edition)."""
    try:
        import pymupdf
        import hashlib
    except ImportError:
        return None
    try:
        doc = pymupdf.open(str(path))
        try:
            parts = []
            for i in range(doc.page_count):
                pix = doc[i].get_pixmap(dpi=36)
                parts.append(hashlib.md5(pix.tobytes("png")).hexdigest()[:10])
            return "|".join(parts)
        finally:
            doc.close()
    except Exception:
        return None


def pdf_duplicate(path_a: Path, path_b: Path, dpi: int = 36,
                  threshold: float = 0.035) -> bool:
    """True si les deux PDF rendent des pages quasi identiques (fin d'edition).

    Compare les pages en niveaux de gris : moyenne des differences absolues
    normalisee (0..1). Deux impressions de la MEME page ne different que du bruit
    de re-encodage (<2 %), alors que deux pages differentes de l'edition different
    d'au moins ~5,8 % (mesure sur editions reelles) -> seuil 3,5 % tres sur.
    Tolerant au MD5 (qui lui echoue sur le moindre pixel different).
    """
    try:
        import pymupdf
    except ImportError:
        return False
    try:
        da = pymupdf.open(str(path_a))
        db = pymupdf.open(str(path_b))
        try:
            if da.page_count != db.page_count:
                return False
            for i in range(da.page_count):
                pa = da[i].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
                pb = db[i].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
                if pa.width != pb.width or pa.height != pb.height:
                    return False
                sa, sb = pa.samples, pb.samples
                if len(sa) != len(sb) or not sa:
                    return False
                total = sum(abs(x - y) for x, y in zip(sa, sb))
                if total / (len(sa) * 255) > threshold:
                    return False
            return True
        finally:
            da.close()
            db.close()
    except Exception:
        return False


def wait_for_pdf(path: Path, timeout: float, min_dim: int, min_tiles: int) -> bool:
    """Attend que le PDF apparaisse ET soit entierement ecrit ET valide."""
    deadline = time.time() + timeout
    last_size = -1
    stable = 0
    while time.time() < deadline:
        if path.exists():
            size = path.stat().st_size
            if size == last_size and size > 0:
                stable += 1
                if stable >= 2:  # taille stable sur 2 sondages -> ecriture finie
                    return pdf_is_valid_page(path, min_dim, min_tiles)
            else:
                stable = 0
            last_size = size
        time.sleep(0.4)
    return False


# --------------------------------------------------------------------------- #
# Detection / gestion des fenetres (apercu, "Enregistrer sous", confirmation)
# --------------------------------------------------------------------------- #
def _get_window(regex: re.Pattern):
    try:
        import pygetwindow as gw
    except ImportError:
        return None
    for t in gw.getAllTitles():
        if t and regex.search(t):
            wins = gw.getWindowsWithTitle(t)
            if wins:
                return wins[0]
    return None


def _wait_window(regex: re.Pattern, timeout: float):
    deadline = time.time() + timeout
    while time.time() < deadline:
        w = _get_window(regex)
        if w:
            return w
        time.sleep(0.3)
    return None


def _activate(win) -> None:
    try:
        win.activate()
    except Exception:
        try:
            win.minimize()
            win.restore()
        except Exception:
            pass
    time.sleep(0.3)


def _window_with_title(title: str):
    try:
        import pygetwindow as gw
    except ImportError:
        return None
    ws = gw.getWindowsWithTitle(title)
    return ws[0] if ws else None


def close_stray_windows(max_rounds: int = 16) -> int:
    """Ferme les fenetres d'impression/enregistrement restees ouvertes.

    On tente d'abord une fermeture propre (sans clavier) pour ne PAS envoyer
    d'Echap parasite au lecteur ; on n'utilise Echap que si la fenetre resiste.
    """
    import pyautogui
    closed = 0
    for _ in range(max_rounds):
        w = _get_window(CONFIRM_RE) or _get_window(SAVE_RE) or _get_window(PREVIEW_RE)
        if not w:
            break
        title = w.title
        try:
            w.close()
        except Exception:
            pass
        time.sleep(0.4)
        still = _window_with_title(title)
        if still is not None:                     # a resiste -> activer + Echap
            _activate(still)
            pyautogui.press("esc")
            time.sleep(0.4)
        closed += 1
    return closed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Capture auto des doubles-pages Paris-Turf en PDF (impression navigateur)."
    )
    ap.add_argument("--date", required=True, help="Date de l'edition, ex 2026-11-24.")
    ap.add_argument("--count", type=int, default=None,
                    help="Nombre de doubles-pages a imprimer. Si omis : s'arrete tout "
                         "seul a la fin de l'edition (page identique detectee).")
    ap.add_argument("--max-count", type=int, default=60,
                    help="Securite : nombre maxi de captures si --count n'est pas donne.")
    ap.add_argument("--no-auto-stop", action="store_true",
                    help="Desactive l'arret automatique en fin d'edition.")
    ap.add_argument("--start", type=int, default=2,
                    help="Numero de depart pour nommer les fichiers pNN.pdf (defaut 2).")
    ap.add_argument("--out-dir", default=None,
                    help="Dossier de sortie (defaut inbox/<date>).")
    ap.add_argument("--prefix", default="p", help="Prefixe des fichiers (defaut 'p').")
    # Temporisations (en secondes) - a allonger si ton PC est lent.
    ap.add_argument("--print-wait", type=float, default=2.8,
                    help="Attente apres Ctrl+P (apercu d'impression).")
    ap.add_argument("--dialog-wait", type=float, default=2.0,
                    help="(obsolete) ancienne attente fixe apres 'Enregistrer'.")
    ap.add_argument("--dialog-timeout", type=float, default=7.0,
                    help="Secondes max d'attente de la fenetre 'Enregistrer sous'.")
    ap.add_argument("--save-wait", type=float, default=1.5,
                    help="Attente apres validation du nom (ecriture du PDF).")
    ap.add_argument("--page-wait", type=float, default=2.0,
                    help="Attente apres changement de page (chargement).")
    ap.add_argument("--lead", type=float, default=6.0,
                    help="Compte a rebours avant de demarrer (pour cliquer dans Chrome).")
    # Methode pour tourner la page.
    ap.add_argument("--next", choices=["right", "space", "pagedown", "click"],
                    default="right", help="Comment tourner la page (defaut: fleche droite).")
    ap.add_argument("--next-xy", nargs=2, type=int, metavar=("X", "Y"), default=None,
                    help="Coordonnees du bouton 'page suivante' si --next click.")
    # Methode pour declencher l'enregistrement.
    ap.add_argument("--save-xy", nargs=2, type=int, metavar=("X", "Y"), default=None,
                    help="Coordonnees du bouton 'Enregistrer' (sinon: touche Entree).")
    # Robustesse.
    ap.add_argument("--save-timeout", type=float, default=15.0,
                    help="Secondes max d'attente de l'apparition du PDF sur le disque.")
    ap.add_argument("--max-retries", type=int, default=2,
                    help="Nombre de reessais si la capture d'une page echoue.")
    ap.add_argument("--min-image-dim", type=int, default=500,
                    help="Dimension mini (px) d'une image pour compter une tuile.")
    ap.add_argument("--min-tiles", type=int, default=4,
                    help="Nombre mini de tuiles d'image pour valider une page du lecteur.")
    ap.add_argument("--yes", action="store_true", help="Ne pas demander de confirmation.")
    args = ap.parse_args(argv)

    try:
        import pyautogui
    except ImportError:
        print("pyautogui manquant : pip install pyautogui", file=sys.stderr)
        return 1

    pyautogui.FAILSAFE = True   # souris dans le coin haut-gauche = stop
    pyautogui.PAUSE = 0.25      # petite pause entre chaque action

    out_dir = Path(args.out_dir) if args.out_dir else (ROOT / "inbox" / args.date)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.next == "click" and not args.next_xy:
        print("--next click exige --next-xy X Y", file=sys.stderr)
        return 1

    print("=" * 64)
    print(f"Edition      : {args.date}")
    if args.count:
        print(f"Doubles-pages: {args.count}  (fichiers {args.prefix}{args.start:02d} ... "
              f"{args.prefix}{args.start + args.count - 1:02d})")
    else:
        print(f"Doubles-pages: AUTO (arret a la fin de l'edition, max {args.max_count})")
    print(f"Destination  : {out_dir}")
    print(f"Page suivante: {args.next}" + (f" {tuple(args.next_xy)}" if args.next_xy else ""))
    print("Rappel       : destination d'impression = 'Fichier PDF' dans Chrome.")
    print("STOP urgence : souris dans le COIN HAUT-GAUCHE de l'ecran.")
    print("=" * 64)

    if not args.yes:
        resp = input("Lancer ? Mets Chrome (lecteur) au premier plan puis tape O + Entree : ")
        if resp.strip().lower() not in ("o", "oui", "y", "yes"):
            print("Annule.")
            return 0

    print(f"\nDemarrage dans {args.lead:.0f}s — clique dans la fenetre du lecteur Chrome...")
    for s in range(int(args.lead), 0, -1):
        print(f"  {s}...", end="\r", flush=True)
        time.sleep(1)
    print(" " * 20, end="\r")

    n0 = close_stray_windows()
    if n0:
        print(f"Nettoyage initial : {n0} fenetre(s) d'impression/enregistrement fermee(s).")
        time.sleep(0.5)

    def capture_once(target: Path) -> bool:
        """Imprime la page courante vers 'target'. Renvoie True si le PDF est valide."""
        close_stray_windows()                     # repart d'un etat propre
        target.unlink(missing_ok=True)            # pas de dialogue d'ecrasement
        set_clipboard(str(target))

        pyautogui.hotkey("ctrl", "p")             # ouvre l'apercu d'impression
        _wait_window(PREVIEW_RE, 6.0)             # attend la fenetre d'apercu
        time.sleep(args.print_wait)               # laisse le rendu se terminer

        # declenche "Enregistrer" PUIS attend reellement la fenetre "Enregistrer sous"
        dlg = None
        for _ in range(4):
            if args.save_xy:
                pyautogui.click(args.save_xy[0], args.save_xy[1])
            else:
                pyautogui.press("enter")
            dlg = _wait_window(SAVE_RE, args.dialog_timeout)
            if dlg:
                break
            time.sleep(0.8)                       # apercu pas encore pret -> on re-essaie
        if not dlg:
            return False

        _activate(dlg)                            # fenetre "Enregistrer sous" : colle le chemin
        pyautogui.hotkey("ctrl", "a")
        pyautogui.hotkey("ctrl", "v")
        pyautogui.press("enter")

        conf = _wait_window(CONFIRM_RE, 1.5)      # confirmation d'ecrasement eventuelle
        if conf:
            _activate(conf)
            pyautogui.press("enter")
            time.sleep(0.4)

        return wait_for_pdf(target, args.save_timeout, args.min_image_dim, args.min_tiles)

    def turn_page() -> None:
        if args.next == "click":
            pyautogui.click(args.next_xy[0], args.next_xy[1])
        else:
            pyautogui.press(args.next)   # right / space / pagedown
        time.sleep(args.page_wait)

    total = args.count if args.count else args.max_count
    auto_stop = not args.no_auto_stop
    failed: list[str] = []
    prev_path: Path | None = None
    for i in range(total):
        idx = args.start + i
        target = out_dir / f"{args.prefix}{idx:02d}.pdf"
        ok = False
        for attempt in range(1, args.max_retries + 2):  # 1 essai + N reessais
            tag = "" if attempt == 1 else f" (reessai {attempt - 1})"
            print(f"[{i + 1}/{total}] -> {target.name}{tag}")
            ok = capture_once(target)
            if ok:
                print(f"    OK ({target.stat().st_size // 1024} Ko)")
                break
            # echec : on ferme tout dialogue/apercu reste ouvert puis on recommence
            n = close_stray_windows()
            print(f"    echec, {n} fenetre(s) parasite(s) fermee(s), on reessaie...")
        if not ok:
            failed.append(target.name)
            print(f"    !! page {target.name} non capturee apres reessais")
        elif auto_stop:
            # page quasi identique a la precedente ? -> on est au bout de l'edition
            if prev_path is not None and pdf_duplicate(prev_path, target):
                target.unlink(missing_ok=True)
                print("    = page identique a la precedente : fin de l'edition detectee, arret.")
                break
            prev_path = target
        close_stray_windows()   # s'assure que rien ne masque le bouton suivant
        turn_page()             # on avance meme en cas d'echec pour rester aligne

    print("\nTermine.")
    pdfs = sorted(out_dir.glob(f"{args.prefix}*.pdf"))
    print(f"{len(pdfs)} PDF dans {out_dir}")
    if failed:
        print(f"ECHECS ({len(failed)}) a reprendre manuellement : {', '.join(failed)}")
    print("\nEtape suivante (extraction JSON + Word) :")
    print(f"  .\\.venv\\Scripts\\python.exe paristurf_extract.py "
          f"--in {out_dir.as_posix()} --date {args.date} --ocr")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
