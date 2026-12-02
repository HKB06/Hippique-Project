r"""OCR + export JSON/Word de TOUS les dossiers captures (inbox/<date>).

Parcourt inbox/AAAA-MM-JJ/ et produit out/paristurf/<date>.json + .docx pour
chacun, en sautant ceux deja faits (sauf --force). Peut tourner longtemps (OCR).

Exemples :
    .\.venv\Scripts\python.exe paristurf_extract_all.py
    .\.venv\Scripts\python.exe paristurf_extract_all.py --from 2026-11-01 --force
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import paristurf_extract as E

ROOT = Path(__file__).resolve().parent
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OCR en lot de tous les dossiers inbox/<date>.")
    ap.add_argument("--inbox", default=str(ROOT / "inbox"))
    ap.add_argument("--out", default=str(ROOT / "out" / "paristurf"))
    ap.add_argument("--from", dest="date_from", default=None)
    ap.add_argument("--to", dest="date_to", default=None)
    ap.add_argument("--force", action="store_true", help="Refaire meme si le JSON existe.")
    ap.add_argument("--no-ocr", action="store_true", help="Ne pas forcer l'OCR.")
    args = ap.parse_args(argv)

    inbox = Path(args.inbox)
    out_dir = Path(args.out)
    dirs = sorted(d for d in inbox.iterdir() if d.is_dir() and DATE_RE.match(d.name))
    if args.date_from:
        dirs = [d for d in dirs if d.name >= args.date_from]
    if args.date_to:
        dirs = [d for d in dirs if d.name <= args.date_to]
    if not dirs:
        print("Aucun dossier inbox/<date> a traiter.", file=sys.stderr)
        return 1

    todo = []
    for d in dirs:
        if not list(d.glob("*.pdf")):
            continue
        if not args.force and (out_dir / f"{d.name}.json").exists():
            continue
        todo.append(d)

    print(f"{len(todo)} edition(s) a OCRiser (sur {len(dirs)} dossiers).")
    t0 = time.time()
    done = 0
    for i, d in enumerate(todo, 1):
        print(f"\n[{i}/{len(todo)}] === {d.name} ===")
        argv_e = ["--in", str(d), "--date", d.name, "--out", str(out_dir)]
        if not args.no_ocr:
            argv_e.append("--ocr")
        try:
            rc = E.main(argv_e)
            if rc == 0:
                done += 1
        except Exception as exc:  # noqa: BLE001
            print(f"   [erreur] {d.name}: {exc}", file=sys.stderr)

    dur = int(time.time() - t0)
    print(f"\nTermine en {dur // 60} min. {done}/{len(todo)} editions OCRisees.")
    print(f"Sorties dans {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
