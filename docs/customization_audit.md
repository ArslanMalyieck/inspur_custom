# Inspur ERPNext v14 - Customization Audit & `inspur_custom` Handoff

## Inputs

- Apps zip: `/home/arslan/inspur_v14_input/erp_inspur_all_apps.zip` (8 apps, extracted to `/home/arslan/inspur_v14_extracted/apps`)
- Database backup: `/home/arslan/inspur_v14_input/20261221_020851-erp_inspur_com-database.sql.gz` (Frappe 14.81.3 / MariaDB 10.6.22; restored on local MariaDB 10.11.14)
- No files backup (`files.tar` / `private-files.tar`) was supplied.

## Local environment created

- New isolated bench: `/home/arslan/frappe-bench-inspur-v14` (Python 3.10.20, Frappe 14.81.3, ERPNext 14.74.0, HRMS 14.30.1, payments 0.0.1, ecommerce_integrations 1.20.1, employee_self_service 0.0.2, ksa_compliance 0.35.0, zatca_vat_report 0.0.1)
- Restored reference site: `erp.inspur.local` (database `inspur_v14`), Administrator password `InspurLocal#2026`
- Clean verification site: `inspur_clean.local` (database `inspur_clean_v14`), same original apps + a Saudi baseline company, then `zatca_vat_report` uninstalled and `inspur_custom` installed
- Existing local benches (`frappe-bench`, `frappe-bench-v14`, `frappe-bench-v15`, `frappe-bench-v16`) were not modified or used for this project
- Local DB admin credentials saved at `/home/arslan/.config/inspur/db.env` (local only, chmod 600)

## New app

- Source: `/home/arslan/frappe-bench-inspur-v14/apps/inspur_custom`
- Module: `Inspur Custom`
- Version: `0.0.1`
- Zip: `E:\inspur_v14_input\inspur_custom.zip`
- Git repo: not created/pushed yet

## Customizations moved into `inspur_custom`

| Type | Count | Notes |
|---|---:|---|
| Custom Field | 23 | 15 Inspur custom fields (Branch ZATCA fields + workflow_state on Employee Advance, Expense Claim, Sales Invoice) + 8 `zatca_vat_report` Journal Entry / Journal Entry Account fields |
| Property Setter | 32 | 29 Inspur extras + 3 modified `disable_rounded_total` defaults (Purchase Invoice, Sales Invoice, Sales Order) |
| Client Script | 3 | Sales Invoice list ZATCA status, Customer tax/VAT mandatory helper, Sales Invoice customer VAT validation |
| Print Format | 7 | 3 Inspur custom formats + 4 modified KSA ZATCA Phase 1/2 formats |
| Report (fixture) | 1 | Report Builder `供应商发票` (Purchase Invoice) |
| ZATCA VAT reports (standard reports in app) | 4 | `Sales VAT Report`, `Purchase VAT Report`, `Journal VAT Report`, `VAT Summary Report` — code copied from `zatca_vat_report` into `Inspur Custom` module |
| Workflow | 2 | Workflow For Employee Advance; Workflow For Expense Claim |
| Workflow State | 9 extra | Total 12 matching Inspur DB |
| Workflow Action Master | 1 extra | Send For Approval |
| Custom DocPerm | 17 doctypes / 93 rows | Exact custom permission overrides for Inspur-changed doctypes; applied by `inspur_custom.install.sync_custom_docperms` |
| Role | 2 | CEO; Expense Claim User |
| Terms and Conditions | 1 | Alinma Bank |
| Email Template | 1 | Dispatch Notification |
| Custom HTML Block | 1 | ZATCA Workspace - Feedback and Link Section |
| Translation | 1 | Sales Order -> Proforma Invoice |

Details of changed parent doctypes for Custom DocPerm: `Account`, `Attendance`, `Company`, `Cost Center`, `Department`, `Employee`, `Employee Advance`, `Expense Claim`, `Expense Claim Type`, `GL Entry`, `Item`, `Mode of Payment`, `Project`, `Salary Structure`, `Salary Structure Assignment`, `Sales Invoice Additional Fields`, `User`.

Notable permission observations to review: Inspur grants GL Entry create/delete/export/report permissions to Accounts Manager, Accounts User and Auditor; Item permissions were explicitly customized for several roles; Attendance/Department custom permissions are narrower than fresh app defaults. `inspur_custom` reproduces the current Inspur DB behavior exactly.

## ERPNext upstream report comparison (additional findings)

