# IndutechPro contributor instructions

## Language and terminology

- Use European Portuguese for chat replies, questions and progress updates unless requested otherwise.
- Use English for project documentation, new code comments, commit messages, pull request titles and descriptions, reviews, and release notes, even when the request is in Portuguese.
- Keep the application, printed PDFs, and user-facing messages in European Portuguese. Quote exact interface labels in English documentation.
- Use “empresa” for the company, “componente” for a stock item, “reparação” for a repair and “mão de obra” for labour. Payment is either “Pendente” or “Pago”. Keep repair progress out of the workflow.

## Before editing

Read [README.md](README.md), [operations](docs/OPERATIONS.md) and applicable local instructions. Check `git status`, preserve other work and use a feature branch. The supported distribution is Windows x64 with Python 3.11+ source, CustomTkinter and SQLite.

Use synthetic data and temporary databases. Never test against the live company database or upload customer data. Test migrations on isolated copies and verify backup and recovery before schema changes. Preserve existing installations, including legacy fields when retiring a feature.

## Business rules

- Commit a repair and its stock movements in one transaction. Reject negative stock. Support legacy component codes and current IDs.
- Use `database/pricing.py` for currency and rounding. Preserve recorded prices on reprints. Keep net, VAT and gross separate. A PDF breakdown must never change stored totals.
- Do not silently edit customer records. Excel exports cannot replace SQLite backups.
- Update widgets only on the Tk thread. Move slow operations off the event loop.

## Verification and release

Install `requirements-dev.txt` in a virtual environment. Follow the [validation commands](README.md#validation-and-packaging), including the UI smoke test. Check all six main screens at minimum and normal sizes, plus any affected secondary views. Add a regression test for each fix. Verify generated PDFs visually and check the amounts and page breaks.

Never commit signing keys, databases, private attachments, customer reports or builds. Package only the fixed logo from application assets. Keep CI builds separate from release publication. Require approval, successful Windows CI and an isolated executable test before distributing a signed release. Follow the [release checklist](docs/RELEASES.md). Preserve the pinned public key unless there is a migration plan for existing clients.
