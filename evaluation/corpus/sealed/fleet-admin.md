# Calder Fleet administration guide

Calder Fleet is a device-management platform for enrolling devices, rolling out firmware, collecting telemetry and raising alerts. This guide is for organization administrators and covers plans, enrollment, groups, roles, rollouts, alerting and billing.

## Trial plan

The limit is 20 devices. Telemetry is kept for 3 days. A trial lasts 28 days and needs no payment details.

## Team plan

The limit is 350 devices. Telemetry is kept for 60 days. Support requests are handled by email.

## Fleet plan

The limit is 5000 devices. Telemetry is kept for 395 days. Support requests can also be made by phone.

## Enrollment tokens

A device joins an organization by presenting an enrollment token the first time it connects. Each enrollment token can enroll up to 250 devices and stops working 72 hours after it is created. Administrators create tokens in the Fleet Console under Devices > Enrollment.

To revoke an enrollment token before it expires, select it under Devices > Enrollment and choose Revoke. Devices that were already enrolled with the token stay enrolled.

## Device groups

A device belongs to exactly one device group at a time. A device group can hold at most 1200 devices. Rollouts, maintenance windows and alert rules are all applied per device group.

## Roles

Every member of an organization has one of four roles.

- Viewer: can read dashboards, device pages and rollout reports.
- Operator: can start and pause rollouts and acknowledge alerts.
- Admin: can manage members, enrollment tokens, device groups and billing.
- Auditor: can read everything and export the activity log.

## Rollout rings

A rollout moves through three rings in order. Soak time is how long a ring must run without halting before the next ring starts.

| Ring | Share of devices | Soak time |
| --- | --- | --- |
| Canary | 2 percent | 6 hours |
| Early | 15 percent | 18 hours |
| Broad | 83 percent | None |

## Maintenance windows

A maintenance window is the period in which the devices of a group may install firmware. A maintenance window must be at least 2 hours long. Outside its window a device downloads the image but waits to install it.

## Alert rules

An alert rule watches one telemetry metric for one device group. An alert rule fires when its condition has been true for 5 consecutive minutes. Each rule sends its alerts to one or more notification channels.

## Billing

Invoices are issued in euros and are due 21 days after the invoice date. The Billing page lists every invoice of the last two years.

## Activity log

The activity log records every configuration change together with the member who made it. Entries are kept for 400 days and cannot be edited or removed.
