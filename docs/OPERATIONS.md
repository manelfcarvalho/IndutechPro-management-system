# Operating IndutechPro

This guide uses the Portuguese labels shown in the application. For setup and demo commands, see the [README](../README.md). For signed builds, see the [release checklist](RELEASES.md).

## First use

Run `Indutechpro.exe` from a writable folder on Windows x64. Keep the executable beside the `database/` directory. Only accept the prompt to create an empty database when deliberately setting up a new installation.

To practise, run `.\Indutechpro.exe --demo` from PowerShell or `python main.py --demo` from source. Demo mode uses temporary records and disables updates and restoration. Data and attachments in the temporary directory disappear after a normal exit. Files you explicitly export elsewhere remain there.

### Company and rates

Open **Definições**.

- **Empresa** controls the company name, tax number, address and contacts on repair sheets. Empty optional fields are omitted. Reprints use current company contacts.
- **Tarifas** sets rates before VAT and the VAT percentage. The default is 23%. New and recalculated estimates store the current rate. Older records without saved VAT use 23%.
- **Transporte** uses weight limits in kilograms from lowest to highest. The final price applies above the last limit. Removing all tiers makes shipping free.

## Repair estimates and printing

1. Open **Nova reparação → Identificação**. Select the customer and enter the equipment, serial number or IMEI, and fault description. The form saves a local draft every ten seconds.
2. In **Componentes**, search by code or name. If nothing matches, choose **Criar componente** or press Enter and confirm. Enter the received quantity. Saving creates the stock item and selects one unit for the repair. Cancelling the repair leaves the new item in stock.
3. Review **Custos**. Blank electricity hours or shipping weight count as zero. Check the net amount, VAT and total. **Registar reparação** saves the repair and deducts its components together. Payment starts as **Pendente**.
4. Open the saved record under **Reparações**. Use **Prazos e notas** for expected delivery, warranty, internal notes and the optional **Associar fatura** reference. Enter dates as DD/MM/YYYY. The reference can contain letters and numbers and does not change payment. Internal notes stay out of the PDF.
5. Choose **Guardar PDF**. Open the saved file in a PDF reader to print. Regenerate it after changing payment or invoice details. Previously exported copies remain unchanged unless replaced.

### Reading the printed amounts

**Líquido sem mão de obra** shows the net amount minus the saved labour charge, including a board repair when priced as labour. Components, electricity, transport and diagnostic testing remain in this amount. It appears immediately above **Subtotal líquido** when both labour and other charges are positive and historical prices support the breakdown.

For example, a repair with €45 labour and €35 in other charges shows €35 excluding labour, €80 net, €18.40 VAT at 23% and €98.40 total. The first line is informational. Do not add it to the net subtotal.

**Subtotal líquido** includes labour. VAT applies to the full net subtotal. Reprints preserve recorded totals. On older repairs, unit prices may be indicative or unavailable. The application omits the labour breakdown when the original rate is unavailable.

### Editing and payment

- **Editar reparação** preserves the saved estimate when correcting identification or description. Changing components, labour or other cost inputs asks for confirmation before applying current prices. Only the difference in component quantities is deducted or returned.
- Use **Registar pagamento** to record full payment or **Marcar pendente** to reverse it. In **Clientes**, open the customer history and click a payment label to confirm or reverse payment. Clicking elsewhere on the row opens the record.
- Repair lists use payment and date filters. Earlier progress values remain in existing databases for compatibility. They do not affect searches, payment or totals.

## Finding records and equipment

If a customer, repair or component changes while you have it open, reopen the record and review the current values before saving or deleting it.

Click a repair, customer or component to open its details. The list stays visible alongside the details when space allows. Close the panel or press Esc to return. Repair and component editors open in their own windows.

**Colunas** hides optional columns or restores the table. Click a heading to sort. The arrow shows the direction. The database remembers sort order and column choices for each list, plus repair payment and date filters. Stock always starts with **Todo o stock** when the application opens. Free-text searches are temporary. Use × to clear search, filters and sorting.

