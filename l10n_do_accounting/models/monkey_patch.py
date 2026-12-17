from odoo import models, api


class AccountMove(models.Model):
    _inherit = "account.move"

    @api.depends(
        "posted_before", "state", "journal_id", "date", "move_type", "origin_payment_id"
    )
    def _compute_name(self):
        """Dominican fiscal documents keep the journal sequence in `name` and the NCF
        in `l10n_do_fiscal_number`, while l10n_latam_invoice_document stores the
        document number in `name`. So apply the `account` behavior to them, without
        going through l10n_latam_invoice_document."""
        l10n_do_moves = self.filtered(
            lambda m: m.country_code == "DO" and m.l10n_latam_use_documents
        )
        super(AccountMove, self - l10n_do_moves)._compute_name()

        for move in l10n_do_moves.sorted(
            lambda m: (m.date, m.ref or "", m._origin.id)
        ):
            if move.state == "cancel":
                continue

            if not move.posted_before and not move._sequence_matches_date():
                move.name = False
                continue

            # Unsaved records cannot take a number: the sequence locks a table row
            if move.state != "posted" or not isinstance(move.id, int):
                continue

            if move.date and (not move.name or move.name == "/"):
                move._set_next_sequence()

            if (
                move.l10n_latam_document_type_id
                and not move.l10n_latam_manual_document_number
                and not move.l10n_do_enable_first_sequence
                and not move.l10n_do_fiscal_number
            ):
                move.with_context(is_l10n_do_seq=True)._set_next_sequence()

        l10n_do_moves._inverse_name()