Compared Inspur ERPNext source against upstream exact tags: ERPNext `v14.74.0` (`8f02b88119e34cb28da1b89b223eee98d6ab5c75`), HRMS `v14.30.1` (`ac713453f3360f22e6f703f842eeb68b19fb41e6`), KSA Compliance `0.35.0` (`eff079c321c47c905cf5d8c072e1e11b72ee6f62`), ecommerce_integrations `v1.20.1` (`c12600d6521e3466022d57b37001fa3ad58fe525`).

- ERPNext Inspur source has **3 extra report folders** not present in upstream v14.74.0:
  - `Customer Statement Of Account`
  - `Supplier Statement Of Account`
  - `Saudi Vat`
- ERPNext Inspur source has **1 modified report script**:
  - `Profit and Loss Statement` (`profit_and_loss_statement.py`): `ignore_accumulated_values_for_fy=True` changed to `False`.
- HRMS, KSA Compliance and ecommerce_integrations report files matched upstream exactly (0 extra/modified files).
- All four ERPNext report folders are now copied into `inspur_custom/inspur_custom/report/` with `module = Inspur Custom`; report records are bound to `Inspur Custom` by `sync_report_module_overrides()` (`data/report_module_overrides.json`). Verified on `inspur_clean.local`: all four `execute` paths resolve to `inspur_custom...` modules.

`inspur_custom` report totals now: 8 standard Script Reports in `Inspur Custom` module (4 ZATCA VAT + Customer Statement + Supplier Statement + Saudi Vat + Profit and Loss Statement) + 1 Report Builder fixture (`供应商发票`).

## `zatca_vat_report` retirement

- `zatca_vat_report` has no Python hooks other than fixtures; it contains 8 custom fields and 4 script reports.
- The 8 custom fields and all 4 reports are preserved in `inspur_custom`; report JSON `module` is changed to `Inspur Custom`; report scripts are copied unchanged and import cleanly without `zatca_vat_report` installed.
- Verified on `inspur_clean.local`: `zatca_vat_report` uninstalled, `inspur_custom` installed, apps list has no `zatca_vat_report`, reports/fields exist under `Inspur Custom`.
- The 4 report module names on `erp.inspur.local` remain `Zatca Vat Report` only because the original app is still installed there; after uninstalling it they resolve to `Inspur Custom`.

## Excluded from `inspur_custom` (provided by original apps / standard setup)

- 42 `is_system_generated=1` ERPNext Saudi regional custom fields (e.g. `address_in_arabic`, `company_trn`, `ksa_einv_qr`, `is_zero_rated`, `is_exempt`) — created by original ERPNext Saudi country setup when a Saudi company exists.
- KSA Compliance app custom fields/property setters/reports/print formats that come from the original `ksa_compliance` app.
- Standard reports, dashboards, charts, number cards, workspaces, web forms, notifications, print styles, and standard DocTypes.
- No standard app source files were modified; the app contains only fixtures, install/migrate hooks, data config and copied VAT report scripts.

## Source-level customizations moved from original apps (reset verification)

After resetting local app sources to upstream originals, additional customizations were found in app source files and moved into `inspur_custom`:

- Frappe `v14.81.3` (`5c4ed22745bed6cbdb466c7147a569a38c91aa2e`): 0 source diffs.
- ERPNext `v14.74.0` (`8f02b88119e34cb28da1b89b223eee98d6ab5c75`):
  - 15 fields were embedded directly in ERPNext DocType JSON and are now created as Custom Fields via `data/embedded_custom_fields.json` + `sync_embedded_custom_fields()`:
    - Accounts Settings: `ignore_is_opening_check_for_reporting`
    - GL Entry: `posting_date_company_index`
    - Sales Invoice: `customer_cr`, `company_cr`, `project_name`, `po_number`, `reference_invoice`, `amount_in_words_arabic`
    - Customer: `cr_number`
    - Sales Order: `customer_cr`, `company_cr`, `po_number`, `project_name`, `amount_in_words_arabic`
    - Company: `cr_number`
  - 16 field property changes (required/default/depends_on/options/etc.) moved to `data/source_property_setters.json` + `sync_source_property_setters()`.
  - 3 extra reports + modified `Profit and Loss Statement` moved into `inspur_custom` reports.
  - `sales_invoice.js` only had commented-out lines; no runtime change.
  - `erpnext/accounts/uts.py` is an unused local-only file; no references found.
- HRMS `v14.30.1` (`ac713453f3360f22e6f703f842eeb68b19fb41e6`):
  - Expense Claim: `cost_center`/`project` required, `status` options/in_standard_filter; Payroll Entry: `account` allow_on_submit, `payment_account` ignore_user_permissions — moved to source property setters.
  - `expense_claim_list.js` was emptied by Inspur (list-view indicator only); not migrated (UI-only, no data/accounting impact).
  - Onboarding step text/metadata differences only; no runtime impact.
