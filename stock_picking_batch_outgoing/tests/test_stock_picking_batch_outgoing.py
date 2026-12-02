# Copyright 2024 Tecnativa - Sergio Teruel
# Copyright 2024-2026 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.tests import Form, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged("post_install", "-at_install")
class TestStockPickingBatchOutgoing(BaseCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Two steps delivery: the delivery order is pushed when the pick is done
        cls.warehouse = cls.env["stock.warehouse"].create(
            {"name": "Test warehouse", "code": "TWH", "delivery_steps": "pick_ship"}
        )
        cls.customer_location = cls.env.ref("stock.stock_location_customers")
        cls.partner = cls.env["res.partner"].create({"name": "Customer A"})
        cls.partner_b = cls.env["res.partner"].create({"name": "Customer B"})
        cls.product = cls.env["product.product"].create(
            {"name": "Product A", "is_storable": True}
        )
        cls.env["stock.quant"]._update_available_quantity(
            cls.product, cls.warehouse.lot_stock_id, 100.0
        )
        cls.batch = cls.env["stock.picking.batch"].create({"description": "Route 1"})
        cls.batch_2 = cls.env["stock.picking.batch"].create({"description": "Route 2"})

    def _procure(self, partner, qty=10.0):
        """Ask the warehouse for a delivery to the customer, as a sale order
        does, and return the procurement group."""
        group = self.env["procurement.group"].create(
            {"name": partner.name, "partner_id": partner.id}
        )
        self.env["procurement.group"].run(
            [
                self.env["procurement.group"].Procurement(
                    self.product,
                    qty,
                    self.product.uom_id,
                    self.customer_location,
                    partner.name,
                    partner.name,
                    self.env.company,
                    {"group_id": group, "warehouse_id": self.warehouse},
                )
            ]
        )
        return group

    def _pickings(self, group, picking_type):
        return self.env["stock.picking"].search(
            [("group_id", "=", group.id), ("picking_type_id", "=", picking_type.id)]
        )

    def _validate(self, picking, qty=None):
        picking.action_assign()
        if qty is not None:
            picking.move_ids.quantity = qty
        picking.move_ids.picked = True
        action = picking.button_validate()
        if isinstance(action, dict) and action.get("res_model"):
            wizard = Form(
                self.env[action["res_model"]].with_context(**action["context"])
            ).save()
            wizard.process()

    def _plan(self, picking, batch):
        with Form(picking) as picking_form:
            picking_form.batch_outgoing_id = batch

    def test_delivery_created_in_planned_batch(self):
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        self.assertFalse(self._pickings(group, self.warehouse.out_type_id))
        self._plan(pick, self.batch)
        self.assertEqual(self.batch.planned_picking_ids, pick)
        self._validate(pick)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        self.assertEqual(delivery.batch_outgoing_id, self.batch)
        self.assertEqual(delivery.batch_id, self.batch)
        self.assertEqual(self.batch.planned_picking_ids, pick | delivery)

    def test_whole_group_planned(self):
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        # Another open transfer of the same order (e.g. another preparation)
        other = pick.copy({"group_id": group.id})
        other.action_confirm()
        self._plan(pick, self.batch)
        self.assertEqual(other.batch_outgoing_id, self.batch)
        self._plan(other, self.batch_2)
        self.assertEqual(pick.batch_outgoing_id, self.batch_2)

    def test_preparation_backorder_keeps_plan(self):
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        self._plan(pick, self.batch)
        self._validate(pick, qty=4.0)
        backorder = pick.backorder_ids
        self.assertEqual(backorder.batch_outgoing_id, self.batch)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        self.assertEqual(delivery.batch_id, self.batch)
        # The rest goes to the same delivery order, still in the batch
        self._validate(backorder)
        self.assertEqual(self._pickings(group, self.warehouse.out_type_id), delivery)
        self.assertEqual(delivery.move_ids.product_uom_qty, 10.0)
        self.assertEqual(delivery.batch_id, self.batch)

    def test_delivery_validated_alone_stays_in_batch(self):
        group = self._procure(self.partner)
        group_b = self._procure(self.partner_b)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        pick_b = self._pickings(group_b, self.warehouse.pick_type_id)
        self._plan(pick, self.batch)
        self._plan(pick_b, self.batch)
        self._validate(pick)
        self._validate(pick_b)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        delivery_b = self._pickings(group_b, self.warehouse.out_type_id)
        self.assertEqual(self.batch.picking_ids, delivery | delivery_b)
        self._validate(delivery)
        self.assertEqual(delivery.state, "done")
        self.assertEqual(delivery.batch_id, self.batch)
        self.assertNotEqual(self.batch.state, "done")
        self._validate(delivery_b)
        self.assertEqual(self.batch.state, "done")

    def test_delivery_backorder_not_planned(self):
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        self._plan(pick, self.batch)
        self._validate(pick)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        self._validate(delivery, qty=6.0)
        self.assertEqual(delivery.batch_id, self.batch)
        backorder = delivery.backorder_ids
        self.assertFalse(backorder.batch_outgoing_id)
        # Odoo core may auto batch it, but not in the batch already loaded
        self.assertNotEqual(backorder.batch_id, self.batch)

    def test_delivery_added_to_batch_by_hand(self):
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        self._validate(pick, qty=4.0)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        backorder = pick.backorder_ids
        wizard = Form(
            self.env["stock.picking.to.batch"].with_context(active_ids=delivery.ids)
        )
        wizard.mode = "existing"
        wizard.batch_id = self.batch
        wizard.save().attach_pickings()
        self.assertEqual(delivery.batch_outgoing_id, self.batch)
        self.assertEqual(backorder.batch_outgoing_id, self.batch)
        delivery.batch_id = False
        self.assertFalse(backorder.batch_outgoing_id)

    def test_batch_waits_for_planned_deliveries(self):
        group = self._procure(self.partner)
        group_b = self._procure(self.partner_b)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        pick_b = self._pickings(group_b, self.warehouse.pick_type_id)
        self._plan(pick, self.batch)
        self._plan(pick_b, self.batch)
        self._validate(pick)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        self.batch.action_confirm()
        # The only delivery order is shipped while the other order is still
        # being prepared: the truck has not left
        self._validate(delivery)
        self.assertEqual(self.batch.state, "in_progress")
        self._validate(pick_b)
        delivery_b = self._pickings(group_b, self.warehouse.out_type_id)
        self.assertEqual(delivery_b.batch_id, self.batch)
        self._validate(delivery_b)
        self.assertEqual(self.batch.state, "done")

    def test_delivery_moved_to_another_batch(self):
        group = self._procure(self.partner)
        group_b = self._procure(self.partner_b)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        pick_b = self._pickings(group_b, self.warehouse.pick_type_id)
        self._plan(pick, self.batch)
        self._plan(pick_b, self.batch)
        self._validate(pick)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        self.batch.action_confirm()
        self._plan(delivery, self.batch_2)
        self.assertEqual(delivery.batch_id, self.batch_2)
        self.assertEqual(pick.batch_outgoing_id, self.batch_2)
        # Odoo core cancels a batch left empty, but customer B still goes in it
        self.assertEqual(self.batch.state, "in_progress")
        self._plan(pick_b, self.env["stock.picking.batch"])
        self.assertFalse(self.batch.planned_picking_ids)

    def test_unplanned_delivery_leaves_batch(self):
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        self._plan(pick, self.batch)
        self._validate(pick, qty=4.0)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        self.assertEqual(delivery.batch_id, self.batch)
        self._plan(pick.backorder_ids, self.env["stock.picking.batch"])
        self.assertFalse(delivery.batch_outgoing_id)
        self.assertFalse(delivery.batch_id)

    def test_wave_does_not_plan(self):
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        self._validate(pick)
        delivery = self._pickings(group, self.warehouse.out_type_id)
        delivery.action_assign()
        planned = delivery.batch_outgoing_id
        delivery.move_line_ids._add_to_wave()
        self.assertTrue(delivery.batch_id.is_wave)
        self.assertEqual(delivery.batch_outgoing_id, planned)
        self.assertEqual(pick.batch_outgoing_id, planned)

    def _create_picking(self, picking_type, group, location, location_dest):
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": picking_type.id,
                "partner_id": group.partner_id.id,
                "group_id": group.id,
                "location_id": location.id,
                "location_dest_id": location_dest.id,
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "name": self.product.name,
                            "product_id": self.product.id,
                            "product_uom_qty": 2.0,
                            "product_uom": self.product.uom_id.id,
                            "location_id": location.id,
                            "location_dest_id": location_dest.id,
                            "group_id": group.id,
                        },
                    )
                ],
            }
        )
        picking.action_confirm()
        return picking

    def test_delivery_of_another_outgoing_type(self):
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        self._plan(pick, self.batch)
        self._validate(pick)
        self.assertEqual(self.batch.picking_type_id, self.warehouse.out_type_id)
        # A delivery straight from stock of another outgoing type, same truck
        other_type = self.warehouse.out_type_id.copy({"sequence_code": "OUT2"})
        group_b = self.env["procurement.group"].create(
            {"name": "B", "partner_id": self.partner_b.id}
        )
        delivery_b = self._create_picking(
            other_type, group_b, self.warehouse.lot_stock_id, self.customer_location
        )
        self._plan(delivery_b, self.batch)
        self.assertEqual(delivery_b.batch_id, self.batch)

    def test_reception_step_not_planned(self):
        self.warehouse.reception_steps = "two_steps"
        group = self._procure(self.partner)
        pick = self._pickings(group, self.warehouse.pick_type_id)
        # Goods bought for this order, still to be stored
        store = self._create_picking(
            self.warehouse.store_type_id,
            group,
            self.warehouse.wh_input_stock_loc_id,
            self.warehouse.lot_stock_id,
        )
        self._plan(pick, self.batch)
        self.assertEqual(pick.batch_outgoing_id, self.batch)
        self.assertFalse(store.batch_outgoing_id)
