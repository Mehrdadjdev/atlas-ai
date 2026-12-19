# Calder Fleet frequently asked questions

Short answers to the questions that administrators ask most often. Each answer applies to every plan unless it says otherwise.

## Where is telemetry data stored?

It is stored in the region chosen when the organization was created. The region cannot be changed afterwards.

## How long is an invitation link valid?

It expires after 14 days. An administrator can send a new one from the Members page at any time.

## What happens to devices when a trial ends?

They stay enrolled but become read-only until a paid plan is selected. No telemetry is collected from them in the meantime.

## Does Calder Fleet support single sign-on?

Yes, on the Team and Fleet plans. It is not available during a trial.

## How are devices counted for billing?

Each one that sent at least one heartbeat during the calendar month is counted once. Those that stayed offline for the whole month are not counted.

## Who receives the monthly invoice?

It is emailed to the billing contact on the first business day of each month. The billing contact can be changed on the Billing page.

## Can a rollout be undone?

Yes. A rollback installs the previous firmware version on every device that already updated. It can be started up to 9 days after the rollout finished.

## Why is a device shown as stale?

It has not sent a heartbeat for 36 hours. It returns to the online state as soon as the next heartbeat arrives.

## How do I delete a device group?

Move or release every device in it first, then open the group settings and choose Delete group. Only an empty one can be deleted.

## Is there an API rate limit?

Yes. Each key may send 600 requests per minute. Requests above that are rejected until the next minute begins.

## Can I move a device to another organization?

Yes, after it has been released from its current one. Releasing removes it from its device group and ends its billing.

## Must firmware images be signed?

Yes. An unsigned one is rejected when it is uploaded. Signing keys are managed on the Firmware page.
