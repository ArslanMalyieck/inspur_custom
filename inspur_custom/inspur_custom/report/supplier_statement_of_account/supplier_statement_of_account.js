// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt
/* eslint-disable */

frappe.query_reports["Supplier Statement Of Account"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "supplier",
			label: __("Supplier"),
			fieldtype: "Link",
			options: "Supplier",
			reqd: 1,
		},
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			default: frappe.datetime.year_start(),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "only_flagged",
			label: __("Show Only Flagged Vouchers (Audit)"),
			fieldtype: "Check",
			default: 0,
		},
	],

	formatter: function (value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);

		if (data && data.is_summary) {
			value = `<b>${value}</b>`;
		} else if (data && column.fieldname === "overdue_days" && data.overdue_days > 0) {
			value = `<span style="color: var(--red-500); font-weight: 600;">${value}</span>`;
		} else if (data && column.fieldname === "outstanding" && data.outstanding < 0) {
			value = `<span style="color: var(--green-600);">${value}</span>`;
		} else if (data && column.fieldname === "audit_flags" && data.audit_flags) {
			value = `<span style="color: var(--orange-600); font-weight: 600;">${value}</span>`;
		}
		return value;
	},

	onload: function (report) {
		report.page.set_title(__("Supplier Statement Of Account"));
	},
};