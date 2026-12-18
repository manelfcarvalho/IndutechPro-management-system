"""Entrada da aplicação e do instalador Windows."""

import sys
from pathlib import Path
from tkinter import messagebox


def main():
    if sys.argv[1:] == ["--demo"]:
        from scripts.demo import main as demo

        demo()
        return
    if sys.argv[1:] == ["--self-test"]:
        from scripts.smoke_ui import main as test

        test()
        return
    if sys.argv[1:] == ["--install"]:
        from updater import install

        install()
        return
    from ui.app import IndutechproApp

    if getattr(sys, "frozen", False):
        db = Path(sys.executable).parent / "database" / "indutechpro.db"
        if not db.exists() and not messagebox.askyesno(
            "Base de dados não encontrada",
            f"Não encontrei {db}.\nSe já usa a aplicação, cancele e coloque o executável na pasta original."
            "\nCriar uma base vazia para uma instalação nova?",
            default="no",
        ):
            return
    app = IndutechproApp()
    app.run()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if "--self-test" in sys.argv:
            raise SystemExit(1) from exc
        messagebox.showerror("Indutechpro", str(exc))
        raise SystemExit(1) from exc
