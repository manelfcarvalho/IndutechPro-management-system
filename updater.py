"""Atualizações Windows assinadas pelo titular da chave local."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tkinter import messagebox
from urllib.request import urlopen

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from version import PUBLIC_KEY, VERSION

REPO = "manelfcarvalho/IndutechPro-management-system"
EXE = "Indutechpro.exe"
ROOT = Path(sys.executable).parent


def payload(version, file):
    with open(file, "rb") as stream:
        return f"Indutechpro-windows-x64:{version}:{hashlib.file_digest(stream, 'sha256').hexdigest()}".encode()


def verify(version, file, signature):
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY)).verify(signature, payload(version, file))


def newer(value, current=VERSION):
    return bool(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value)) and tuple(map(int, value.split("."))) > tuple(
        map(int, current.split("."))
    )


def latest():
    from urllib.error import HTTPError

    try:
        with urlopen(f"https://api.github.com/repos/{REPO}/releases/latest", timeout=8) as response:
            release = json.load(response)
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    tag = release["tag_name"]
    if (
        tag.startswith("v")
        and newer(tag[1:])
        and not release["prerelease"]
        and {EXE, EXE + ".sig"} <= {item["name"] for item in release["assets"]}
    ):
        return tag[1:], release.get("body", "")[:600]


def download(version):
    folder = ROOT / ".update"
    folder.mkdir(exist_ok=True)
    file = folder / EXE
    url = f"https://github.com/{REPO}/releases/download/v{version}/{EXE}"
    with urlopen(url + ".sig", timeout=15) as stream:
        sig = stream.read(65)
    with urlopen(url, timeout=60) as stream, open(file.with_suffix(".part"), "wb") as target:
        shutil.copyfileobj(stream, target)
    verify(version, file.with_suffix(".part"), sig)
    os.replace(file.with_suffix(".part"), file)
    (folder / (EXE + ".sig")).write_bytes(sig)
    return file


def launch(file, *args):
    return subprocess.Popen(
        [str(file), *args], cwd=file.parent, env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    )


def ready():
    if sys.argv[1:] == ["--updated"]:
        (ROOT / ".update" / "ready").write_text(VERSION)


def install():
    if ROOT.name != ".update" or not getattr(sys, "frozen", False):
        raise RuntimeError("Instalador inválido")
    file = ROOT / EXE
    verify(VERSION, file, (ROOT / (EXE + ".sig")).read_bytes())
    original = ROOT.parent / EXE
    previous = ROOT / "previous.exe"
    marker = ROOT / "ready"
    marker.unlink(missing_ok=True)
    staged = ROOT / "verified.tmp"
    shutil.copyfile(file, staged)
    verify(VERSION, staged, (ROOT / (EXE + ".sig")).read_bytes())
    for _ in range(120):
        try:
            shutil.copyfile(original, previous)
            os.replace(staged, original)
            break
        except PermissionError:
            time.sleep(0.5)
    else:
        raise RuntimeError("Feche todas as instâncias antes de atualizar.")
    try:
        process = launch(original, "--updated")
        for _ in range(180):
            if marker.exists() and marker.read_text() == VERSION:
                return
            if process.poll() is not None:
                break
            time.sleep(0.5)
        if process.poll() is None:
            messagebox.showwarning("Atualização", "Arranque demorado. A cópia anterior está em .update/previous.exe.")
            return
        raise RuntimeError("Falha ao iniciar a nova versão.")
    except Exception:
        os.replace(previous, original)
        launch(original)
        raise


def check(app, quiet=False):
    from ui.utils import run_db_operation

    if getattr(app, "checking", False):
        return
    if not getattr(sys, "frozen", False) or sys.platform != "win32" or Path(sys.executable).name != EXE:
        if not quiet:
            messagebox.showinfo("Atualizações", "Use o executável Windows Indutechpro.exe para atualizar.")
        return
    app.checking = True

    def finish(file, error):
        app.checking = False
        if error:
            messagebox.showerror("Atualização cancelada", f"Falha na transferência ou na assinatura. {error}")
            return
        if not messagebox.askyesno(
            "Instalar atualização", "Conclua as edições abertas. Criar cópia e reiniciar agora?"
        ):
            return
        if "service" in app.pages:
            if not app.pages["service"].save_draft():
                messagebox.showerror("Atualização cancelada", "Não foi possível guardar o rascunho.")
                return
        if not app.db_manager.create_backup(full=True):
            messagebox.showerror("Falha na cópia", app.db_manager.backup_error)
            return
        try:
            launch(file, "--install")
        except OSError as exc:
            messagebox.showerror("Atualização", str(exc))
            return
        app.db_manager.close_connection()
        app.root.destroy()

    def found(result, error):
        app.checking = False
        if not result:
            if not quiet:
                messagebox.showinfo(
                    "Atualizações",
                    "Não foi possível consultar o GitHub." if error else "Sem atualizações assinadas disponíveis.",
                )
            return
        version, notes = result
        if messagebox.askyesno("Atualização disponível", f"Versão {VERSION} → {version}\n{notes}\nTransferir agora?"):
            app.checking = True
            run_db_operation(app.root, lambda: download(version), finish)

    run_db_operation(app.root, latest, found)
