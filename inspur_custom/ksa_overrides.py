from __future__ import annotations

import json
from typing import cast

import frappe
from frappe import _, msgprint

from ksa_compliance import logger
from ksa_compliance.ksa_compliance.doctype.sales_invoice_additional_fields import (
	sales_invoice_additional_fields as ksa_siaf_module,
)
from ksa_compliance.ksa_compliance.doctype.sales_invoice_additional_fields.sales_invoice_additional_fields import (
	SalesInvoiceAdditionalFields as KSASalesInvoiceAdditionalFields,
)
from ksa_compliance.ksa_compliance.doctype.zatca_business_settings.zatca_business_settings import (
	ZATCABusinessSettings,
)
from ksa_compliance.ksa_compliance.doctype.zatca_egs.zatca_egs import ZATCAEGS
from ksa_compliance.ksa_compliance.doctype.zatca_precomputed_invoice.zatca_precomputed_invoice import (
	ZATCAPrecomputedInvoice,
)
from ksa_compliance.standard_doctypes.sales_invoice import (
	_should_enable_zatca_for_invoice,
	_submit_additional_fields,
)


def _render_invoice_template(context):
	return frappe.render_template(
		"inspur_custom/templates/e_invoice.xml", context=context, is_path=True
	)


@frappe.whitelist(allow_guest=True)
def generate_xml(input_data: dict = None):
	"""API-compatible override of ksa_compliance.generate_xml.generate_xml."""
	data = input_data or frappe.request.data
	if not isinstance(data, dict):
		data = json.loads(data)
	invoice_xml = _render_invoice_template(
		{
			"invoice": data.get("invoice"),
			"seller": data.get("seller"),
			"buyer": data.get("buyer"),
			"business_settings": data.get("business_settings"),
		}
	)
	return invoice_xml.replace("\n", "")


def generate_xml_file(data: dict):
	invoice_xml = _render_invoice_template(
		{
			"invoice": data.get("invoice"),
			"seller_details": data.get("seller_details"),
			"buyer_details": data.get("buyer_details"),
			"business_settings": data.get("business_settings"),
		}
	)
	return invoice_xml


@frappe.whitelist()
def download_xml(id: str):
	siaf = cast(
		KSASalesInvoiceAdditionalFields,
		frappe.get_doc("Sales Invoice Additional Fields", id),
	)
	xml_content = siaf.get_signed_xml()
	if not xml_content:
		frappe.throw(_("No XML content found to download."))
	file_name = siaf.name + ".xml"
	existing_file = frappe.db.exists(
		"File",
		{
			"file_name": file_name,
			"attached_to_doctype": "Sales Invoice",
			"attached_to_name": siaf.sales_invoice,
		},
	)
	if existing_file:
		frappe.msgprint(
			_("The XML file '{}' is already attached to the Sales Invoice.").format(file_name)
		)
	else:
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"attached_to_doctype": "Sales Invoice",
				"attached_to_name": siaf.sales_invoice,
				"is_private": 1,
				"content": xml_content,
			}
		)
		try:
			file_doc.insert()
			frappe.db.commit()
			frappe.msgprint(
				_("The XML file '{}' has been successfully attached to the Sales Invoice.").format(
					file_name
				)
			)
		except Exception as e:
			frappe.log_error(message=str(e), title="XML File Attachment Error")
			frappe.throw(_("An error occurred while attaching the XML file: {}").format(str(e)))
	frappe.response.filename = file_name
	frappe.response.filecontent = xml_content
	frappe.response.type = "download"
	frappe.response.display_content_as = "attachment"


@frappe.whitelist()
def create_sales_invoice_additional_fields_doctype_khayam(name, doctype):
	sales_invoice_doc = frappe.get_doc("Sales Invoice", name)
	if doctype == "Sales Invoice" and not _should_enable_zatca_for_invoice(name):
		logger.info(f"Skipping additional fields for {name} because it's before start date")
		return
	settings = ZATCABusinessSettings.for_invoice(name, doctype)
	if not settings:
		logger.info(f"Skipping additional fields for {name} because of missing ZATCA settings")
		return
	import ksa_compliance.standard_doctypes.sales_invoice as ksa_si

	if name in (getattr(ksa_si, "IGNORED_INVOICES", []) or []):
		logger.info(f"Skipping additional fields for {name} because it's in the ignore list")
		return
	if doctype == "Sales Invoice" and sales_invoice_doc.is_consolidated:
		logger.info(f"Skipping additional fields for {name} because it's consolidated")
		return
	si_additional_fields_doc = KSASalesInvoiceAdditionalFields.create_for_invoice(name, doctype)
	precomputed_invoice = ZATCAPrecomputedInvoice.for_invoice(name)
	is_live_sync = settings.is_live_sync
	if precomputed_invoice:
		logger.info(f"Using precomputed invoice {precomputed_invoice.name} for {name}")
		si_additional_fields_doc.use_precomputed_invoice(precomputed_invoice)
		egs_settings = ZATCAEGS.for_device(precomputed_invoice.device_id)
		if not egs_settings:
			logger.warning(f"Could not find EGS for device {precomputed_invoice.device_id}")
		else:
			is_live_sync = egs_settings.is_live_sync
	si_additional_fields_doc.insert()
	if is_live_sync:
		frappe.utils.background_jobs.enqueue(
			_submit_additional_fields,
			doc=si_additional_fields_doc,
			enqueue_after_commit=True,
		)


class InspurSalesInvoiceAdditionalFields(KSASalesInvoiceAdditionalFields):
	def before_cancel(self):
		# Inspur intentionally allows cancellation of Sales Invoice Additional Fields.
		return None

	def _prepare_for_zatca(self, settings):
		# KSA's controller imported generate_xml_file at module import time.
		# Temporarily route it to Inspur's modified XML template.
		original = getattr(ksa_siaf_module, "generate_xml_file", None)
		ksa_siaf_module.generate_xml_file = generate_xml_file
		try:
			return super()._prepare_for_zatca(settings)
		finally:
			if original is not None:
				ksa_siaf_module.generate_xml_file = original
