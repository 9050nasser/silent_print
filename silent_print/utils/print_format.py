import frappe, base64
# from frappe.utils.pdf import get_pdf,cleanup
from frappe import _

@frappe.whitelist()
def print_silently(doctype, name, print_format, print_type):
	user = frappe.db.get_single_value("Silent Print Settings", "print_user")
	tab_id = frappe.db.get_single_value("Silent Print Settings", "tab_id")
	pdf = create_pdf(doctype, name, print_format)
	data = {"doctype": doctype, "name": name, "print_format": print_format, "print_type": pdf["print_type"], "tab_id": tab_id, "pdf": pdf["pdf_base64"]}
	frappe.log(data)
	frappe.publish_realtime("print-silently", data, user=user)

@frappe.whitelist()
def set_master_tab(tab_id):
	query = 'update tabSingles set value={} where doctype="Silent Print Settings" and field="tab_id";'.format(tab_id)
	frappe.db.sql(query)
	frappe.publish_realtime("update_master_tab", {"tab_id": tab_id})

@frappe.whitelist()
def create_pdf(doctype, name, silent_print_format, no_letterhead=0):
	html = frappe.get_print(doctype, name, silent_print_format, doc=None, no_letterhead=no_letterhead)
	if not frappe.db.exists("Silent Print Format", silent_print_format):
		return
	silent_print_format = frappe.get_doc("Silent Print Format", silent_print_format)
	options = get_pdf_options(silent_print_format)
	pdf = get_pdf(html, options=options)
	pdf_base64 = base64.b64encode(pdf)
	return {
		"pdf_base64": pdf_base64.decode(),
		"print_type": silent_print_format.default_print_type
	}

def get_pdf_options(silent_print_format):	
	options = {
		"page-size": silent_print_format.get("page_size") or "A4"
	}
	if silent_print_format.get("page_size") == "Custom":
		options = {
			"page-width": (f'{silent_print_format.get("custom_width")}mm'),
			"page-height": (f'{silent_print_format.get("custom_height")}mm'),
			"margin-right": "0mm",
			"margin-left": "0mm"
		}
	return options


from distutils.version import LooseVersion
import pdfkit
import six
import io
from bs4 import BeautifulSoup
from PyPDF2 import PdfFileReader, PdfFileWriter
from frappe.utils import scrub_urls
from frappe.utils.pdf import get_file_data_from_writer, read_options_from_html, get_wkhtmltopdf_version

PDF_CONTENT_ERRORS = ["ContentNotFoundError", "ContentOperationNotPermittedError",
	"UnknownContentError", "RemoteHostClosedError"]

def get_pdf(html, options=None, output=None):
	html = scrub_urls(html)
	html, options = prepare_options(html, options)

	options.update({
		"disable-javascript": "",
		"disable-local-file-access": ""
	})

	filedata = ''
	if LooseVersion(get_wkhtmltopdf_version()) > LooseVersion('0.12.3'):
		options.update({"disable-smart-shrinking": ""})

	try:
		# Set filename property to false, so no file is actually created
		filedata = pdfkit.from_string(html, False, options=options or {})

		# https://pythonhosted.org/PyPDF2/PdfFileReader.html
		# create in-memory binary streams from filedata and create a PdfFileReader object
		reader = PdfFileReader(io.BytesIO(filedata))
	except OSError as e:
		if any([error in str(e) for error in PDF_CONTENT_ERRORS]):
			if not filedata:
				frappe.throw(_("PDF generation failed because of broken image links"))

			# allow pdfs with missing images if file got created
			if output:  # output is a PdfFileWriter object
				output.appendPagesFromReader(reader)
		else:
			raise

	if "password" in options:
		password = options["password"]
		if six.PY2:
			password = frappe.safe_encode(password)

	if output:
		output.appendPagesFromReader(reader)
		return output

	writer = PdfFileWriter()
	writer.appendPagesFromReader(reader)

	if "password" in options:
		writer.encrypt(password)

	filedata = get_file_data_from_writer(writer)

	return filedata


