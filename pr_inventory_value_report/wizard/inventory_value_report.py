import base64
import io

import xlsxwriter

from odoo import _, api, fields, models
from odoo.tools import formatLang
from odoo.tools.float_utils import float_is_zero


class InventoryValueReport(models.TransientModel):
    _name = "pr.inventory.value.report"
    _description = "Reporte de valor del inventario"

    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
    )
    warehouse_id = fields.Many2one(
        comodel_name="stock.warehouse",
        string="Almacén",
        domain="[('company_id', '=', company_id)]",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Moneda",
        required=True,
        default=lambda self: self._default_report_currency(),
    )
    product_search = fields.Char(string="Artículo")
    hide_zero_qty = fields.Boolean(string="Ocultar sin disponibilidad")
    xlsx_file = fields.Binary(string="Excel", attachment=True, copy=False)
    xlsx_filename = fields.Char(string="Nombre del Excel", copy=False)

    @api.model
    def get_screen_defaults(self):
        self._check_report_access()
        currency = self._default_report_currency()
        company = self.env.company
        return {
            "currency_id": currency.id,
            "currencies": self._currency_options(currency),
            "product_search": "",
            "hide_zero_qty": False,
            "company_id": company.id,
            "companies": self._company_options(),
            "warehouse_id": False,
            "warehouses": self._warehouse_options(company),
            "qty_help": _(
                "La disponibilidad es la cantidad a mano actual del artículo. "
                "Si elige un almacén, solo entra ese almacén."
            ),
            "amount_help": _(
                "El costo es el costo actual del producto. El precio de venta es "
                "el precio de lista. El valor de costo es la disponibilidad por el "
                "costo, y el valor de venta es la disponibilidad por el precio de "
                "venta. Ambos se convierten a la moneda elegida con la tasa de hoy."
            ),
            "product_help": _(
                "La búsqueda deja solo los artículos que coinciden por nombre, "
                "referencia o código de barras."
            ),
        }

    @api.model
    def get_screen_data(self, filters):
        self._check_report_access()
        wizard = self._wizard_from_filters(filters)
        return wizard._serialize_payload(wizard._get_payload())

    @api.model
    def action_screen_pdf(self, filters):
        self._check_report_access()
        return self._wizard_from_filters(filters).action_print_pdf()

    @api.model
    def action_screen_xlsx(self, filters):
        self._check_report_access()
        return self._wizard_from_filters(filters).action_export_xlsx()

    @api.model
    def _check_report_access(self):
        self.env["pr.inventory.value.report"].check_access("create")

    @api.model
    def _company_options(self):
        return [
            {"id": company.id, "name": company.name}
            for company in self.env.user.company_ids
        ]

    @api.model
    def _warehouse_options(self, company):
        warehouses = self.env["stock.warehouse"].search(
            [("company_id", "=", company.id)],
            order="name, id",
        )
        return [{"id": warehouse.id, "name": warehouse.name} for warehouse in warehouses]

    @api.model
    def _currency_options(self, selected):
        currencies = self.env["res.currency"].search([])
        if selected and selected not in currencies:
            currencies |= selected
        return [
            {
                "id": currency.id,
                "name": currency.name,
                "symbol": currency.symbol or currency.name,
                "label": self._currency_label(currency),
            }
            for currency in currencies.sorted(key=lambda currency: currency.name or "")
        ]

    @api.model
    def _wizard_from_filters(self, filters):
        filters = filters or {}
        company = self.env["res.company"].browse(
            int(filters.get("company_id") or self.env.company.id)
        )
        if company not in self.env.user.company_ids:
            company = self.env.company
        warehouse_id = int(filters.get("warehouse_id") or 0)
        warehouse = self.env["stock.warehouse"].browse(warehouse_id)
        if warehouse and (
            not warehouse.exists() or warehouse.company_id != company
        ):
            warehouse = self.env["stock.warehouse"]
        values = {
            "company_id": company.id,
            "warehouse_id": warehouse.id,
            "product_search": (filters.get("product_search") or "").strip(),
            "hide_zero_qty": bool(filters.get("hide_zero_qty")),
        }
        if filters.get("currency_id"):
            values["currency_id"] = int(filters["currency_id"])
        return self.with_company(company).create(values)

    def _product_term(self):
        self.ensure_one()
        return (self.product_search or "").strip()

    def _serialize_payload(self, payload):
        self.ensure_one()
        currency = payload["currency"]

        def money(amount):
            return formatLang(self.env, amount, currency_obj=currency)

        def qty(amount, digits=2):
            return formatLang(self.env, amount, digits=digits)

        lines = []
        for line in payload["lines"]:
            lines.append(
                {
                    "id": line["id"],
                    "default_code": line["default_code"] or "",
                    "name": line["name"] or "",
                    "uom": line["uom"] or "",
                    "qty_available": qty(line["qty_available"], line["qty_digits"]),
                    "unit_cost": money(line["unit_cost"]),
                    "cost_value": money(line["cost_value"]),
                    "sale_price": money(line["sale_price"]),
                    "sale_value": money(line["sale_value"]),
                    "zero_cost": line["zero_cost"],
                    "can_open": line["can_open"],
                }
            )
        return {
            "company_name": payload["company"].name,
            "currency_id": currency.id,
            "currency_name": currency.name,
            "currency_label": payload["currency_label"],
            "warehouse_id": payload["warehouse"].id if payload["warehouse"] else False,
            "warehouse_name": payload["warehouse_name"],
            "warehouses": self._warehouse_options(payload["company"]),
            "product_search": payload["product_search"],
            "hide_zero_qty": payload["hide_zero_qty"],
            "product_count": payload["product_count"],
            "qty_available": qty(payload["qty_available"]),
            "cost_value": money(payload["cost_value"]),
            "sale_value": money(payload["sale_value"]),
            "zero_cost_count": payload["zero_cost_count"],
            "lines": lines,
        }

    def action_print_pdf(self):
        self.ensure_one()
        report = self.env.ref("pr_inventory_value_report.action_report_inventory_value")
        return report.report_action(self)

    def action_export_xlsx(self):
        self.ensure_one()
        payload = self._get_payload()
        self.write(
            {
                "xlsx_file": base64.b64encode(self._render_xlsx(payload)),
                "xlsx_filename": self._export_filename("xlsx"),
            }
        )
        return {
            "type": "ir.actions.act_url",
            "url": (
                "/web/content?model=pr.inventory.value.report"
                f"&id={self.id}&field=xlsx_file"
                "&filename_field=xlsx_filename&download=true"
            ),
            "target": "download",
        }

    def _export_filename(self, extension):
        self.ensure_one()
        stamp = fields.Date.context_today(self)
        return f"Valor_inventario_{stamp}.{extension}"

    def _get_payload(self):
        self.ensure_one()
        company = self.company_id
        report_currency = self._report_currency()
        conversion_date = fields.Date.context_today(self)
        products = self._get_products()
        products.mapped("uom_id")
        products.mapped("currency_id")
        products.mapped("cost_currency_id")
        products.mapped("qty_available")
        products.mapped("standard_price")
        products.mapped("lst_price")
        lines = [
            line
            for line in (
                self._prepare_line(product, report_currency, company, conversion_date)
                for product in products
            )
            if line
        ]
        readable_ids = set(
            self.env["product.product"]
            .browse([line["id"] for line in lines])
            ._filtered_access("read")
            .ids
        )
        for line in lines:
            line["can_open"] = line["id"] in readable_ids
        qty_available = sum(line["qty_available"] for line in lines)
        cost_value = report_currency.round(sum(line["cost_value"] for line in lines))
        sale_value = report_currency.round(sum(line["sale_value"] for line in lines))
        warehouse = self.warehouse_id
        return {
            "company": company,
            "currency": report_currency,
            "currency_label": self._currency_label(report_currency),
            "warehouse": warehouse,
            "warehouse_name": warehouse.name if warehouse else _("Todos"),
            "product_search": self._product_term(),
            "hide_zero_qty": self.hide_zero_qty,
            "product_count": len(lines),
            "qty_available": qty_available,
            "cost_value": cost_value,
            "sale_value": sale_value,
            "zero_cost_count": sum(1 for line in lines if line["zero_cost"]),
            "lines": lines,
        }

    def _get_products(self):
        self.ensure_one()
        domain = [
            ("is_storable", "=", True),
            "|",
            ("company_id", "=", False),
            ("company_id", "=", self.company_id.id),
        ]
        term = self._product_term()
        if term:
            domain.extend(
                [
                    "|",
                    "|",
                    ("name", "ilike", term),
                    ("default_code", "ilike", term),
                    ("barcode", "ilike", term),
                ]
            )
        products = (
            self.env["product.product"]
            .with_company(self.company_id)
            .with_context(allowed_company_ids=self.company_id.ids)
            .search(domain, order="default_code, name, id")
        )
        if self.warehouse_id:
            products = products.with_context(warehouse_id=self.warehouse_id.id)
        return products

    def _prepare_line(self, product, report_currency, company, conversion_date):
        qty_available = product.qty_available or 0.0
        rounding = product.uom_id.rounding or 0.01
        if self.hide_zero_qty and float_is_zero(
            qty_available, precision_rounding=rounding
        ):
            return None
        cost_currency = product.cost_currency_id or company.currency_id
        sale_currency = product.currency_id or company.currency_id
        unit_cost = self._convert_amount(
            product.standard_price or 0.0,
            cost_currency,
            report_currency,
            company,
            conversion_date,
        )
        sale_price = self._convert_amount(
            product.lst_price or 0.0,
            sale_currency,
            report_currency,
            company,
            conversion_date,
        )
        cost_value = report_currency.round(qty_available * unit_cost)
        sale_value = report_currency.round(qty_available * sale_price)
        qty_digits = self._qty_digits(rounding)
        zero_cost = bool(qty_available) and report_currency.is_zero(unit_cost)
        return {
            "id": product.id,
            "default_code": product.default_code or "",
            "name": product.display_name,
            "uom": product.uom_id.name,
            "qty_available": qty_available,
            "qty_digits": qty_digits,
            "unit_cost": unit_cost,
            "cost_value": cost_value,
            "sale_price": sale_price,
            "sale_value": sale_value,
            "zero_cost": zero_cost,
        }

    def _convert_amount(self, amount, from_currency, to_currency, company, date):
        if not from_currency or from_currency == to_currency:
            return to_currency.round(amount)
        return from_currency._convert(amount, to_currency, company, date)

    def _qty_digits(self, rounding):
        digits = 0
        value = rounding or 1.0
        while value < 1 and digits < 6:
            value *= 10
            digits += 1
        return digits

    def _report_currency(self):
        self.ensure_one()
        if self.currency_id:
            return self.currency_id
        return self._default_report_currency()

    @api.model
    def _default_report_currency(self):
        currency = self.env["res.currency"].with_context(active_test=False)
        # En jrrepuestos el código es USDT y el símbolo es USD. name=USDT solo
        # no sirve cuando la columna sigue siendo varchar(3): PostgreSQL lo
        # iguala a USD. El símbolo USD descarta ese falso positivo.
        report_currency = currency.search(
            [("name", "=", "USDT"), ("symbol", "=", "USD")], limit=1
        )
        if not report_currency:
            report_currency = currency.search([("symbol", "=", "USDT")], limit=1)
        if not report_currency:
            report_currency = currency.search([("name", "=", "UST")], limit=1)
        if report_currency:
            return report_currency
        return self.env.company.currency_id

    @api.model
    def _currency_label(self, currency):
        symbol = currency.symbol or ""
        if symbol and symbol != currency.name:
            return f"{currency.name} ({symbol})"
        return currency.symbol or currency.name

    def _render_xlsx(self, payload):
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        try:
            self._write_xlsx(workbook, payload)
        finally:
            workbook.close()
        return output.getvalue()

    def _write_xlsx(self, workbook, payload):
        currency = payload["currency"]
        currency_label = payload["currency_label"]
        decimals = currency.decimal_places or 0
        number = "#,##0" if not decimals else "#,##0." + ("0" * decimals)
        sheet = workbook.add_worksheet("Inventario")
        sheet.set_landscape()
        sheet.set_paper(9)
        sheet.fit_to_pages(1, 0)
        sheet.set_column(0, 0, 16)
        sheet.set_column(1, 1, 36)
        sheet.set_column(2, 2, 12)
        sheet.set_column(3, 8, 18)

        title = workbook.add_format(
            {"bold": True, "font_size": 16, "font_color": "#714B67"}
        )
        label = workbook.add_format({"bold": True})
        header = workbook.add_format(
            {
                "bold": True,
                "bg_color": "#714B67",
                "font_color": "#FFFFFF",
                "border": 1,
                "align": "center",
            }
        )
        text = workbook.add_format({"border": 1})
        qty = workbook.add_format(
            {"border": 1, "num_format": "#,##0.00", "align": "right"}
        )
        qty_bold = workbook.add_format(
            {"border": 1, "num_format": "#,##0.00", "align": "right", "bold": True}
        )
        money = workbook.add_format({"border": 1, "num_format": number, "align": "right"})
        money_bold = workbook.add_format(
            {"border": 1, "num_format": number, "align": "right", "bold": True}
        )
        total_label = workbook.add_format({"border": 1, "bold": True})

        row = 0
        sheet.write(row, 0, _("Valor del inventario"), title)
        row += 1
        sheet.write(row, 0, _("Compañía"), label)
        sheet.write(row, 1, payload["company"].name)
        row += 1
        sheet.write(row, 0, _("Almacén"), label)
        sheet.write(row, 1, payload["warehouse_name"])
        row += 1
        sheet.write(row, 0, _("Moneda"), label)
        sheet.write(row, 1, currency_label)
        row += 1
        if payload["product_search"]:
            sheet.write(row, 0, _("Artículo"), label)
            sheet.write(row, 1, payload["product_search"])
            row += 1
        if payload["hide_zero_qty"]:
            sheet.write(row, 0, _("Filtro"), label)
            sheet.write(row, 1, _("Solo artículos con disponibilidad"))
            row += 1
        row += 1
        sheet.write(row, 0, _("Artículos"), label)
        sheet.write_number(row, 1, payload["product_count"], qty)
        row += 1
        sheet.write(row, 0, _("Disponibilidad total"), label)
        sheet.write_number(row, 1, payload["qty_available"], qty_bold)
        row += 1
        sheet.write(row, 0, _("Valor de costo (%s)") % currency_label, label)
        sheet.write_number(row, 1, payload["cost_value"], money_bold)
        row += 1
        sheet.write(row, 0, _("Valor de venta (%s)") % currency_label, label)
        sheet.write_number(row, 1, payload["sale_value"], money_bold)
        row += 2

        sheet.write(row, 0, _("Artículos"), title)
        row += 1
        headers = [
            _("Referencia"),
            _("Artículo"),
            _("UdM"),
            _("Disponibilidad"),
            _("Costo (%s)") % currency_label,
            _("Valor de costo (%s)") % currency_label,
            _("Precio de venta (%s)") % currency_label,
            _("Valor de venta (%s)") % currency_label,
        ]
        for column, header_label in enumerate(headers):
            sheet.write(row, column, header_label, header)
        header_row = row
        row += 1
        for line in payload["lines"]:
            sheet.write(row, 0, line["default_code"], text)
            sheet.write(row, 1, line["name"], text)
            sheet.write(row, 2, line["uom"], text)
            sheet.write_number(row, 3, line["qty_available"], qty)
            sheet.write_number(row, 4, line["unit_cost"], money)
            sheet.write_number(row, 5, line["cost_value"], money)
            sheet.write_number(row, 6, line["sale_price"], money)
            sheet.write_number(row, 7, line["sale_value"], money)
            row += 1
        if payload["lines"]:
            sheet.autofilter(header_row, 0, row - 1, len(headers) - 1)
        sheet.write(row, 0, _("Total"), total_label)
        sheet.write(row, 1, "", text)
        sheet.write(row, 2, "", text)
        sheet.write_number(row, 3, payload["qty_available"], qty_bold)
        sheet.write(row, 4, "", text)
        sheet.write_number(row, 5, payload["cost_value"], money_bold)
        sheet.write(row, 6, "", text)
        sheet.write_number(row, 7, payload["sale_value"], money_bold)
        sheet.freeze_panes(header_row + 1, 0)
        sheet.repeat_rows(header_row)
