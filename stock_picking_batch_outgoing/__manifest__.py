# Copyright 2024 Tecnativa - Sergio Teruel
# Copyright 2024-2026 Tecnativa - Carlos Dauden
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

{
    "name": "Stock picking batch outgoing",
    "summary": "Plan on every transfer of a delivery chain the batch of its "
    "delivery order",
    "version": "18.0.1.1.0",
    "author": "Tecnativa, Odoo Community Association (OCA)",
    "development_status": "Beta",
    "maintainers": ["sergio-teruel", "carlosdauden"],
    "category": "Warehouse Management",
    "depends": ["stock_picking_batch"],
    "website": "https://github.com/OCA/stock-logistics-workflow",
    "data": [
        "views/stock_picking_views.xml",
    ],
    "installable": True,
    "license": "AGPL-3",
}
