import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate

EPS = 0.005

# (max overdue days, label)
BUCKETS = [
    (0, _("Not Due")),
    (30, _("1-30")),
    (60, _("31-60")),
    (90, _("61-90")),
    (120, _("91-120")),
    (None, _("120+")),
]


def execute(filters=None):
    filters = frappe._dict(filters or {})
    validate_filters(filters)

    company_currency = frappe.get_cached_value("Company", filters.company, "default_currency")

    opening = get_opening_balances(filters)
    vouchers = get_vouchers(filters)
    names = list({v.voucher_no for v in vouchers})

    settled_map = get_settled_map(filters, names)
    due_map = get_due_map(filters)
    outstanding_rows = get_outstanding(filters, due_map)
    out_map = {(r.voucher_type, r.voucher_no, r.currency): r for r in outstanding_rows}
    meta = get_voucher_meta(vouchers)

    to_date = getdate(filters.to_date)
    currencies = sorted(set(opening) | {v.currency for v in vouchers}) or [company_currency]

    data = []
    balances = {}

    # ---- Opening rows
    for cur in currencies:
        balances[cur] = flt(opening.get(cur))
        data.append(
            {
                "posting_date": filters.from_date,
                "voucher_type": _("Opening Balance"),
                "currency": cur,
                "balance": balances[cur],
                "is_summary": 1,
            }
        )

    # ---- Transactions
    total_debit = total_credit = 0.0
    for v in vouchers:
        cur = v.currency
        debit, credit = flt(v.debit), flt(v.credit)
        balances[cur] = flt(balances.get(cur)) + debit - credit
        total_debit += debit
        total_credit += credit

        m = meta.get((v.voucher_type, v.voucher_no)) or {}
        voucher_type = v.voucher_type
        if v.voucher_type == "Sales Invoice" and m.get("is_return"):
            voucher_type = _("Credit Note")

        description = " / ".join(settled_map.get(v.voucher_no, []))
        if v.voucher_type == "Payment Entry" and m.get("reference_no"):
            ref = _("Ref: {0}").format(m["reference_no"])
            description = f"{description} ({ref})" if description else ref
        if not description and v.remarks and v.remarks != "No Remarks":
            description = v.remarks.strip()[:120]

        due_date = due_map.get((v.voucher_type, v.voucher_no))
        o = out_map.get((v.voucher_type, v.voucher_no, cur))
        outstanding = flt(o.outstanding) if o else None
        overdue_days = None
        if outstanding and outstanding > EPS and due_date and getdate(due_date) < to_date:
            overdue_days = date_diff(to_date, due_date)

        data.append(
            {
                "posting_date": v.posting_date,
                "voucher_type": voucher_type,
                "voucher_no": v.voucher_no,
                "doc_type": v.voucher_type,
                "description": description,
                "due_date": due_date,
                "currency": cur,
                "debit": debit,
                "credit": credit,
                "balance": balances[cur],
                "outstanding": outstanding,
                "overdue_days": overdue_days,
            }
        )

    # ---- Closing rows
    for cur in currencies:
        data.append(
            {
                "posting_date": filters.to_date,
                "voucher_type": _("Closing Balance"),
                "currency": cur,
                "debit": total_debit if len(currencies) == 1 else None,
                "credit": total_credit if len(currencies) == 1 else None,
                "balance": balances[cur],
                "is_summary": 1,
            }
        )

    chart, summary = get_chart_and_summary(
        outstanding_rows, to_date, currencies, company_currency, opening, balances, total_debit, total_credit
    )

    return get_columns(), data, None, chart, summary


# -------------------------------------------------------------------
# Validation
# -------------------------------------------------------------------
def validate_filters(filters):
    missing = [
        label
        for key, label in (
            ("company", _("Company")),
            ("customer", _("Customer")),
            ("from_date", _("From Date")),
            ("to_date", _("To Date")),
        )
        if not filters.get(key)
    ]
    if missing:
        frappe.throw(_("Please set filters: {0}").format(", ".join(missing)))

    if getdate(filters.from_date) > getdate(filters.to_date):
        frappe.throw(_("From Date cannot be after To Date"))


