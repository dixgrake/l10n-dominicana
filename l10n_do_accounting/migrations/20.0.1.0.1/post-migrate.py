"""Enable the views that the Odoo upgrade disabled because of their old arch."""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    cr.execute("SELECT name, res_id FROM ir_model_data WHERE module = %s AND model = 'ir.ui.view'", ['l10n_do_accounting'])
    # Views dropped from the module keep their old arch until the end of the update.
    view_ids = [res_id for name, res_id in cr.fetchall() if f'l10n_do_accounting.{name}' in env.registry.loaded_xmlids]
    views = env['ir.ui.view'].with_context(active_test=False).browse(view_ids).filtered(lambda view: not view.active)
    views.write({'active': True})
    _logger.info("l10n_do_accounting: %s view(s) enabled", len(views))
