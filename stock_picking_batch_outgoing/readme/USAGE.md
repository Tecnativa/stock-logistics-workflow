1. Create the batch transfers of the day for the delivery orders (for
   example one per truck route), in draft.
2. In the list of transfers to prepare, show the column *Batch Outgoing*,
   select the transfers and set the batch in the column (multi-edit), or
   set it on the transfer form.
3. The *Planned* button of the batch lists the transfers of every step
   planned in it.
4. When a preparation is validated, its delivery order is created in that
   batch.
5. The batch stays open while transfers planned in it have not created
   their delivery orders yet, even if every delivery order already in it is
   done or was moved to another batch.

Changing the batch of any transfer of an order moves the whole order: its
open transfers, its preparations already done and its delivery orders.
Delivery orders of other outgoing operation types go in the same batch.
The internal steps of a receipt (from the input location to stock) are not
planned, even when they bring goods bought for the order. A wave does not
change the planned batch. A delivery order that is a backorder of a
shipped one is not planned again: plan it by hand.
