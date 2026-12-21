import json
import os

import frappe


def _data_path(filename):
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", filename)


def _load_json(filename):
    with open(_data_path(filename), encoding="utf-8") as f:
        return json.load(f)


def _ensure_roles(role_names):
    for role_name in role_names or []:
        if not role_name or frappe.db.exists("Role", role_name):
            continue
        frappe.get_doc({
            "doctype": "Role",
            "role_name": role_name,
            "desk_access": 1,
            "disabled": 0,
        }).insert(ignore_permissions=True)


def sync_custom_docperms():
    data = _load_json("custom_docperms.json")
    rows = data.get("rows") or []
    parents = data.get("parents") or sorted({r["parent"] for r in rows})
    _ensure_roles(sorted({r.get("role") for r in rows if r.get("role")}))
    rights = [
        "select", "read", "write", "create", "delete", "submit", "cancel", "amend",
        "report", "export", "import", "set_user_permissions", "share", "print", "email",
    ]
    for parent in parents:
        if not frappe.db.exists("DocType", parent):
            continue
        frappe.db.delete("Custom DocPerm", {"parent": parent})
        for row in rows:
            if row.get("parent") != parent:
                continue
            doc_data = {
                "doctype": "Custom DocPerm",
                "parent": parent,
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": row.get("role"),
                "permlevel": int(row.get("permlevel") or 0),
                "if_owner": int(row.get("if_owner") or 0),
            }
            for right in rights:
                doc_data[right] = 1 if row.get(right) else 0
            frappe.get_doc(doc_data).insert(ignore_permissions=True)
        frappe.clear_cache(doctype=parent)
    frappe.db.commit()


def after_install():
    sync_embedded_custom_fields()
    sync_source_property_setters()
    sync_custom_docperms()
    sync_report_module_overrides()


def after_migrate():
    sync_embedded_custom_fields()
    sync_source_property_setters()
    sync_custom_docperms()
    sync_report_module_overrides()


def sync_report_module_overrides():
    """Keep Inspur-overridden/added standard reports bound to this app's report files."""
    overrides = _load_json("report_module_overrides.json")
    for report_name, module in (overrides or {}).items():
        if not frappe.db.exists("Report", report_name):
            continue
        if frappe.db.get_value("Report", report_name, "module") != module:
            frappe.db.set_value("Report", report_name, "module", module)
    frappe.clear_cache(doctype="Report")
    frappe.db.commit()


def sync_embedded_custom_fields():
    """Create Custom Fields for fields that Inspur had embedded in ERPNext DocType JSON."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    data = _load_json("embedded_custom_fields.json")
    for doctype, fields in (data or {}).items():
        meta = frappe.get_meta(doctype)
        missing = []
        for df in fields:
            cf_name = f"{doctype}-{df.get('fieldname')}"
            if frappe.db.exists("Custom Field", cf_name):
                continue
            if meta.has_field(df.get("fieldname")):
                continue
            missing.append(df)
        if missing:
            create_custom_fields({doctype: missing}, ignore_validate=False)
            frappe.clear_cache(doctype=doctype)
    frappe.db.commit()


def _ensure_source_property_setter(row):
    existing = frappe.db.get_value(
        "Property Setter",
        {
            "doc_type": row["doc_type"],
            "field_name": row.get("field_name") or "",
            "property": row["property"],
            "property_type": row.get("property_type") or "Data",
        },
        "name",
    )
    if existing:
        if frappe.db.get_value("Property Setter", existing, "value") != row.get("value"):
            frappe.db.set_value("Property Setter", existing, "value", row.get("value") or "")
        return
    doc = frappe.get_doc(
        {
            "doctype": "Property Setter",
            "doctype_or_field": "DocField" if row.get("field_name") else "DocType",
            "doc_type": row["doc_type"],
            "field_name": row.get("field_name"),
            "property": row["property"],
            "property_type": row.get("property_type") or "Data",
            "value": row.get("value") or "",
        }
    )
    doc.insert(ignore_permissions=True)


def sync_source_property_setters():
    for row in _load_json("source_property_setters.json") or []:
        _ensure_source_property_setter(row)
    frappe.clear_cache()
    frappe.db.commit()
