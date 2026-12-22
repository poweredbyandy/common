/** @odoo-module */

import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class InventoryValueReport extends Component {
    static template = "pr_inventory_value_report.InventoryValueReport";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.state = useState({
            loading: true,
            exporting: false,
            error: "",
            filters: {
                currency_id: false,
                product_search: "",
                hide_zero_qty: false,
                company_id: false,
                warehouse_id: false,
            },
            currencies: [],
            companies: [],
            warehouses: [],
            qtyHelp: "",
            amountHelp: "",
            productHelp: "",
            report: null,
        });
        this.productSearch = "";
        this.requestId = 0;
        onWillStart(() => this.loadDefaults());
        onWillUnmount(() => clearTimeout(this.searchTimer));
    }

    async loadDefaults() {
        try {
            const defaults = await this.orm.call(
                "pr.inventory.value.report",
                "get_screen_defaults",
                []
            );
            this.state.filters.currency_id = defaults.currency_id;
            this.state.filters.company_id = defaults.company_id;
            this.state.filters.warehouse_id = defaults.warehouse_id;
            this.state.filters.hide_zero_qty = defaults.hide_zero_qty;
            this.state.currencies = defaults.currencies;
            this.state.companies = defaults.companies;
            this.state.warehouses = defaults.warehouses;
            this.state.qtyHelp = defaults.qty_help;
            this.state.amountHelp = defaults.amount_help;
            this.state.productHelp = defaults.product_help;
            await this.loadReport();
        } catch (error) {
            this.state.loading = false;
            this.state.error = this.errorMessage(error);
        }
    }

    filters() {
        return {
            currency_id: this.state.filters.currency_id,
            product_search: this.productSearch,
            hide_zero_qty: this.state.filters.hide_zero_qty,
            company_id: this.state.filters.company_id,
            warehouse_id: this.state.filters.warehouse_id,
        };
    }

    async loadReport() {
        const requestId = ++this.requestId;
        this.state.loading = true;
        this.state.error = "";
        try {
            const report = await this.orm.call(
                "pr.inventory.value.report",
                "get_screen_data",
                [this.filters()]
            );
            if (requestId !== this.requestId) {
                return;
            }
            this.state.report = report;
            this.state.filters.currency_id = report.currency_id;
            this.state.filters.product_search = report.product_search;
            this.state.filters.hide_zero_qty = report.hide_zero_qty;
            this.state.filters.warehouse_id = report.warehouse_id;
            this.state.warehouses = report.warehouses;
        } catch (error) {
            if (requestId !== this.requestId) {
                return;
            }
            this.state.report = null;
            this.state.error = this.errorMessage(error);
        } finally {
            if (requestId === this.requestId) {
                this.state.loading = false;
            }
        }
    }

    errorMessage(error) {
        return (
            error?.data?.message ||
            error?.message ||
            "No se pudo cargar el reporte."
        );
    }

    async onCurrencyChange(ev) {
        this.state.filters.currency_id = Number(ev.target.value);
        await this.loadReport();
    }

    async onCompanyChange(ev) {
        this.state.filters.company_id = Number(ev.target.value);
        this.state.filters.warehouse_id = false;
        await this.loadReport();
    }

    async onWarehouseChange(ev) {
        this.state.filters.warehouse_id = Number(ev.target.value) || false;
        await this.loadReport();
    }

    async onHideZeroChange(ev) {
        this.state.filters.hide_zero_qty = ev.target.checked;
        await this.loadReport();
    }

    onProductInput(ev) {
        this.productSearch = ev.target.value;
        clearTimeout(this.searchTimer);
        this.searchTimer = setTimeout(() => this.loadReport(), 400);
    }

    async exportPdf() {
        await this.export("action_screen_pdf");
    }

    async exportXlsx() {
        await this.export("action_screen_xlsx");
    }

    async export(method) {
        this.state.exporting = true;
        this.state.error = "";
        try {
            const action = await this.orm.call(
                "pr.inventory.value.report",
                method,
                [this.filters()]
            );
            await this.actionService.doAction(action);
        } catch (error) {
            this.state.error = this.errorMessage(error);
        } finally {
            this.state.exporting = false;
        }
    }

    openProduct(ev) {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "product.product",
            res_id: Number(ev.currentTarget.dataset.id),
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("pr_inventory_value_report", InventoryValueReport);
