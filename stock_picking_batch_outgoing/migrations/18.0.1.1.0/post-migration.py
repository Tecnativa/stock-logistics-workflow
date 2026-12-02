# Copyright 2026 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).


def migrate(cr, version):
    """The field was the batch of the first transfer of the chain (a related
    field). Now it is the batch of the delivery order: delivery orders in a
    batch that is not a wave keep their batch, and the open transfers of their
    procurement group get the batch of its open delivery order."""
    cr.execute("UPDATE stock_picking SET batch_outgoing_id = NULL")
    cr.execute(
        """
        UPDATE stock_picking sp
        SET batch_outgoing_id = sp.batch_id
        FROM stock_picking_type spt, stock_picking_batch spb
        WHERE spt.id = sp.picking_type_id
            AND spt.code = 'outgoing'
            AND spb.id = sp.batch_id
            AND NOT COALESCE(spb.is_wave, FALSE)
        """
    )
    cr.execute(
        """
        WITH open_delivery AS (
            SELECT DISTINCT ON (sp.group_id) sp.group_id, sp.batch_id
            FROM stock_picking sp
            JOIN stock_picking_type spt ON spt.id = sp.picking_type_id
            JOIN stock_picking_batch spb ON spb.id = sp.batch_id
            WHERE spt.code = 'outgoing'
                AND sp.group_id IS NOT NULL
                AND sp.state NOT IN ('done', 'cancel')
                AND spb.state IN ('draft', 'in_progress')
                AND NOT COALESCE(spb.is_wave, FALSE)
            ORDER BY sp.group_id, sp.batch_id
        )
        UPDATE stock_picking sp
        SET batch_outgoing_id = od.batch_id
        FROM open_delivery od, stock_picking_type spt
        WHERE od.group_id = sp.group_id
            AND spt.id = sp.picking_type_id
            AND spt.code = 'internal'
            AND sp.state NOT IN ('done', 'cancel')
        """
    )
