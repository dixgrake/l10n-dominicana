"""Rename the tax group xmlids of old l10n_do versions, which the module looks up by their new names."""

import logging

_logger = logging.getLogger(__name__)

RENAMED_GROUPS = {
    'group_itbis': 'tax_group_itbis',
    'group_isr': 'tax_group_isr',
    'group_ret': 'tax_group_ret',
    'group_tax': 'tax_group_other_tax',
}


def migrate(cr, version):
    if not version:
        return
    for old, new in RENAMED_GROUPS.items():
        cr.execute(
            """
            UPDATE ir_model_data d
               SET name = split_part(d.name, '_', 1) || '_' || %(new)s
             WHERE d.module = 'account' AND d.model = 'account.tax.group'
               AND d.name ~ ('^[0-9]+_' || %(old)s || '$')
               AND NOT EXISTS (SELECT 1 FROM ir_model_data o WHERE o.module = 'account'
                                  AND o.name = split_part(d.name, '_', 1) || '_' || %(new)s)
            """,
            {'old': old, 'new': new},
        )
        if cr.rowcount:
            _logger.info("l10n_do_accounting: %s -> %s (%s company)", old, new, cr.rowcount)
