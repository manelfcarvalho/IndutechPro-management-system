"""Empacotar apenas os recursos estáticos permitidos."""
import PyInstaller.__main__

if __name__ == "__main__":
    PyInstaller.__main__.run(["--clean", "--noconfirm", "Indutechpro.spec"])
