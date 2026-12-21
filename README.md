# IndutechPro

IndutechPro is a desktop application for preparing repair estimates, managing customers and component stock, and printing repair sheets. It runs locally with Python, CustomTkinter and SQLite. The distribution target is Windows x64. The interface and printed documents use European Portuguese.

## Try it with sample data

On macOS, run `./demo.command` from the repository root. The launcher looks for a Python installation with Tk and the application dependencies. It can also use `uv`.

With dependencies installed, run `python main.py --demo`. For a packaged Windows installation, run `.\Indutechpro.exe --demo` in PowerShell. The demo creates 32 customers, 32 repairs and six components in a temporary directory. Files you explicitly export outside that directory survive the session.

**Existing installation?** Keep the executable beside the original `database/` folder. If asked to create a blank database, cancel and check the folder. Follow the [upgrade and recovery guide](docs/OPERATIONS.md#upgrading-an-existing-installation) before replacing anything.

## Prepare and print an estimate

1. Open **Nova reparação**. Find the customer and enter the equipment and fault details.
2. Select **Componentes** to add stock items. If an item is missing, create it directly from the repair.
3. Review **Custos** and save. Stock changes when the repair is saved. Payment starts as pending.
4. Open the saved repair under **Reparações**. Optionally enter an invoice reference under **Prazos e notas**. Choose **Guardar PDF** and print from a PDF reader.
5. Register payment when received. Generate the PDF again to show the updated payment information.

The dashboard links to repairs, customers, outstanding net payments and the component catalogue. Reports show receipts and estimated margins. [Excel exchange](docs/OPERATIONS.md#excel-exchange) includes a preview, conflict checks and a verified pre-import database copy. Use SQLite backups for recovery.

| Shortcut | macOS | Windows |
| --- | --- | --- |
| Search across the company | Cmd+K | Ctrl+K |
| Filter the current list | Cmd+F | Ctrl+F |
| Start a repair | Cmd+N | Ctrl+N |

## Development setup

Use Python 3.11 or 3.12 with Tk. Check Tk with `python -m tkinter`. Run these commands from the repository root.

### macOS or Linux

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python main.py --demo
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py --demo
```

For runtime dependencies alone, use `requirements-app.txt`. Running `python main.py` without `--demo` opens persistent storage. Keep development separate from a working installation.

## Validation and packaging

Use the virtual environment's Python for these commands. On Windows you can replace `python` with `.\.venv\Scripts\python.exe`.

```sh
python -m ruff check --select E9,F63,F7,F82,F401,F841
python -m unittest discover tests -v
python -m scripts.stress
python -m scripts.smoke_ui
```

On headless Linux, use `xvfb-run -a python -m scripts.smoke_ui`. Run `python -m scripts.benchmark` for query timings on a temporary dataset of 10,000 repairs. PowerShell helpers include `.\scripts\run_tests.ps1` for compilation and unit tests, and `.\scripts\clean_generated.ps1` for generated caches.

On Windows x64, `python build_exe.py` creates `dist/Indutechpro.exe`. Run `.\dist\Indutechpro.exe --self-test` in an isolated folder. [CI](.github/workflows/ci.yml) tests Linux on Python 3.11 and 3.12 and builds and tests the Windows executable. Publishing a signed update is a separate step.

## Documentation

- [Daily use, backups, upgrades and recovery](docs/OPERATIONS.md)
- [Project layout and local data](docs/PROJECT_STRUCTURE.md)
- [Update security and release checklist](docs/RELEASES.md)
- [Contributor and agent instructions](AGENTS.md)

## License

Copyright (c) 2026 Manel. All rights reserved. This repository is public for portfolio and technical review. See [LICENSE](LICENSE) for permission requirements.
