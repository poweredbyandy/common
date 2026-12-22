import io
import zipfile

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestInventoryValueReport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        )
        if not cls.warehouse:
            cls.warehouse = cls.env["stock.warehouse"].create(
                {
                    "name": "Almacén inventario",
                    "code": "INV",
                    "company_id": cls.company.id,
                }
            )
        cls.product = cls.env["product.product"].with_company(cls.company).create(
            {
                "name": "Artículo inventario",
                "default_code": "INV-001",
                "is_storable": True,
                "list_price": 50.0,
                "standard_price": 20.0,
            }
        )
        cls.zero_product = cls.env["product.product"].with_company(cls.company).create(
            {
                "name": "Artículo sin stock",
                "default_code": "INV-000",
                "is_storable": True,
                "list_price": 10.0,
                "standard_price": 4.0,
            }
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.product, cls.warehouse.lot_stock_id, 4.0
        )
        cls.manager = cls.env["res.users"].create(
            {
                "name": "Gerente Inventario",
                "login": "gerente_inventario_test",
                "email": "gerente_inventario_test@example.com",
                "company_id": cls.company.id,
                "company_ids": [Command.set(cls.company.ids)],
                "groups_id": [
                    Command.set(
                        [
                            cls.env.ref("base.group_user").id,
                            cls.env.ref("stock.group_stock_manager").id,
                        ]
                    )
                ],
            }
        )
        cls.stock_user = cls.env["res.users"].create(
            {
                "name": "Usuario Inventario",
                "login": "usuario_inventario_test",
                "email": "usuario_inventario_test@example.com",
                "company_id": cls.company.id,
                "company_ids": [Command.set(cls.company.ids)],
                "groups_id": [
                    Command.set(
                        [
                            cls.env.ref("base.group_user").id,
                            cls.env.ref("stock.group_stock_user").id,
                        ]
                    )
                ],
            }
        )

    def _wizard(self, user=None, **values):
        wizard = self.env["pr.inventory.value.report"]
        if user:
            wizard = wizard.with_user(user)
        data = {
            "company_id": self.company.id,
            "currency_id": self.company.currency_id.id,
            "hide_zero_qty": False,
        }
        data.update(values)
        return wizard.create(data)

    def _line(self, payload, product):
        return next(line for line in payload["lines"] if line["id"] == product.id)

    def test_report_values_qty_cost_and_sale(self):
        payload = self._wizard(product_search="INV-001")._get_payload()
        line = self._line(payload, self.product)
        currency = payload["currency"]
        self.assertAlmostEqual(line["qty_available"], 4.0)
        self.assertAlmostEqual(line["unit_cost"], 20.0)
        self.assertAlmostEqual(line["cost_value"], 80.0)
        self.assertAlmostEqual(line["sale_price"], 50.0)
        self.assertAlmostEqual(line["sale_value"], 200.0)
        self.assertAlmostEqual(payload["qty_available"], 4.0)
        self.assertTrue(currency.is_zero(payload["cost_value"] - 80.0))
        self.assertTrue(currency.is_zero(payload["sale_value"] - 200.0))

    def test_all_storable_products_are_listed(self):
        payload = self._wizard()._get_payload()
        product_ids = {line["id"] for line in payload["lines"]}
        self.assertIn(self.product.id, product_ids)
        self.assertIn(self.zero_product.id, product_ids)

    def test_hide_zero_qty_keeps_only_available_products(self):
        payload = self._wizard(
            hide_zero_qty=True, product_search="INV-"
        )._get_payload()
        product_ids = {line["id"] for line in payload["lines"]}
        self.assertIn(self.product.id, product_ids)
        self.assertNotIn(self.zero_product.id, product_ids)

    def test_product_search_filters_by_reference(self):
        payload = self._wizard(product_search="INV-001")._get_payload()
        self.assertEqual(payload["product_count"], 1)
        self.assertEqual(payload["lines"][0]["id"], self.product.id)

    def test_warehouse_filter_uses_that_warehouse_qty(self):
        other = self.env["stock.warehouse"].create(
            {
                "name": "Almacén secundario",
                "code": "SEC",
                "company_id": self.company.id,
            }
        )
        self.env["stock.quant"]._update_available_quantity(
            self.product, other.lot_stock_id, 3.0
        )
        all_payload = self._wizard(product_search="INV-001")._get_payload()
        warehouse_payload = self._wizard(
            product_search="INV-001", warehouse_id=self.warehouse.id
        )._get_payload()
        self.assertAlmostEqual(self._line(all_payload, self.product)["qty_available"], 7.0)
        self.assertAlmostEqual(
            self._line(warehouse_payload, self.product)["qty_available"], 4.0
        )
        self.assertAlmostEqual(warehouse_payload["cost_value"], 80.0)

    def test_zero_cost_is_reported(self):
        self.product.with_company(self.company).standard_price = 0.0
        payload = self._wizard(product_search="INV-001")._get_payload()
        self.assertEqual(payload["zero_cost_count"], 1)
        self.assertTrue(payload["currency"].is_zero(payload["cost_value"]))
        self.assertAlmostEqual(payload["sale_value"], 200.0)

    def test_xlsx_contains_inventory_columns(self):
        wizard = self._wizard(product_search="INV-001")
        content = wizard._render_xlsx(wizard._get_payload())
        self.assertTrue(content.startswith(b"PK"))
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            xml = "\n".join(
                archive.read(name).decode("utf-8")
                for name in archive.namelist()
                if name.endswith(".xml")
            )
        self.assertIn("Valor del inventario", xml)
        self.assertIn("Valor de costo", xml)
        self.assertIn("Valor de venta", xml)
        self.assertIn("Artículo inventario", xml)

    def test_pdf_action_uses_the_wizard(self):
        self.company.external_report_layout_id = self.env.ref(
            "web.external_layout_standard"
        )
        wizard = self._wizard(product_search="INV-001")
        action = wizard.action_print_pdf()
        self.assertEqual(action["type"], "ir.actions.report")
        self.assertEqual(
            action["report_name"],
            "pr_inventory_value_report.report_inventory_value",
        )
        html = self.env["ir.actions.report"]._render_qweb_html(
            "pr_inventory_value_report.report_inventory_value", wizard.ids
        )[0]
        self.assertIn("Valor del inventario", html.decode())
        self.assertIn("Artículo inventario", html.decode())
        self.assertIn("Valor de costo", html.decode())
        self.assertIn("Valor de venta", html.decode())

    def test_menu_opens_the_screen(self):
        menu = self.env.ref("pr_inventory_value_report.menu_inventory_value_report")
        action = menu.action
        self.assertEqual(action._name, "ir.actions.client")
        self.assertEqual(action.tag, "pr_inventory_value_report")

    def test_stock_user_cannot_open_the_report(self):
        with self.assertRaises(AccessError):
            self.env["pr.inventory.value.report"].with_user(
                self.stock_user
            ).get_screen_defaults()

    def test_manager_can_load_screen_data(self):
        data = (
            self.env["pr.inventory.value.report"]
            .with_user(self.manager)
            .get_screen_data(
                {
                    "company_id": self.company.id,
                    "product_search": "INV-001",
                    "currency_id": self.company.currency_id.id,
                }
            )
        )
        self.assertEqual(data["product_count"], 1)
        self.assertTrue(data["cost_value"])
        self.assertTrue(data["sale_value"])