- KSA Compliance (`0.35.0`, `eff079c321c47c905cf5d8c072e1e11b72ee6f62`):
  - Modified `templates/e_invoice.xml` copied to `inspur_custom/templates/e_invoice.xml`; routed through `inspur_custom.ksa_overrides` via `override_doctype_class` and `override_whitelisted_methods`.
  - `download_xml` converted to attach private XML File to Sales Invoice; overridden via `override_whitelisted_methods`.
  - `before_cancel` on Sales Invoice Additional Fields allowed via `override_doctype_class` subclass.
  - `generate_xml` API and `create_sales_invoice_additional_fields_doctype_khayam` compatibility wrappers added.
  - KSA DocType permission change for System Manager is handled by custom DocPerm sync.
- ecommerce_integrations `v1.20.1` (`c12600d6521e3466022d57b37001fa3ad58fe525`): 0 source diffs.
- employee_self_service (`0.0.2`) and payments (`0.0.1`) are older standard releases; no reports/custom source changes identified; left at provided versions.

### Reset verification results

Local apps `erpnext`, `hrms`, `ksa_compliance`, `ecommerce_integrations` were replaced with upstream exact tags and confirmed byte-identical after reset (excluding build/generated dirs).

- `inspur_clean.local` (existing site reset in-place + `inspur_custom` migrate): migrate exit `0`, no Traceback/DB errors; effective DocType metadata, 15 embedded fields, source properties, custom DocPerms, workflows, reports, print formats and KSA override controller/template matched expectations.
- `inspur_reset.local` (fresh site with upstream originals + `inspur_custom`, installed in dependency-safe order): install exit `0`; `migrate` ran twice with exit `0` and no errors; `list-apps` includes all originals + `inspur_custom`; reports `221`; all 8 `Inspur Custom` Script Reports have callable `execute`; KSA controller override resolves to `InspurSalesInvoiceAdditionalFields`; Inspur XML template compiles; all override whitelisted methods registered.

## Verification

Compared `erp.inspur.local` (restored Inspur DB) against `inspur_clean.local` (original apps without `zatca_vat_report` + `inspur_custom` + Saudi baseline company):

```text
Custom Field:          141 vs 141 (0 non-system differences)
Property Setter:       147 vs 147 (0 differences)
Client Script:           3 vs 3   (0 differences)
Print Format:           33 vs 33  (0 differences)
Report:                221 vs 221 (only ZATCA report module name differs on the reference site because old app is still installed there)
Workflow:                2 vs 2
Workflow State:         12 vs 12
Workflow Action Master:  4 vs 4
Role:                   55 vs 55
Terms and Conditions:    1 vs 1
Email Template:          6 vs 6
Custom HTML Block:       1 vs 1
Translation:             1 vs 1
Custom DocPerm:        332 vs 332 (0 semantic differences after sync)
```

`bench --site inspur_clean.local list-apps`:

```text
frappe                 14.81.3 version-14
erpnext                14.74.0 UNVERSIONED
payments               0.0.1   UNVERSIONED
ecommerce_integrations 1.20.1  UNVERSIONED
hrms                   14.30.1 UNVERSIONED
employee_self_service  0.0.2   UNVERSIONED
ksa_compliance         0.35.0  UNVERSIONED
inspur_custom          0.0.1   UNVERSIONED
```

## Install on the server after resetting original apps

1. Keep all original apps (same versions); remove/uninstall `zatca_vat_report` first; do not uninstall until `inspur_custom` is ready (it is now ready).
2. Copy/zip-install `inspur_custom` into the bench and add `inspur_custom` to `sites/apps.txt`; run `bench --site <site> install-app inspur_custom` (fixtures import) and `bench --site <site> migrate` (runs permission sync again).
3. Keep original apps at their stock versions; `inspur_custom` handles all listed customizations itself.

## Caveats

- Files backup was not provided. Custom print formats reference `/files/inspur_logo_without_background.png`; restore files backup or upload the logo for correct print rendering. Other `/files` attachments are also absent.
- `Dispatch Notification` email template was present in Inspur DB and was preserved as a fixture though it also exists in standard ERPNext fixture history; harmless if original ERPNext creates it later.
- Review the risky-looking permission overrides (GL Entry create/delete, Item role permissions, Attendance/Department reductions) before production rollout; they match the current Inspur backup exactly.
- Local admin password noted above is for local disposable sites only; the provided database backup contains production users/data and must remain local/confidential.