Enter a serial number or IMEI in **Nova reparação** and choose **Ver histórico**, or use **Histórico do equipamento** on a saved repair. Try `EXEMPLO-000` in the demo. Matching ignores surrounding spaces and ASCII letter case, and keeps leading zeros. Check the customer and device before proceeding. Repeated identifiers are grouped without changing ownership.

## Stock and reports

- Search **Stock** by code, name, family, supplier, reference or location. Searches ignore case and accents and allow common spacing and hyphen variations in references. Exact codes and names appear first in the default order. With a stock filter active, select **Pesquisar em todo o stock** to keep the search text and include all balances. Keyboard-style barcode scanners can send a code followed by Enter. Use **Entrada** for deliveries. **Inventário** shows quantities and recorded stock movements. Select **Esgotado** to see only components with zero units.
- In **Família**, type the first letters to see existing families. Click a suggestion or use the arrow keys and Enter. Escape hides the list. You can also type a new family and save the component.
- **Localização** is an optional physical storage reference such as a shelf or drawer.
- Stock uses the current quantity. New databases omit the retired minimum field. Older installations keep any stored thresholds for compatibility. The application ignores them.
- To retire a component used in a repair, set its quantity to zero. Deleting a linked component would prevent stock returns. For modern repairs, changing a code keeps the movement history together and preserves the original reference on saved PDFs. A legacy repair linked directly by code blocks renaming.
- Unit prices can have fractions of a cent. The application rounds line amounts to cents after multiplying by the quantity.
- Editing a component preserves the sale price until you change it or select **Aplicar margem ao preço**. Use **Stock → Margem** for the suggested margin on new items. Repricing existing items requires confirmation. Items without a positive purchase cost keep their prices. Reopen a record if another edit changed it.
- Receipts exclude VAT. Older paid repairs without a payment date use their creation date. Estimated margin deducts component costs only. Reports compare the elapsed period with the corresponding previous period, capped at its last available day. Switch between individual intervals and cumulative totals.
- Use Excel for data exchange. Keep a verified SQLite backup before importing changes.

## Excel exchange

Use **Cópias de segurança → Exportar Excel** to create a private `.xlsx` workbook. It contains customer contact details, purchase costs and internal notes. Share the repair PDF with customers. Export reads a consistent snapshot and replaces the selected workbook only after writing the new file.

| Sheet | Matching rule | Import action |
| --- | --- | --- |
| Clientes | Phone number, with cross-checks against ID and tax number | **Clientes → Importar Excel** |
| Stock | Exact component code | **Stock → Importar Excel** |
| Reparacoes | Repair ID, customer phone and component codes | **Reparações → Importar histórico** |

### Before confirming

1. Start with a recent export. Keep the header row. Store codes, phone numbers, references and tax numbers as text to preserve leading zeros. Excel cannot recover digits already lost in numeric cells. Supply values instead of formulas. Keep only the rows you want to import. Filters and hidden rows do not exclude records.
2. Select the matching file. A single-sheet customer or stock workbook can use another sheet name if it has the required columns. Multi-sheet files must identify the target sheet. Review **Novos registos**, **A atualizar**, **Sem alterações**, **Duplicados** and **Erros**. Correct flagged rows and select the file again. No changes are made during review.
3. **Confirmar importação** applies the reviewed values, even if the workbook has since changed. Cancel and reopen it to pick up edits. Conflicts, duplicates, failed backups or database changes since review block the operation. Each confirmed sheet is its own transaction. A write failure rolls back the entire sheet, including stock movements.
4. Check the results and the backup path. A verified local SQLite copy is created immediately before each batch that changes data. Keep a separate full backup with attachments for disaster recovery.

### Customer and stock rules

