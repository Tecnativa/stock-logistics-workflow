# Copyright 2026 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import models

from .stock_picking import OPEN_BATCH_STATES


class StockMove(models.Model):
    _inherit = "stock.move"

    def _assign_picking_post_process(self, new=False):
        """A transfer created by a push rule (or a new line of a confirmed
        order) gets the outgoing batch of the transfers it comes from, or of
        its procurement group. It is done before the auto batch of Odoo core,
        which leaves alone a transfer already in a batch."""
        for picking in self.picking_id.filtered(
            lambda picking: not picking.batch_outgoing_id
        ):
            moves = self.filtered(
                lambda move, picking=picking: move.picking_id == picking
            )
            # The transfers it comes from first, then the rest of the group.
            # Odoo core marks a transfer done before its push rules create
            # the next one, so a batch waiting only for that transfer looks
            # finished for a moment: it is open again for its delivery order.
            batches = moves.move_orig_ids.picking_id.batch_outgoing_id.filtered(
                lambda batch: batch.state in OPEN_BATCH_STATES + ("done",)
            ) or picking._get_batch_outgoing_siblings().batch_outgoing_id.filtered(
                lambda batch: batch.state in OPEN_BATCH_STATES
            )
            if batches:
                batch = batches.sorted("id")[0]
                if batch.state == "done":
                    batch.state = "in_progress"
                picking._set_batch_outgoing(batch)
        return super()._assign_picking_post_process(new=new)
