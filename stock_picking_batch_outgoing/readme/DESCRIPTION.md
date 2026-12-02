This module plans on every transfer of a multi-step delivery the batch
transfer its delivery order will leave in (*Batch Outgoing*).

Since 18.0 the delivery steps after the first one are chained with push
rules: the delivery order only exists once the preparation is done, so it
cannot be put in a batch beforehand. With this module the outgoing batch
is set on the preparation transfers instead:

- Setting it on a transfer sets it on every open transfer of the same
  procurement group (the whole sale order goes in one truck).
- Transfers created later by push rules take the outgoing batch of the
  transfers they come from, and a delivery order goes into that batch as
  soon as it is created, while the batch is draft or in progress.
- Backorders of preparations keep it. Backorders of delivery orders do
  not: they are planned again by hand.
- A delivery order validated alone stays in its outgoing batch, so the
  batch keeps the whole load until it is done.
- Adding a delivery order to a batch by hand (as with pull rules) plans
  its whole procurement group in that batch, and taking it out removes
  the plan.

The outgoing batch is shown on the transfer form, list and kanban card,
and the batch form has a button with the planned transfers.