# -------------------------------------------------------------------
# Columns
# -------------------------------------------------------------------
def get_columns():
    return [
        {"label": _("Date / التاريخ"), "fieldname": "posting_date", "fieldtype": "Date", "width": 100},
        {"label": _("Type / النوع"), "fieldname": "voucher_type", "fieldtype": "Data", "width": 120},
        {
            "label": _("Invoice / رقم المستند"),
            "fieldname": "voucher_no",
            "fieldtype": "Dynamic Link",
            "options": "doc_type",
            "width": 170,
        },
        {"label": _("Description / البيان"), "fieldname": "description", "fieldtype": "Data", "width": 230},
        {"label": _("Due / الاستحقاق"), "fieldname": "due_date", "fieldtype": "Date", "width": 100},
        {"label": _("Currency / العملة"), "fieldname": "currency", "fieldtype": "Link", "options": "Currency", "width": 80},
        {"label": _("Debit / مدين"), "fieldname": "debit", "fieldtype": "Currency", "options": "currency", "width": 120},
        {"label": _("Credit / دائن"), "fieldname": "credit", "fieldtype": "Currency", "options": "currency", "width": 120},
        {"label": _("Balance / الرصيد"), "fieldname": "balance", "fieldtype": "Currency", "options": "currency", "width": 130},
        {
            "label": _("Outstanding / المتبقي"),
            "fieldname": "outstanding",
            "fieldtype": "Currency",
            "options": "currency",
            "width": 130,
        },
        {"label": _("Days Overdue / أيام التأخير"), "fieldname": "overdue_days", "fieldtype": "Int", "width": 100},
        {"label": _("Doc Type"), "fieldname": "doc_type", "fieldtype": "Data", "hidden": 1},
    ]


# -------------------------------------------------------------------
# Data
# -------------------------------------------------------------------
def get_opening_balances(filters):
    rows = frappe.db.sql(
        """
        SELECT account_currency AS currency,
               SUM(debit_in_account_currency - credit_in_account_currency) AS balance
        FROM `tabGL Entry`
        WHERE party_type = 'Customer'
            AND party = %(customer)s
            AND company = %(company)s
            AND posting_date < %(from_date)s
            AND is_cancelled = 0
        GROUP BY account_currency
        """,
        filters,
        as_dict=1,
    )
    return {r.currency: flt(r.balance) for r in rows}


def get_vouchers(filters):
    """One row per voucher (a payment settling many invoices is shown once)."""
    return frappe.db.sql(
        """
        SELECT posting_date, voucher_type, voucher_no,
               account_currency AS currency,
               SUM(debit_in_account_currency) AS debit,
               SUM(credit_in_account_currency) AS credit,
               MAX(remarks) AS remarks,
               MIN(creation) AS first_created
        FROM `tabGL Entry`
        WHERE party_type = 'Customer'
            AND party = %(customer)s
            AND company = %(company)s
            AND posting_date BETWEEN %(from_date)s AND %(to_date)s
            AND is_cancelled = 0
        GROUP BY posting_date, voucher_type, voucher_no, account_currency
        ORDER BY posting_date, first_created, voucher_no
        """,
        filters,
        as_dict=1,
    )


def get_settled_map(filters, names):
    """voucher_no -> list of documents it settled (from Payment Ledger)."""
    if not names:
        return {}

    rows = frappe.db.sql(
        """
        SELECT DISTINCT voucher_no, against_voucher_no
        FROM `tabPayment Ledger Entry`
        WHERE delinked = 0
            AND party_type = 'Customer'
            AND party = %(customer)s
            AND company = %(company)s
            AND voucher_no IN %(names)s
            AND against_voucher_no != voucher_no
        ORDER BY against_voucher_no
        """,
        {**filters, "names": tuple(names)},
        as_dict=1,
    )
    out = {}
    for r in rows:
        out.setdefault(r.voucher_no, []).append(r.against_voucher_no)
    return out


