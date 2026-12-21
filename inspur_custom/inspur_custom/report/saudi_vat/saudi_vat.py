import frappe
from frappe import _

def execute(filters=None):
    columns = get_columns()
    data = get_data(filters)
    return columns, data

def get_columns():
    return [
        {"label": _("VAT Rate"), "fieldname": "vat_rate", "fieldtype": "Data", "width": 150},
        {"label": _("Transaction Type"), "fieldname": "transaction_type", "fieldtype": "Data", "width": 150},
        {"label": _("Account"), "fieldname": "account", "fieldtype": "Data", "width": 200},
        {"label": _("Total Amount"), "fieldname": "total_amount", "fieldtype": "Currency", "width": 150},
        {"label": _("VAT Amount"), "fieldname": "vat_amount", "fieldtype": "Currency", "width": 150},
        {"label": _("After VAT Amount"), "fieldname": "after_vat_amount", "fieldtype": "Currency", "width": 150},
    ]

def get_data(filters):
    vat_accounts = filters.get("account")
    from_date = filters.get("from_date")
    to_date = filters.get("to_date")
    company = filters.get("company")

    if not vat_accounts or not from_date or not to_date or not company:
        frappe.throw(_("Please select Company, VAT Accounts, From Date, and To Date."))

    data = []

    sales = group_and_summarize_data(
        get_vat_from_sales_invoices(vat_accounts, from_date, to_date, company),
        "Sales"
    )
    sales_returns = group_and_summarize_data(
        get_vat_from_sales_returns(vat_accounts, from_date, to_date, company),
        "Sales Returns"
    )
    purchases = group_and_summarize_data(
        get_vat_from_purchase_invoices(vat_accounts, from_date, to_date, company),
        "Purchases"
    )
    expense_claims = group_and_summarize_data(
        get_vat_from_expense_claims(vat_accounts, from_date, to_date, company),
        "Expense Claims"
    )
    purchase_returns = group_and_summarize_data(
        get_vat_from_purchase_returns(vat_accounts, from_date, to_date, company),
        "Purchase Returns"
    )
    jvs = group_and_summarize_data(
        get_vat_from_jv(vat_accounts, from_date, to_date, company),
        "Journal Vouchers"
    )

    # Append grouped sections to report
    def append_section(title, section_data):
        if section_data:
            data.append({"transaction_type": f"--- {title} ---"})
            data.extend(section_data)
            data.append(get_totals_row(section_data, label=f"Total {title}"))

    append_section("Sales", sales)
    append_section("Sales Returns", sales_returns)

    # Net Sales row
    net_sales_vat = sum(d["vat_amount"] for d in sales) + sum(d["vat_amount"] for d in sales_returns)
    data.append({
        "vat_rate": "",
        "transaction_type": "Net Sales",
        "account": "",
        "total_amount": None,
        "vat_amount": net_sales_vat,
        "after_vat_amount": None,
    })

    append_section("Purchases", purchases)
    append_section("Purchase Returns", purchase_returns)
    append_section("Expense Claims", expense_claims)
    append_section("Journal Vouchers", jvs)

    # Net Payable
    net_input_vat = sum(d["vat_amount"] for d in purchases + purchase_returns + expense_claims + jvs)
    net_payable = net_sales_vat - net_input_vat
    data.append({
        "vat_rate": "",
        "transaction_type": "Net VAT Payable",
        "account": "",
        "total_amount": None,
        "vat_amount": net_payable,
        "after_vat_amount": None
    })

    return data

def group_and_summarize_data(data, section_type):
    grouped = {}
    for entry in data:
        key = (entry["vat_rate"], entry["account"])
        if key not in grouped:
            grouped[key] = {
                "transaction_type": section_type,
                "vat_rate": entry["vat_rate"],
                "account": entry["account"],
                "total_amount": 0,
                "vat_amount": 0,
                "after_vat_amount": 0,
            }
        grouped[key]["total_amount"] += entry["total_amount"]
        grouped[key]["vat_amount"] += entry["vat_amount"]
        grouped[key]["after_vat_amount"] += entry["after_vat_amount"]

    summarized_data = list(grouped.values())
    summarized_data.sort(key=lambda x: (x["vat_rate"], x["account"]))
    return summarized_data

def get_totals_row(data, label="Total"):
    return {
        "vat_rate": "",
        "transaction_type": label,
        "account": "",
        "total_amount": sum(d["total_amount"] for d in data),
        "vat_amount": sum(d["vat_amount"] for d in data),
        "after_vat_amount": sum(d["after_vat_amount"] for d in data),
    }

# Data fetch functions
def get_vat_from_sales_invoices(vat_accounts, from_date, to_date, company):
    invoices = frappe.db.sql("""
        SELECT SUM(s.net_total) AS total_amount, SUM(st.tax_amount) AS vat_amount,SUM(s.grand_total) AS after_vat_amount, st.account_head
        FROM `tabSales Invoice` s
        LEFT JOIN `tabSales Taxes and Charges` st ON st.parent = s.name
        WHERE st.account_head IN %(vat_accounts)s
        AND s.posting_date BETWEEN %(from_date)s AND %(to_date)s
        AND s.docstatus = 1 AND s.is_return = 0 AND s.company = %(company)s
        GROUP BY st.account_head
    """, {"vat_accounts": vat_accounts, "from_date": from_date, "to_date": to_date, "company": company}, as_dict=True)
    return format_vat_data(invoices)

