# ARGOS and Athena exchange for Hermes @VERSION@

Use UTF-8 CSV, comma separator, double quotes, header names exactly as in schemas/columns.json. Column order is free. Extra columns are ignored. Preserve SAP and IDs as text. Samples are synthetic. For each prefix use one or more files named 0N_label.csv. Empty SI, LUM or INS tables still require headers. Provide inventory and at least one source of demand.

The outer ZIP contains manifest.json (schemas/argos.json), data/01_program.csv through data/05_inv.csv and optionally tools/Hermes_Portable_@VERSION@.zip. The tools archive is inert. Its trust must be checked separately. Input limit 128 MiB compressed and expanded, 256 entries, 250000 records per table, 8192 characters per field. No links, encryption or arbitrary paths. Use a flat CSV folder without a manifest for exploration, or a folder with manifest.json and data/ for traceability. A missing cutoff prevents trusted preview. Include source, ISO cutoff, warnings, missing and files mapping each data/ path to the lowercase SHA-256 of the exact bytes. Nonempty missing blocks processing. Supply contracts as a map of additional vessel names to contract strings.

1. ID_REG is unique. MES_PROGRAMA uses YYYY-MM or YYYY-MM-DD. The earliest active date owns a shared PTE_FOLIO. Exclude closed, cancelled and off-program activities. Different vessels cannot share an active key.
2. _SI links requests to _FOLIO_N. Resolve conflicts before simulation.
3. LUM links by folio or the engine taxonomy fallback. MES HIMS uses three Spanish uppercase month letters and two year digits. Include status, purchase order and PARTIDA.
4. Provide a single active revision per contract, folio, document and DATA_PARTIDA. Demand groups by folio, SAP or description, and unit. Quantities are positive, decimal point, optional thousands commas, at most six decimals. No fractional pieces. Resolve duplicates upstream.
5. Inventory key is SAP, warehouse, PEP and lot within one snapshot. Aggregate legitimate splits upstream. Available stock and value are nonnegative. No conversion between incompatible units.

## Outputs

schemas/athena.json defines result.json. sources maps table and logical row to original file and record number, starting at 2. demand.refs and lum refer to logical rows. item_id is the SHA-256 of the UTF-8 JSON array of key, SAP (or description) and normalized unit, separated by comma and space. Use activity_ids and item_id across exports. R and L numbers are run-local. Preserve cutoff, run_id and hashes. No credentials or input paths should contain secrets.

simulate applies LUM received, orders, protected reserves, whole feasible lists and residual demand, prioritizing SOBR, DISP and PROY. Alternative codes use residual stock only. full includes simulated reassignments, left excludes engineering proposals, alt is pending, remaining is base stock and scenario_remaining includes proposed substitutes. Near means one incomplete line. Technical blocks take precedence over SAP identity. confirmed stays empty. Review drafts never change allocations.

reconcile compares all raw INS rows to all inventory descriptions in input order using the desktop service. It ignores planning, LUM and warehouse eligibility. Its results are independent technical calculations and must never be added to simulation. search uses the same inventory service. validate checks structure, not allocation feasibility.

## Drive example

Copy examples/argos.js from the built ZIP into a separate Apps Script V8 project bound to a test spreadsheet. Supply approved Drive IDs for the tool, five CSVs and destination folder. Run buildArgos(toolId, trustedSha, csvIds, cutoff, contracts, folderId). It creates one export ZIP and returns fileId and manifest. Preserve that exact manifest privately. After local simulation pass the Drive ID of result.json and the original manifest to importHermesPreview(resultId, manifest). It displays a sample and returns the preview rows. Only the export writes a file. No SAP or sheet updates. Respect Apps Script memory and time quotas. Hashes check consistency, not authenticity. Validate provenance and permissions before using any import.