def get_due_map(filters):
    """(voucher_type, voucher_no) -> earliest due date of the invoice itself."""
    rows = frappe.db.sql(
        """
        SELECT voucher_type, voucher_no, MIN(due_date) AS due_date
        FROM `tabPayment Ledger Entry`
        WHERE delinked = 0
            AND party_type = 'Customer'
            AND party = %(customer)s
            AND company = %(company)s
            AND voucher_no = against_voucher_no
            AND due_date IS NOT NULL
        GROUP BY voucher_type, voucher_no
        """,
        filters,
        as_dict=1,
    )
    return {(r.voucher_type, r.voucher_no): r.due_date for r in rows}


def get_outstanding(filters, due_map):
    """Outstanding per document as of To Date (same source ERPNext uses for AR)."""
    rows = frappe.db.sql(
        """
        SELECT against_voucher_type AS voucher_type,
               against_voucher_no AS voucher_no,
               account_currency AS currency,
               SUM(amount_in_account_currency) AS outstanding,
               MIN(posting_date) AS posting_date
        FROM `tabPayment Ledger Entry`
        WHERE delinked = 0
            AND party_type = 'Customer'
            AND party = %(customer)s
            AND company = %(company)s
            AND posting_date <= %(to_date)s
        GROUP BY against_voucher_type, against_voucher_no, account_currency
        HAVING ABS(SUM(amount_in_account_currency)) > 0.005
        """,
        filters,
        as_dict=1,
    )
    for r in rows:
        r.due_date = due_map.get((r.voucher_type, r.voucher_no)) or r.posting_date
    return rows


def get_voucher_meta(vouchers):
    meta = {}
    si = [v.voucher_no for v in vouchers if v.voucher_type == "Sales Invoice"]
    if si:
        for d in frappe.get_all(
            "Sales Invoice", filters={"name": ("in", si)}, fields=["name", "is_return", "return_against"]
        ):
            meta[("Sales Invoice", d.name)] = d

    pe = [v.voucher_no for v in vouchers if v.voucher_type == "Payment Entry"]
    if pe:
        for d in frappe.get_all(
            "Payment Entry", filters={"name": ("in", pe)}, fields=["name", "reference_no", "mode_of_payment"]
        ):
            meta[("Payment Entry", d.name)] = d
    return meta


# -------------------------------------------------------------------
# Summary cards + Ageing chart
# -------------------------------------------------------------------
def get_chart_and_summary(outstanding_rows, to_date, currencies, company_currency, opening, balances, debit, credit):
    cur = currencies[0] if len(currencies) == 1 else company_currency

    bucket_values = [0.0] * len(BUCKETS)
    unallocated = 0.0
    overdue = 0.0

    for r in outstanding_rows:
        amt = flt(r.outstanding)
        if amt < 0:
            unallocated += amt
            continue

        days = date_diff(to_date, r.due_date) if r.due_date else 0
        if days > 0:
            overdue += amt

        for i, (limit, _label) in enumerate(BUCKETS):
            if limit is None or days <= limit:
                bucket_values[i] += amt
                break

    closing = sum(balances.values())
    opening_total = sum(opening.values())

    summary = [
        {"value": opening_total, "label": _("Opening Balance"), "datatype": "Currency", "currency": cur, "indicator": "Blue"},
        {"value": debit, "label": _("Total Invoiced"), "datatype": "Currency", "currency": cur, "indicator": "Blue"},
        {"value": credit, "label": _("Total Received / Credited"), "datatype": "Currency", "currency": cur, "indicator": "Green"},
        {
            "value": closing,
            "label": _("Closing Balance"),
            "datatype": "Currency",
            "currency": cur,
            "indicator": "Red" if closing > EPS else "Green",
        },
        {
            "value": overdue,
            "label": _("Overdue Amount"),
            "datatype": "Currency",
            "currency": cur,
            "indicator": "Red" if overdue > EPS else "Green",
        },
    ]
    if abs(unallocated) > EPS:
        summary.append(
            {
                "value": unallocated,
                "label": _("Unallocated Advances / Credits"),
                "datatype": "Currency",
                "currency": cur,
                "indicator": "Orange",
            }
        )

    chart = {
        "data": {
            "labels": [label for _limit, label in BUCKETS],
            "datasets": [{"name": _("Outstanding by Age (days overdue)"), "values": bucket_values}],
        },
        "type": "bar",
        "colors": ["#e24c4c"],
    }
    return chart, summary