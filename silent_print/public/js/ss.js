var send2bridge = function (doctype, name, print_format, print_type) {
    // initialice the web socket for the bridge
    var printService = new frappe.silent_print.WebSocketPrinter();
    frappe.call({
        method: 'silent_print.utils.print_format.create_pdf',
        args: {
            doctype: doctype,
            name: name,
            silent_print_format: "PP",
            no_letterhead: 1,
            _lang: "en"
        },
        callback: (r) => {
            printService.submit({
                'type': 1, //this is the label that identifies the printer in WHB's configuration
                'url': 'file.pdf',
                'file_content': r.message.pdf_base64
            });
        }
    })
}