def get_vat_from_sales_returns(vat_accounts, from_date, to_date, company):
    returns = frappe.db.sql("""
        SELECT SUM(s.net_total) AS total_amount, SUM(st.tax_amount) AS vat_amount,SUM(s.grand_total) AS after_vat_amount, st.account_head
        FROM `tabSales Invoice` s
        LEFT JOIN `tabSales Taxes and Charges` st ON st.parent = s.name
        WHERE st.account_head IN %(vat_accounts)s
        AND s.posting_date BETWEEN %(from_date)s AND %(to_date)s
        AND s.docstatus = 1 AND s.is_return = 1 AND s.company = %(company)s
        GROUP BY st.account_head
    """, {"vat_accounts": vat_accounts, "from_date": from_date, "to_date": to_date, "company": company}, as_dict=True)
    return format_vat_data(returns)

def get_vat_from_purchase_invoices(vat_accounts, from_date, to_date, company):
    invoices = frappe.db.sql("""
        SELECT SUM(p.net_total) AS total_amount, SUM(pt.tax_amount) AS vat_amount,SUM(p.grand_total) AS after_vat_amount, pt.account_head
        FROM `tabPurchase Invoice` p
        LEFT JOIN `tabPurchase Taxes and Charges` pt ON pt.parent = p.name
        WHERE pt.account_head IN %(vat_accounts)s
        AND p.posting_date BETWEEN %(from_date)s AND %(to_date)s
        AND p.docstatus = 1 AND p.is_return = 0 AND p.company = %(company)s
        GROUP BY pt.account_head
    """, {"vat_accounts": vat_accounts, "from_date": from_date, "to_date": to_date, "company": company}, as_dict=True)
    return format_vat_data(invoices)

def get_vat_from_purchase_returns(vat_accounts, from_date, to_date, company):
    returns = frappe.db.sql("""
        SELECT SUM(p.net_total) AS total_amount, SUM(pt.tax_amount) AS vat_amount,SUM(p.grand_total) AS after_vat_amount, pt.account_head
        FROM `tabPurchase Invoice` p
        LEFT JOIN `tabPurchase Taxes and Charges` pt ON pt.parent = p.name
        WHERE pt.account_head IN %(vat_accounts)s
        AND p.posting_date BETWEEN %(from_date)s AND %(to_date)s
        AND p.docstatus = 1 AND p.is_return = 1 AND p.company = %(company)s
        GROUP BY pt.account_head
    """, {"vat_accounts": vat_accounts, "from_date": from_date, "to_date": to_date, "company": company}, as_dict=True)
    return format_vat_data(returns)

def get_vat_from_expense_claims(vat_accounts, from_date, to_date, company):
    claims = frappe.db.sql("""
        SELECT SUM(e.total_sanctioned_amount) AS total_amount, SUM(et.tax_amount) AS vat_amount, et.account_head
        FROM `tabExpense Claim` e
        LEFT JOIN `tabExpense Taxes and Charges` et ON et.parent = e.name
        WHERE et.account_head IN %(vat_accounts)s
        AND e.posting_date BETWEEN %(from_date)s AND %(to_date)s
        AND e.docstatus = 1 AND e.company = %(company)s
        GROUP BY et.account_head
    """, {"vat_accounts": vat_accounts, "from_date": from_date, "to_date": to_date, "company": company}, as_dict=True)
    return format_vat_data(claims)

def get_vat_from_jv(vat_accounts, from_date, to_date, company):
    jvs = frappe.db.sql("""
        SELECT account AS account_head, SUM(debit - credit) AS vat_amount
        FROM `tabGL Entry`
        WHERE account IN %(vat_accounts)s
        AND posting_date BETWEEN %(from_date)s AND %(to_date)s
        AND company = %(company)s AND voucher_type = 'Journal Entry'
        GROUP BY account
    """, {"vat_accounts": vat_accounts, "from_date": from_date, "to_date": to_date, "company": company}, as_dict=True)
    for jv in jvs:
        jv["total_amount"] = 0
    return format_vat_data(jvs)

def format_vat_data(entries):
    formatted = []
    for entry in entries:
        vat_rate = get_vat_rate_from_account(entry["account_head"])
        formatted.append({
            "vat_rate": vat_rate,
            "account": entry["account_head"],
            "total_amount": entry.get("total_amount", 0),
            "vat_amount": entry.get("vat_amount", 0),
             "after_vat_amount": entry.get("after_vat_amount", 0),
        })
    return formatted

def get_vat_rate_from_account(account):
    if not account:
        return "Unknown"
    account = account.upper()
    if "VAT" in account:
        return account.split("VAT")[-1].strip(" :-")
    return "Unknown"
