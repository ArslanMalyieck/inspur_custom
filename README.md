# inspur_custom

Consolidated Inspur ERPNext v14 customizations, extracted from the restored `erp.inspur.com` database and app backup.

## Contents

- Custom Fields (Branch ZATCA fields, workflow states, ZATCA VAT report Journal Entry fields)
- Property Setters, Client Scripts, Print Formats (including modified KSA ZATCA formats)
- Workflows, Workflow States/Actions, Roles, Terms and Conditions, Email Templates
- Custom DocPerm overrides (applied by `inspur_custom.install.sync_custom_docperms`)
- Four VAT reports migrated from `zatca_vat_report`: Sales VAT, Purchase VAT, Journal VAT, VAT Summary
- Custom Report Builder report `供应商发票`

The separate `zatca_vat_report` app is no longer required after installing this app; its reports and fields are included here.

## Installation

Install after the original ERPNext v14 apps (`frappe`, `erpnext`, `hrms`, `employee_self_service`, `ecommerce_integrations`, `ksa_compliance`) and remove `zatca_vat_report` first:

```bash
bench get-app https://github.com/ArslanMalyieck/inspur_custom.git
bench --site <site> install-app inspur_custom
bench --site <site> migrate
```

`inspur_custom` fixtures import the database customizations. `after_install` and `after_migrate` synchronize the Inspur custom permission overrides.

## Notes

- Files backup (`files.tar` / `private-files.tar`) is separate; custom print formats reference `/files/inspur_logo_without_background.png`.
- Some permission overrides reproduce existing Inspur behavior (GL Entry create/delete permissions, Item role permissions, Attendance/Department permission reductions); review with Finance/Admin before production rollout.
