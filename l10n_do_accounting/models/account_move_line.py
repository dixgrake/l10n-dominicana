from odoo import models, fields, api


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    l10n_do_itbis_amount = fields.Monetary(
        string="ITBIS Amount",
        store=True,
        readonly=True,
        currency_field="currency_id",
        compute="_compute_totals",
    )

    def _get_l10n_do_itbis_taxes(self, taxes):
        """Filter the ITBIS taxes and ITBIS withholdings out of the given taxes.

        Since Odoo 20 the chart of accounts has one tax group per ITBIS rate, and the
        ITBIS withholdings belong to the generic withholding group. The single ITBIS
        group is kept for databases created in previous versions.
        """
        chart_template = self.env["account.chart.template"].with_company(
            self.company_id or self.env.company
        )
        itbis_groups = self.env["account.tax.group"]
        for xmlid in (
            "tax_group_itbis",
            "tax_group_itbis_0",
            "tax_group_itbis_tax_0",
            "tax_group_itbis_16",
            "tax_group_itbis_18",
            "tax_group_itbis_retencion_30",
            "tax_group_itbis_retencion_100",
            "tax_group_ret",
        ):
            itbis_groups |= (
                chart_template.ref(xmlid, raise_if_not_found=False) or itbis_groups
            )
        return taxes.filtered(
            lambda t: t.amount_type != "group" and t.tax_group_id in itbis_groups
        )

    @api.depends("quantity", "discount", "price_unit", "tax_ids", "currency_id")
    def _compute_totals(self):
        super(AccountMoveLine, self)._compute_totals()
        for line in self:
            if line.display_type != "product":
                line.l10n_do_itbis_amount = False

            if line.move_id.is_ecf_invoice:
                line_itbis_taxes = line._get_l10n_do_itbis_taxes(line.tax_ids)
                price_unit = line.price_unit
                if line.discount:
                    price_unit = price_unit - (price_unit * (line.discount / 100))
                itbis_taxes_data = line_itbis_taxes.compute_all(
                    price_unit=price_unit,
                    quantity=line.quantity,
                    document_tax_mode=line.move_id.document_tax_mode,
                )
                line.l10n_do_itbis_amount = sum(
                    [t["amount"] for t in itbis_taxes_data["taxes"]]
                )

    def _get_l10n_do_line_amounts(self):
        group_isr = (
            self.env["account.chart.template"]
            .with_company(self.company_id or self.env.company)
            .ref("tax_group_isr")
        )
        itbis_taxes = self._get_l10n_do_itbis_taxes(self.tax_ids | self.tax_line_id)

        itbis_tax_lines = self.filtered(lambda line: line.tax_line_id in itbis_taxes)
        isr_tax_lines = self.filtered(
            lambda line: line.tax_line_id.tax_group_id == group_isr
        )

        invoice_line_ids = self.filtered(lambda x: x.display_type == "product")
        taxed_lines = invoice_line_ids.filtered(
            lambda x: x.tax_ids and any(tax for tax in x.tax_ids if tax.amount)
        )
        exempt_lines = invoice_line_ids.filtered(
            lambda x: not x.tax_ids or any(tax for tax in x.tax_ids if not tax.amount)
        )
        itbis_taxed_lines = taxed_lines.filtered(
            lambda line: line.tax_ids & itbis_taxes
        )
        isr_taxed_lines = taxed_lines.filtered(
            lambda line: group_isr in line.tax_ids.mapped("tax_group_id")
        )

        itbis_tax_amount_map = {
            "18": (18, 1.8),
            "16": (16, 1.6),
        }

        result = {
            "base_amount": sum(taxed_lines.mapped("price_subtotal")),
            "exempt_amount": sum(exempt_lines.mapped("price_subtotal")),
            "itbis_18_tax_amount": sum(
                self.currency_id.round(line.amount_currency)
                for line in itbis_tax_lines.filtered(
                    lambda tl: tl.tax_line_id.amount in itbis_tax_amount_map["18"]
                )
            ),
            "itbis_18_base_amount": sum(
                itbis_taxed_lines.filtered(
                    lambda line: any(
                        tax
                        for tax in line.tax_ids
                        if tax.amount in itbis_tax_amount_map["18"]
                    )
                ).mapped("amount_currency")
            ),
            "itbis_16_tax_amount": sum(
                self.currency_id.round(line.amount_currency)
                for line in itbis_tax_lines.filtered(
                    lambda tl: tl.tax_line_id.amount in itbis_tax_amount_map["16"]
                )
            ),
            "itbis_16_base_amount": sum(
                itbis_taxed_lines.filtered(
                    lambda line: any(
                        tax
                        for tax in line.tax_ids
                        if tax.amount in itbis_tax_amount_map["16"]
                    )
                ).mapped("amount_currency")
            ),
            "itbis_0_tax_amount": 0,  # not supported
            "itbis_0_base_amount": 0,  # not supported
            "itbis_withholding_amount": sum(
                self.currency_id.round(line.amount_currency)
                for line in itbis_tax_lines.filtered(
                    lambda tl: tl.tax_line_id.amount < 0
                )
            ),
            "itbis_withholding_base_amount": sum(
                itbis_taxed_lines.filtered(
                    lambda line: any(tax for tax in line.tax_ids if tax.amount < 0)
                ).mapped("amount_currency")
            ),
            "isr_withholding_amount": sum(
                self.currency_id.round(line.amount_currency)
                for line in isr_tax_lines.filtered(lambda tl: tl.tax_line_id.amount < 0)
            ),
            "isr_withholding_base_amount": sum(
                isr_taxed_lines.filtered(
                    lambda line: any(tax for tax in line.tax_ids if tax.amount < 0)
                ).mapped("amount_currency")
            ),
        }

        # convert values to positives
        for key, value in result.items():
            result[key] = abs(value)

        result["l10n_do_invoice_total"] = (
            self.move_id.amount_untaxed
            + result["itbis_18_tax_amount"]
            + result["itbis_16_tax_amount"]
            + result["itbis_0_tax_amount"]
        )

        if self.currency_id != self.company_id.currency_id:
            # Since Odoo 20 _get_rates returns the rate along with its date
            rates = (self.currency_id + self.company_id.currency_id)._get_rates(
                self.company_id, self.move_id.date
            )
            rate = rates.get(self.currency_id.id, (1, None))[0] or 1
            currency_vals = {}
            for k, v in result.items():
                currency_vals[k + "_currency"] = v / rate
            result.update(currency_vals)

        return result
