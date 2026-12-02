# Copyright 2026 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, fields, models

from .stock_picking import OPEN_BATCH_STATES


class StockPickingBatch(models.Model):
    _inherit = "stock.picking.batch"

    planned_picking_ids = fields.One2many(
        comodel_name="stock.picking",
        inverse_name="batch_outgoing_id",
        string="Planned Transfers",
        help="Transfers of every step planned to leave in this batch",
    )
    planned_picking_count = fields.Integer(compute="_compute_planned_picking_count")

    def _get_open_planned_pickings(self):
        """Planned transfers that will still bring their delivery orders"""
        self.ensure_one()
        return self.planned_picking_ids.filtered(
            lambda picking: picking.state not in ("done", "cancel")
        )

    def _keep_open_for_planned_pickings(self, old_states):
        """Reopen the batches that Odoo core cancelled or finished because
        their transfers were done or moved away, while transfers planned in
        them have not created their delivery orders yet."""
        for batch in self.filtered(
            lambda batch: batch.state in ("done", "cancel") and batch.id in old_states
        ):
            if not batch._get_open_planned_pickings():
                continue
            # Odoo core cancels again an empty batch in progress on write
            batch.with_context(keep_planned_batch_open=True).state = old_states[
                batch.id
            ]

    def action_cancel(self):
        batches = self
        if self.env.context.get("keep_planned_batch_open"):
            batches = self.filtered(
                lambda batch: not batch._get_open_planned_pickings()
            )
        return super(StockPickingBatch, batches).action_cancel()

    @api.depends(
        "picking_ids.state",
        "picking_ids.batch_outgoing_id",
        "planned_picking_ids.state",
    )
    def _compute_allowed_picking_ids(self):
        """A delivery order validated alone stays in its outgoing batch, so
        Odoo core must still accept it when other transfers are added. The
        planned delivery orders of other outgoing types go in the same
        truck."""
        res = super()._compute_allowed_picking_ids()
        for batch in self:
            planned = batch.planned_picking_ids
            batch.allowed_picking_ids |= batch.picking_ids.filtered(
                lambda picking, batch=batch: picking.state == "done"
                and picking.batch_outgoing_id == batch
            ) | planned.filtered(
                lambda picking, batch=batch: picking.picking_type_code == "outgoing"
                and picking._is_batch_outgoing_allowed(batch)
            )
        return res

    @api.depends("planned_picking_ids.state")
    def _compute_state(self):
        old_states = {
            batch.id: batch.state for batch in self if batch.state in OPEN_BATCH_STATES
        }
        res = super()._compute_state()
        self._keep_open_for_planned_pickings(old_states)
        return res

    def write(self, vals):
        if "state" in vals:
            return super().write(vals)
        old_states = {
            batch.id: batch.state for batch in self if batch.state in OPEN_BATCH_STATES
        }
        res = super().write(vals)
        self._keep_open_for_planned_pickings(old_states)
        return res

    def _compute_planned_picking_count(self):
        groups = self.env["stock.picking"]._read_group(
            [("batch_outgoing_id", "in", self.ids)],
            ["batch_outgoing_id"],
            ["__count"],
        )
        counts = {batch.id: count for batch, count in groups}
        for batch in self:
            batch.planned_picking_count = counts.get(batch.id, 0)

    def action_view_planned_pickings(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "stock.action_picking_tree_all"
        )
        action["domain"] = [("batch_outgoing_id", "=", self.id)]
        action["context"] = {
            "search_default_available": False,
            "default_batch_outgoing_id": self.id,
        }
        return action
