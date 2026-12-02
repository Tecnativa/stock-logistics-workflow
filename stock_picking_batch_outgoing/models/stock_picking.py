# Copyright 2024 Tecnativa - Sergio Teruel
# Copyright 2024-2026 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models

OPEN_BATCH_STATES = ("draft", "in_progress")
# Operation types of the steps that end in a delivery order. Receipts and
# returns can share the procurement group, but they do not go in the truck.
PLANNED_PICKING_TYPE_CODES = ("internal", "outgoing")


class StockPicking(models.Model):
    _inherit = "stock.picking"

    batch_outgoing_id = fields.Many2one(
        comodel_name="stock.picking.batch",
        string="Batch Outgoing",
        help="Batch of the delivery order this transfer leads to. Setting it on "
        "a transfer sets it on every open transfer of the same procurement "
        "group, and puts the delivery orders of that group in this batch, also "
        "the ones created later when the previous steps are done.",
        domain="[('is_wave', '=', False), ('state', 'in', ('draft', 'in_progress')), "
        "('picking_type_code', 'in', (False, 'outgoing'))]",
        check_company=True,
        copy=False,
        index="btree_not_null",
    )

    def _is_batch_outgoing_plannable(self):
        self.ensure_one()
        return (
            self.state not in ("done", "cancel")
            and self.picking_type_code in PLANNED_PICKING_TYPE_CODES
            and not self._is_reception_step()
        )

    def _is_reception_step(self):
        """Internal steps of a receipt (input to stock, quality control...)
        share the procurement group of a make to order sale, but the goods
        are not prepared for the truck yet."""
        self.ensure_one()
        warehouse = self.picking_type_id.warehouse_id
        if not warehouse:
            return False
        reception_types = (
            warehouse.in_type_id
            | warehouse.store_type_id
            | warehouse.qc_type_id
            | warehouse.xdock_type_id
        )
        if self.picking_type_id in reception_types:
            return True
        input_location = warehouse.wh_input_stock_loc_id
        return bool(
            input_location
            and input_location != warehouse.lot_stock_id
            and self.location_id.parent_path.startswith(input_location.parent_path)
        )

    def _get_batch_outgoing_siblings(self):
        """Open transfers that go in the same delivery as these ones: the
        whole procurement group goes in one outgoing batch."""
        pickings = self
        if self.group_id:
            pickings |= self.search(
                [
                    ("group_id", "in", self.group_id.ids),
                    ("state", "not in", ("done", "cancel")),
                    ("picking_type_code", "in", PLANNED_PICKING_TYPE_CODES),
                ]
            )
        return pickings.filtered(lambda picking: picking._is_batch_outgoing_plannable())

    def _set_batch_outgoing(self, batch, old_batches=None):
        """Plan these transfers and their open siblings in the outgoing batch,
        and put the open delivery orders among them in it. Without batch, the
        delivery orders leave the batch they were planned in."""
        pickings = (self | self._get_batch_outgoing_siblings()).with_context(
            skip_batch_outgoing_sync=True
        )
        old_batches = (old_batches or self.browse().batch_outgoing_id) | (
            pickings.batch_outgoing_id - batch
        )
        if old_batches and pickings.group_id:
            # Preparations already done follow their order to the new batch
            pickings |= self.search(
                [
                    ("group_id", "in", pickings.group_id.ids),
                    ("state", "=", "done"),
                    ("picking_type_code", "=", "internal"),
                    ("batch_outgoing_id", "in", old_batches.ids),
                ]
            )
        pickings.filtered(lambda picking: picking.batch_outgoing_id != batch).write(
            {"batch_outgoing_id": batch.id}
        )
        deliveries = pickings.filtered(
            lambda picking: picking.picking_type_code == "outgoing"
            and picking.state not in ("done", "cancel")
            and picking.batch_id != batch
        )
        if not batch:
            deliveries.filtered(
                lambda picking: picking.batch_id
                and picking.batch_id in old_batches
                and picking.batch_id.state in OPEN_BATCH_STATES
            ).write({"batch_id": False})
        elif batch.state in OPEN_BATCH_STATES:
            # Only what Odoo core lets in (company, state, operation type)
            deliveries = deliveries.filtered(
                lambda picking: picking._is_batch_outgoing_allowed(batch)
            )
            if deliveries:
                deliveries.write({"batch_id": batch.id})

    def _is_batch_outgoing_allowed(self, batch):
        """Same check as the allowed transfers of the batch in Odoo core,
        without searching every open transfer of the company."""
        self.ensure_one()
        states = ["waiting", "confirmed", "assigned"]
        if batch.state == "draft":
            states.append("draft")
        return (
            self.company_id == batch.company_id
            and self.state in states
            and (
                not batch.picking_type_id
                or self.picking_type_id == batch.picking_type_id
                # Delivery orders of several outgoing types in one truck
                or self.picking_type_code == batch.picking_type_id.code == "outgoing"
            )
        )

    def write(self, vals):
        keep_ids = self.env.context.get("keep_batch_outgoing_picking_ids") or []
        if keep_ids and set(vals) == {"batch_id"} and not vals["batch_id"]:
            # Odoo core takes a transfer validated alone out of its batch. A
            # delivery order stays in its outgoing batch, so the batch keeps
            # every delivery order of the route until it is done.
            kept = self.filtered(
                lambda picking: picking.id in keep_ids
                and picking.batch_id
                and picking.batch_id == picking.batch_outgoing_id
            )
            if kept == self:
                return True
            self -= kept
        # Odoo core cancels a batch left without transfers. An outgoing batch
        # still waits for the delivery orders of its planned transfers.
        old_open_batches = self.env["stock.picking.batch"]
        if "batch_id" in vals:
            old_open_batches = self.batch_id.filtered(
                lambda batch: batch.state in OPEN_BATCH_STATES
            )
        old_states = {batch.id: batch.state for batch in old_open_batches}
        sync = not self.env.context.get("skip_batch_outgoing_sync") and bool(
            {"batch_outgoing_id", "batch_id"} & set(vals)
        )
        old_batches = {picking: picking.batch_id for picking in self}
        old_plans = self.batch_outgoing_id
        res = super().write(vals)
        if sync:
            self._sync_batch_outgoing(vals, old_batches, old_plans, keep_ids)
        old_open_batches._keep_open_for_planned_pickings(old_states)
        return res

    def _sync_batch_outgoing(self, vals, old_batches, old_plans, keep_ids):
        if "batch_outgoing_id" in vals:
            self._set_batch_outgoing(self.batch_outgoing_id, old_batches=old_plans)
            return
        if keep_ids:
            # Batches set by Odoo core while validating (auto batch of the
            # backorders) do not plan the truck of the whole order
            return
        # A delivery order put in a batch by hand (or created by a pull rule
        # and grouped as usual) plans its whole group in that batch. Waves
        # group operations, not trucks.
        for picking in self.filtered(
            lambda picking: picking.picking_type_code == "outgoing"
            and picking.state not in ("done", "cancel")
        ):
            old = old_batches[picking]
            if picking.batch_id and not picking.batch_id.is_wave:
                picking._set_batch_outgoing(picking.batch_id)
            elif not picking.batch_id and old and not old.is_wave:
                picking._get_batch_outgoing_siblings().filtered(
                    lambda sibling, old=old: sibling.batch_outgoing_id == old
                ).with_context(skip_batch_outgoing_sync=True).write(
                    {"batch_outgoing_id": False}
                )

    def button_validate(self):
        return super(
            StockPicking, self.with_context(keep_batch_outgoing_picking_ids=self.ids)
        ).button_validate()

    def _create_backorder(self, backorder_moves=None):
        backorders = super()._create_backorder(backorder_moves=backorder_moves)
        # The rest of a preparation still goes in the same truck. A delivery
        # order not shipped with its batch is planned again by hand.
        for backorder in backorders.filtered(
            lambda picking: picking.picking_type_code != "outgoing"
        ):
            batch = backorder.backorder_id.batch_outgoing_id
            if batch.state in OPEN_BATCH_STATES:
                backorder.with_context(
                    skip_batch_outgoing_sync=True
                ).batch_outgoing_id = batch
        return backorders
