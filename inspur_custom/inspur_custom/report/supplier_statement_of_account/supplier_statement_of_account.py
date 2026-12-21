# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cstr, date_diff, escape_html, flt, getdate

EPS = 0.005

# Audit thresholds
LATE_BOOKING_DAYS = 30  # invoice booked > N days after supplier bill date
BACKDATED_DAYS = 30  # voucher created > N days after its posting date
HIGH_VALUE_FACTOR = 3  # invoice > N x average invoice of the period
SEVERE_OVERDUE_DAYS = 90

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
	dup_bills = get_duplicate_bills(filters)
	behaviour = get_payment_behaviour(filters)

	to_date = getdate(filters.to_date)
	currencies = sorted(set(opening) | {v.currency for v in vouchers}) or [company_currency]

	# average invoice value of the period -> outlier detection
	inv_values = [
		flt(v.credit)
		for v in vouchers
		if v.voucher_type == "Purchase Invoice"
		and not (meta.get((v.voucher_type, v.voucher_no)) or {}).get("is_return")
		and flt(v.credit) > 0
	]
	high_limit = (sum(inv_values) / len(inv_values)) * HIGH_VALUE_FACTOR if len(inv_values) >= 3 else 0

	data = []
	balances = {}
	findings = {}
	flagged_count = 0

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

	# ---- Transactions (payable is credit-normal: Balance = Credit - Debit)
	total_debit = total_credit = 0.0
	for v in vouchers:
		cur = v.currency
		debit, credit = flt(v.debit), flt(v.credit)
		balances[cur] = flt(balances.get(cur)) + credit - debit
		total_debit += debit
		total_credit += credit

		m = meta.get((v.voucher_type, v.voucher_no)) or {}
		voucher_type = v.voucher_type
		if v.voucher_type == "Purchase Invoice" and m.get("is_return"):
			voucher_type = _("Debit Note")

		description = " / ".join(settled_map.get(v.voucher_no, []))
		if v.voucher_type == "Payment Entry":
			extra = []
			if m.get("mode_of_payment"):
				extra.append(m["mode_of_payment"])
			if m.get("reference_no"):
				extra.append(_("Ref: {0}").format(m["reference_no"]))
			if extra:
				description = f"{description} ({', '.join(extra)})" if description else ", ".join(extra)
		elif v.voucher_type == "Journal Entry" and m.get("cheque_no"):
			ref = _("Cheque: {0}").format(m["cheque_no"])
			description = f"{description} ({ref})" if description else ref
		elif voucher_type == _("Debit Note") and m.get("return_against"):
			description = _("Against: {0}").format(m["return_against"])
		if not description and v.remarks and v.remarks != "No Remarks":
			description = v.remarks.strip()[:120]

		due_date = due_map.get((v.voucher_type, v.voucher_no))
		o = out_map.get((v.voucher_type, v.voucher_no, cur))
		outstanding = flt(o.outstanding) if o else None
		overdue_days = None
		if outstanding and outstanding > EPS and due_date and getdate(due_date) < to_date:
			overdue_days = date_diff(to_date, due_date)

		flags = get_flags(v, m, o, overdue_days, dup_bills, high_limit)
		for f in flags:
			findings.setdefault(f.split(" (")[0], []).append(v.voucher_no)
		if flags:
			flagged_count += 1
		if filters.only_flagged and not flags:
			continue

		data.append(
			{
				"posting_date": v.posting_date,
				"voucher_type": voucher_type,
				"voucher_no": v.voucher_no,
				"doc_type": v.voucher_type,
				"bill_no": m.get("bill_no"),
				"bill_date": m.get("bill_date"),
				"description": description,
				"due_date": due_date,
				"currency": cur,
				"debit": debit,
				"credit": credit,
				"balance": balances[cur],
				"outstanding": outstanding,
				"overdue_days": overdue_days,
				"audit_flags": " | ".join(flags),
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

	# ---- Ledger vs sub-ledger reconciliation (single currency only)
	ledger_diff = 0.0
	if len(currencies) == 1:
		ple_total = sum(flt(r.outstanding) for r in outstanding_rows if r.currency == currencies[0])
		ledger_diff = flt(balances[currencies[0]]) - ple_total

	chart, summary = get_chart_and_summary(
		outstanding_rows,
		to_date,
		currencies,
		company_currency,
		opening,
		balances,
		total_debit,
		total_credit,
		behaviour,
		flagged_count,
		ledger_diff,
	)

	message = get_audit_message(findings, ledger_diff, behaviour)
	return get_columns(), data, message, chart, summary


# -------------------------------------------------------------------
# Validation
# -------------------------------------------------------------------
def validate_filters(filters):
	missing = [
		label
		for key, label in (
			("company", _("Company")),
			("supplier", _("Supplier")),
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
			"label": _("Voucher / رقم المستند"),
			"fieldname": "voucher_no",
			"fieldtype": "Dynamic Link",
			"options": "doc_type",
			"width": 170,
		},
		{"label": _("Supplier Bill No / رقم فاتورة المورد"), "fieldname": "bill_no", "fieldtype": "Data", "width": 140},
		{"label": _("Bill Date / تاريخ الفاتورة"), "fieldname": "bill_date", "fieldtype": "Date", "width": 100},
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
		{"label": _("Audit Flags / ملاحظات التدقيق"), "fieldname": "audit_flags", "fieldtype": "Data", "width": 260},
		{"label": _("Doc Type"), "fieldname": "doc_type", "fieldtype": "Data", "hidden": 1},
	]


# -------------------------------------------------------------------
# Data  (Supplier ledger is credit-normal -> Credit - Debit = payable)
# -------------------------------------------------------------------
def get_opening_balances(filters):
	rows = frappe.db.sql(
		"""
		SELECT account_currency AS currency,
		       SUM(credit_in_account_currency - debit_in_account_currency) AS balance
		FROM `tabGL Entry`
		WHERE party_type = 'Supplier'
			AND party = %(supplier)s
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
		WHERE party_type = 'Supplier'
			AND party = %(supplier)s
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
			AND party_type = 'Supplier'
			AND party = %(supplier)s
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
			AND party_type = 'Supplier'
			AND party = %(supplier)s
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
	"""Outstanding per document as of To Date (same source ERPNext uses for AP)."""
	rows = frappe.db.sql(
		"""
		SELECT against_voucher_type AS voucher_type,
		       against_voucher_no AS voucher_no,
		       account_currency AS currency,
		       SUM(amount_in_account_currency) AS outstanding,
		       MIN(posting_date) AS posting_date
		FROM `tabPayment Ledger Entry`
		WHERE delinked = 0
			AND party_type = 'Supplier'
			AND party = %(supplier)s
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
	pi = [v.voucher_no for v in vouchers if v.voucher_type == "Purchase Invoice"]
	if pi:
		for d in frappe.get_all(
			"Purchase Invoice",
			filters={"name": ("in", pi)},
			fields=["name", "bill_no", "bill_date", "is_return", "return_against"],
		):
			meta[("Purchase Invoice", d.name)] = d

	pe = [v.voucher_no for v in vouchers if v.voucher_type == "Payment Entry"]
	if pe:
		for d in frappe.get_all(
			"Payment Entry",
			filters={"name": ("in", pe)},
			fields=["name", "reference_no", "reference_date", "mode_of_payment", "payment_type"],
		):
			meta[("Payment Entry", d.name)] = d

	je = [v.voucher_no for v in vouchers if v.voucher_type == "Journal Entry"]
	if je:
		for d in frappe.get_all(
			"Journal Entry", filters={"name": ("in", je)}, fields=["name", "is_opening", "cheque_no"]
		):
			meta[("Journal Entry", d.name)] = d
	return meta


# -------------------------------------------------------------------
# Audit logic
# -------------------------------------------------------------------
def get_duplicate_bills(filters):
	"""Supplier bill numbers used on more than one submitted Purchase Invoice (all time)."""
	rows = frappe.db.sql(
		"""
		SELECT UPPER(TRIM(bill_no)) AS bill_no, COUNT(*) AS cnt
		FROM `tabPurchase Invoice`
		WHERE docstatus = 1
			AND is_return = 0
			AND supplier = %(supplier)s
			AND company = %(company)s
			AND IFNULL(TRIM(bill_no), '') != ''
		GROUP BY UPPER(TRIM(bill_no))
		HAVING COUNT(*) > 1
		""",
		filters,
		as_dict=1,
	)
	return {r.bill_no for r in rows}


def get_flags(v, m, o, overdue_days, dup_bills, high_limit):
	flags = []
	vt = v.voucher_type
	posting = getdate(v.posting_date)
	created = getdate(v.first_created) if v.first_created else posting

	if vt == "Purchase Invoice":
		if not m.get("is_return"):
			bill_no = cstr(m.get("bill_no")).strip()
			if not bill_no:
				flags.append(_("No Supplier Bill No"))
			elif bill_no.upper() in dup_bills:
				flags.append(_("Duplicate Bill No"))

			if m.get("bill_date"):
				gap = date_diff(posting, m["bill_date"])
				if gap < 0:
					flags.append(_("Bill Date After Posting"))
				elif gap > LATE_BOOKING_DAYS:
					flags.append(_("Late Booking ({0}d)").format(gap))

			if high_limit and flt(v.credit) > high_limit:
				flags.append(_("High Value"))

	elif vt == "Journal Entry":
		flags.append(_("Opening Entry") if m.get("is_opening") == "Yes" else _("Manual JV"))

	elif vt == "Payment Entry":
		if m.get("payment_type") == "Receive":
			flags.append(_("Refund From Supplier"))

	if o and flt(o.outstanding) < -EPS:
		if vt == "Purchase Invoice":
			flags.append(_("Unallocated Debit Note"))
		else:
			flags.append(_("Unallocated Advance"))

	if overdue_days and overdue_days > SEVERE_OVERDUE_DAYS:
		flags.append(_("Overdue {0}+").format(SEVERE_OVERDUE_DAYS))

	back = date_diff(created, posting)
	if back > BACKDATED_DAYS:
		flags.append(_("Back-dated ({0}d)").format(back))

	return flags


def get_payment_behaviour(filters):
	"""How fast / how late we pay this supplier (payments made in the period)."""
	rows = frappe.db.sql(
		"""
		SELECT pay.voucher_no, pay.against_voucher_no,
		       pay.posting_date AS pay_date,
		       SUM(pay.amount_in_account_currency) AS amount,
		       inv.posting_date AS inv_date,
		       inv.due_date AS due_date
		FROM `tabPayment Ledger Entry` pay
		JOIN (
			SELECT voucher_no, MIN(posting_date) AS posting_date, MIN(due_date) AS due_date
			FROM `tabPayment Ledger Entry`
			WHERE delinked = 0
				AND party_type = 'Supplier'
				AND party = %(supplier)s
				AND company = %(company)s
				AND voucher_no = against_voucher_no
			GROUP BY voucher_no
		) inv ON inv.voucher_no = pay.against_voucher_no
		WHERE pay.delinked = 0
			AND pay.party_type = 'Supplier'
			AND pay.party = %(supplier)s
			AND pay.company = %(company)s
			AND pay.voucher_no != pay.against_voucher_no
			AND pay.voucher_type IN ('Payment Entry', 'Journal Entry')
			AND pay.posting_date BETWEEN %(from_date)s AND %(to_date)s
		GROUP BY pay.voucher_no, pay.against_voucher_no, pay.posting_date, inv.posting_date, inv.due_date
		HAVING SUM(pay.amount_in_account_currency) < -0.005
		""",
		filters,
		as_dict=1,
	)

	paid = days_weighted = late_amount = late_days_weighted = 0.0
	late_count = 0
	for r in rows:
		amt = abs(flt(r.amount))
		days = date_diff(r.pay_date, r.inv_date)
		paid += amt
		days_weighted += amt * days

		due = r.due_date or r.inv_date
		late_by = date_diff(r.pay_date, due)
		if late_by > 0:
			late_amount += amt
			late_days_weighted += amt * late_by
			late_count += 1

	return {
		"paid": paid,
		"avg_days_to_pay": (days_weighted / paid) if paid else None,
		"late_amount": late_amount,
		"late_pct": (late_amount / paid * 100) if paid else None,
		"avg_days_late": (late_days_weighted / late_amount) if late_amount else None,
		"late_count": late_count,
	}


def get_audit_message(findings, ledger_diff, behaviour):
	lines = []

	if abs(ledger_diff) > EPS:
		lines.append(
			"<li><b>{0}</b>: {1}</li>".format(
				_("GL vs Payment Ledger mismatch"),
				_("difference of {0} - check manual JVs on the payable account / missing party allocation").format(
					frappe.format_value(ledger_diff, {"fieldtype": "Float"})
				),
			)
		)

	for key, docs in findings.items():
		uniq = list(dict.fromkeys(docs))
		sample = ", ".join(escape_html(d) for d in uniq[:5])
		more = " ..." if len(uniq) > 5 else ""
		lines.append(f"<li><b>{escape_html(key)}</b> ({len(uniq)}): {sample}{more}</li>")

	if behaviour.get("late_count"):
		lines.append(
			"<li><b>{0}</b>: {1}</li>".format(
				_("Late payments"),
				_("{0} settlements paid after due date, on average {1} days late").format(
					behaviour["late_count"], round(behaviour["avg_days_late"] or 0)
				),
			)
		)

	if not lines:
		return None
	return "<div><b>{0}</b><ul style='margin-top:6px'>{1}</ul></div>".format(
		_("Audit Findings"), "".join(lines)
	)


# -------------------------------------------------------------------
# Summary cards + Ageing chart
# -------------------------------------------------------------------
def get_chart_and_summary(
	outstanding_rows,
	to_date,
	currencies,
	company_currency,
	opening,
	balances,
	debit,
	credit,
	behaviour,
	flagged_count,
	ledger_diff,
):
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
		{"value": credit, "label": _("Total Billed"), "datatype": "Currency", "currency": cur, "indicator": "Blue"},
		{"value": debit, "label": _("Total Paid / Debited"), "datatype": "Currency", "currency": cur, "indicator": "Green"},
		{
			"value": closing,
			"label": _("Closing Balance (Payable)"),
			"datatype": "Currency",
			"currency": cur,
			"indicator": "Orange" if closing > EPS else "Green",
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
				"label": _("Unallocated Advances / Debit Notes"),
				"datatype": "Currency",
				"currency": cur,
				"indicator": "Orange",
			}
		)

	if behaviour.get("avg_days_to_pay") is not None:
		summary.append(
			{
				"value": round(behaviour["avg_days_to_pay"], 1),
				"label": _("Avg Days To Pay"),
				"datatype": "Float",
				"indicator": "Blue",
			}
		)
		summary.append(
			{
				"value": round(behaviour["late_pct"], 1),
				"label": _("Paid After Due Date (%)"),
				"datatype": "Percent",
				"indicator": "Red" if behaviour["late_pct"] > 25 else "Green",
			}
		)

	summary.append(
		{
			"value": flagged_count,
			"label": _("Flagged Vouchers"),
			"datatype": "Int",
			"indicator": "Red" if flagged_count else "Green",
		}
	)

	if abs(ledger_diff) > EPS:
		summary.append(
			{
				"value": ledger_diff,
				"label": _("GL vs Sub-ledger Difference"),
				"datatype": "Currency",
				"currency": cur,
				"indicator": "Red",
			}
		)

	chart = {
		"data": {
			"labels": [label for _limit, label in BUCKETS],
			"datasets": [{"name": _("Payable by Age (days overdue)"), "values": bucket_values}],
		},
		"type": "bar",
		"colors": ["#e8833a"],
	}
	return chart, summary