def prepare_options(html, options):
	print("\n", options, "\n")
	if not options:
		options = {}

	options.update({
		'print-media-type': None,
		'background': None,
		'images': None,
		'quiet': None,
		# 'no-outline': None,
		'encoding': "UTF-8",
		#'load-error-handling': 'ignore'
	})

	if not options.get("margin-right"):
		options['margin-right'] = '15mm'

	if not options.get("margin-left"):
		options['margin-left'] = '15mm'

	html, html_options = read_options_from_html(html)
	options.update(html_options or {})

	# cookies
	if frappe.session and frappe.session.sid:
		options['cookie'] = [('sid', '{0}'.format(frappe.session.sid))]

	# page size
	# if not options.get("page-size"):
	# 	options['page-size'] = frappe.db.get_single_value("Print Settings", "pdf_page_size") or "A4"

	# options['margin-left'] = '50mm'


	return html, options

import frappe
from collections import defaultdict

@frappe.whitelist()
def get_items_by_printer(order_name):
    doc = frappe.get_doc("Table Order", order_name)
    
    # نجيب إعدادات الطابعات لكل Item Group
    printers = frappe.get_all("Item Group Printer Mapping", fields=["item_group", "printer_code", "print_format"])
    printer_map = {
        p.item_group: {
            "printer": p.printer_code,
            "format": p.print_format or "Standard"
        } for p in printers
    }

    # نحضر التجميع بناءً على الطابعة
    grouped = defaultdict(lambda: {"items": [], "print_format": "Standard"})

    for row in doc.entry_items:
        if row.status != "Attending":
            continue  # نتجاهل الأصناف اللي بالفعل بتحضر

        item_group = frappe.db.get_value("Item", row.item_code, "item_group")
        printer_info = printer_map.get(item_group)
        if not printer_info:
            continue  # تجاهل العناصر اللي مالهاش طابعة مخصصة

        grouped[printer_info["printer"]]["items"].append(row)
        grouped[printer_info["printer"]]["print_format"] = printer_info["format"]

    return grouped

import base64
from frappe.utils.pdf import get_pdf

import frappe
from frappe import _dict
from frappe.utils.pdf import get_pdf
from frappe.www.printview import get_rendered_template

@frappe.whitelist()
def generate_pdf_for_items(docname):
    doc = frappe.get_doc("Table Order", docname)
    if not doc.entry_items:
        frappe.throw("No items to print.")

    printer_data_map = {}  # {printer_code: [items]}

    for item in doc.entry_items:
        if item.status != "Attending":
            continue

        printer_code = get_printer_code(item.item_group)
        if not printer_code:
            continue

        if printer_code not in printer_data_map:
            printer_data_map[printer_code] = []

        printer_data_map[printer_code].append(item.as_dict())  # convert to dict

    for printer_code, items in printer_data_map.items():
        custom_doc = _dict({
            "printer_code": items[0].item_group if items else "",
            "items": items,
            "order_id": doc.name,
            "table_description": doc.table_description,
        })

        # Render HTML
        html = frappe.get_template("templates/print_formats/kitchen_order.html").render({"doc": custom_doc})


        # Generate PDF
        pdf_bytes = get_pdf(html, options = {
			"page-size": "a4",
			"page-width": ('80mm'),
			"page-height": ('279mm'),
			"margin-right": "0mm",
			"margin-left": "0mm"
		})


        pdf_base64 = base64.b64encode(pdf_bytes).decode("utf-8")


        # Send to correct tab via event
        frappe.publish_realtime(f"print-silently", {
            "doctype": "POS Order Entry",
            "name": docname,
            "print_format": "POS Invoice New",
            "print_type": "pos",
            "tab_id": frappe.db.get_single_value("Silent Print Settings", "tab_id"),
            "pdf": pdf_base64,
        })

        frappe.logger().info(f"✅ Sent order {docname} to printer '{printer_code}' with {len(items)} items.")



def get_printer_code(item_group):
    # printer_map = {
    #     "شيشة": "pos",  # مثلاً "pos" معناها طابعة الشيشة
    #     "مشروبات": "pos2",
    #     "مطبخ": "kitchen"
    # }
    printer_map = frappe.db.get_value("Item Group Printer Mapping", {"item_group": item_group}, "printer_code")
    return printer_map
