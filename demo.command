#!/bin/zsh
set -eu
cd -- "${0:A:h}"
for interpreter in .venv-demo/bin/python .venv/bin/python python3; do
    if "$interpreter" -c 'from importlib.util import find_spec; import tkinter, _tkinter; import sys; sys.exit(not all(find_spec(m) for m in "customtkinter tkcalendar reportlab cryptography openpyxl xlsxwriter PIL".split()))' 2>/dev/null; then
        exec "$interpreter" main.py --demo
    fi
done
if command -v uv >/dev/null; then
    exec uv run --no-project --python 3.12 --managed-python --with-requirements requirements-app.txt main.py --demo
fi
echo "É necessário Python com Tk e as dependências em requirements-app.txt. Consulte o README.md."
exit 1
