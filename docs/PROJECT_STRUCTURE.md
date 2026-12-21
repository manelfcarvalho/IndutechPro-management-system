# Project layout

Run commands from the repository root. In a packaged installation, data paths are relative to the folder containing `Indutechpro.exe`.

## Source code

| Path | Responsibility |
| --- | --- |
| `main.py` | Starts the app, demo, isolated self-test or update installer |
| `database/db_manager.py` | SQLite schema, transactions, stock and repairs |
| `database/excel_export.py`, `database/excel_import.py`, `database/excel_history.py` | Streaming workbook export, validation, atomic imports and historical link checks |
| `ui/excel.py` | Excel preview, change details and confirmation |
| `database/pricing.py` | Line rounding, historical rates, VAT and totals |
| `database/office.py` | Search, filtering, pagination and dashboard queries |
| `database/recovery.py` | Backup validation, retention and restore |
| `ui/app.py`, `ui/pages/` | Navigation, application lifecycle and main screens |
| `ui/listing.py`, `ui/grid.py` | Tables, saved views and record actions |
| `ui/repair_editor.py`, `ui/pages/service_page.py` | Editing and creating repairs |
| `ui/pdf_exporter.py` | A4 repair sheets and atomic PDF replacement |
| `version.py`, `updater.py` | Version, public verification key and Windows updates |
| `scripts/`, `tests/` | Demo, benchmarks, UI checks, signing and regression tests |

## Local data

Keep these paths private. The source checkout also uses `database/` for Python modules. Never delete that directory as a cleanup step.

| Path | Contents |
| --- | --- |
| `database/indutechpro.db` | Customers, repairs, prices, stock and preferences |
| `database/indutechpro.db-wal`, `database/indutechpro.db-shm` | SQLite sidecars that may exist alongside the database |
| `assets/components/`, `assets/datasheets/`, `assets/repairs/` | User files and older attachments |
| `backups/` | Local copies and the optional secondary destination setting |
| `.update/` | Staged updates and the previous executable after replacement |

See [Operations](OPERATIONS.md) for consistent backups and restoration.

## Build and configuration

- `requirements-app.txt` lists runtime packages. `requirements-dev.txt` also installs build and testing tools. `pyproject.toml` contains project metadata and Ruff settings.
- `build_exe.py` and `Indutechpro.spec` configure PyInstaller. The fixed logo is the only project asset included.
- `build/` contains generated build files. `dist/` contains the resulting executable. Preserve any folder in active use as an installation.
- `.github/workflows/ci.yml` defines automated checks and artifact upload. `.gitignore` excludes many local files. Always inspect staged files before committing.
