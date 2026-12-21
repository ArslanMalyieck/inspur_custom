# inspur_custom

Consolidated Inspur ERPNext v14 customizations, extracted from the restored `erp.inspur.com` database and app backup, designed to run against **stock upstream apps**.

## Install order (stock upstream apps)

Remove/retire `zatca_vat_report` first, then install after the original apps:

```bash
bench get-app https://github.com/ArslanMalyieck/inspur_custom.git
bench --site <site> install-app erpnext
bench --site <site> install-app payments
bench --site <site> install-app ecommerce_integrations
bench --site <site> install-app hrms
bench --site <site> install-app employee_self_service
bench --site <site> install-app ksa_compliance
bench --site <site> install-app inspur_custom
bench --site <site> migrate
```

(Only install the apps your target site actually needs; install `inspur_custom` after them.)

## What this app contains

- Custom Fields (23 fixtures: 15 Inspur fields including Branch ZATCA fields and workflow states + 8 `zatca_vat_report` Journal Entry fields)
- 15 additional fields that Inspur had embedded directly in ERPNext DocType JSON (`cr_number`, `amount_in_words_arabic`, `project_name`, `customer_cr`, `company_cr`, `po_number`, `reference_invoice`, etc.) — created by `sync_embedded_custom_fields()`
- Property Setters (32 fixtures + 16 source-level property overrides for Purchase Invoice, Sales Invoice, Expense Claim and Payroll Entry) — applied by `sync_source_property_setters()`
- Client Scripts: `Custom Zatca Status`, `Customer`, `Sales Invoice`
- Print Formats: 3 Inspur formats + 4 modified KSA ZATCA Phase 1/2 formats
- Workflows: Employee Advance and Expense Claim (+ custom states/roles)
- Custom DocPerm overrides for 17 doctypes (synced by `sync_custom_docperms()`)
- Roles, Terms and Conditions (`Alinma Bank`), Email Template, Custom HTML Block, Translation
- Reports:
  - 4 Script Reports migrated from `zatca_vat_report`
  - 3 extra ERPNext reports from Inspur's modified ERPNext source: `Customer Statement Of Account`, `Supplier Statement Of Account`, `Saudi Vat`
  - Modified `Profit and Loss Statement` code
  - Report Builder report `供应商发票`
- KSA Compliance source overrides without editing KSA app source:
  - `inspur_custom/templates/e_invoice.xml` (Inspur's modified ZATCA XML template) used by the Sales Invoice Additional Fields controller
  - `download_xml` attaches XML as a private File to the Sales Invoice (override via `override_whitelisted_methods`)
  - `before_cancel` of Sales Invoice Additional Fields allowed (override via `override_doctype_class`)
  - `generate_xml` API and `create_sales_invoice_additional_fields_doctype_khayam` compatibility wrappers

All standard app files remain stock; `inspur_custom` carries the customizations.

## Verification

Verified against upstream tags: ERPNext `v14.74.0`, HRMS `v14.30.1`, KSA Compliance `0.35.0`, ecommerce_integrations `v1.20.1`, Frappe `v14.81.3`. A fresh site with upstream originals + `inspur_custom` installed and migrated twice with no errors; see `docs/customization_audit.md` in the handoff folder for the full audit.

## Notes

- Files backup (`files.tar` / `private-files.tar`) is separate; custom print formats reference `/files/inspur_logo_without_background.png`.
- Review permission overrides (GL Entry create/delete permissions, Item role permissions, Attendance/Department permission reductions) with Finance/Admin before production rollout.
- Minor UI/onboarding-only differences from upstream source (e.g. Expense Claim list indicator JS and onboarding step text) were not moved; they do not affect accounting data or report execution.