- Supply **Nome** and **Telemóvel** for each customer. Resolve ID, phone or NIF conflicts in the customer record first. An ID alone never authorizes an overwrite.
- In **Stock**, column B is **Código** and column C is **Designação**. The first two columns stay visible as you scroll. Column widths follow the longest displayed content up to the Excel limit. Numeric values are centered.
- To add a component, append a row with an empty **ID**. SQLite assigns the ID on confirmation. Supply **Código** and **Designação** for each component. Leave the existing code unchanged when correcting a balance. A different code identifies a different component. Select **Stock → Importar Excel** and check the new and changed rows before confirming.
- **Quantidade** is the final balance, not a delivery. Use **Entrada** for additional units. Quantities must be non-negative whole numbers. The importer ignores the former **Stock mínimo** column in older files and leaves stored thresholds untouched.
- A new component defaults to zero units when the quantity is blank. Blank optional fields leave existing values unchanged. Explicit zero is a value. Prices accept a decimal comma or point without thousands separators. New components need a sale or purchase price. If only a purchase price is supplied, the app uses the configured default margin.

Row colors are for your own notes. Import reads values regardless of fill color, including red, green and hidden rows. To skip a row, remove it from a working copy before importing. Keep the colored workbook separately because a fresh export uses the standard formatting.

### Transferring repair history

Only use a complete, unedited export with original pricing. Import customers first, then closing stock, then history into an installation without repairs. The importer resolves customer and component links against the destination IDs, checks quantities, validates costs and VAT, and preserves payment dates. Closing stock already includes historical consumption, so it is never deducted twice. Existing repairs can be checked for an exact match but cannot be overwritten or extended through Excel.

The 1.2.3 layout supports customer and stock exchange. Its repair sheet lacks the information required for a reliable transfer. Incomplete historical pricing, missing references or mismatched balances also block the batch. Use a SQLite backup to restore a complete installation, including settings and the original movement ledger. Restore attachments separately.

## Backups and recovery

**Cópias de segurança → Cópia com anexos** creates a consistent SQLite copy and includes existing component files, datasheets and repair attachments. Copy the complete backup folder to another disk. The database contains unencrypted customer information. Restrict access to all copies.

### Automatic copies

Automatic backups contain the database only. By default, the app creates a local copy in `backups/automaticas/` every four hours while open and on exit. The default limits are 30 copies and 512 MiB. Rotation runs after verification and retains the newest copy even if it exceeds the limit. Manual backups and older copies outside the managed directory remain untouched. History sizes exclude attachments.

Use **Segunda localização → Escolher pasta** to select a private folder on another disk or in a synced directory. Confirm to copy immediately and after future automatic backups. The app verifies the local SQLite copy. Check cloud sync separately. **Simular pasta** uses temporary storage in demo mode.

The destination setting lives in `backups/destino.txt`. Each selection creates its own subfolder. Rotation applies separately at each active location. Changing or disabling the destination leaves older directories unmanaged. If a disk is missing, the local copy remains available. Reconnect it and select **Criar automática agora**.

### Restore

1. Preserve the current installation and identify any work created since the backup.
2. Choose **Restaurar** from history or **Restaurar ficheiro…** for another location. Check the file and record counts. The app validates the database and makes a full backup before replacement.
3. Confirm to replace the database and restart. Changes after the selected backup will no longer appear. With the app closed, restore matching attachments separately from the full backup.
4. Check customer and repair counts, recent payments, stock quantities, attachments and a reprinted repair sheet.

## Upgrading an existing installation

1. Finish edits and make a full backup. Close all instances before making a manual folder copy. Save the original installation on a separate disk, including the executable, `database/`, `backups/` and user assets. Keep `indutechpro.db` with its `-wal` and `-shm` sidecars when present.
2. For a first migration, rehearse on an isolated copy. The app backs up older schemas before adding missing notes or invoice fields. If prompted to create a blank database, cancel and check the installation path.
3. For a signed update, use **Atualizações** and follow the download and installation prompts. For a manual upgrade, close the app and replace only the executable with a verified build. Keep the name `Indutechpro.exe`.
4. Check customers, quantities, recent repairs, an older PDF and attachments. If startup fails, preserve the current files and recover from the last compatible installation. Reconcile any newer work before restoring older data.

Keep the installation, backups and attachments out of cleanup scripts. Python caches, `.DS_Store` and obsolete PyInstaller `build/` reports can be regenerated.
