# Vessant Lab Hub plans and limits

This page lists what each Lab Hub plan includes and the technical limits that apply to every organization. Limits are checked when an action is attempted. Nothing that already exists is removed when an organization moves to a smaller plan.

## Plan comparison

| Limit | Bench | Lab | Institute |
| --- | --- | --- | --- |
| Members | 5 | 40 | 500 |
| Instruments | 3 | 25 | 200 |
| Workspaces | 1 | 6 | 60 |
| Included storage | 100 GB | 2 TB | 30 TB |
| Single sign-on | No | Yes | Yes |
| Legal hold | No | No | Yes |

## Plan terms

### Bench

The plan is billed monthly by card. It can be cancelled at the end of any month without a notice period. Months that were paid for but not used are not refunded.

### Lab

The plan is billed monthly or yearly, by card or by invoice. Cancellation requires a notice period of 30 days.

### Institute

The plan is billed yearly by invoice. Cancellation requires a notice period of 90 days. Terms that differ from this page are written into the order form and take precedence.

## Trial

New organizations start with a 21-day trial that has the limits of the Lab plan. When the trial ends without a plan being chosen, the organization becomes read-only and its data is kept for a further 35 days.

## Storage beyond the included amount

Storage above the included amount is billed per GB each month. Lab Hub never blocks an upload because of storage, so that no measurement is lost over a billing question. Owners receive a notice when 80 percent of the included storage is in use.

## API rate limits

Rate limits apply per API key and are the same on every plan.

| Endpoint group | Requests per minute |
| --- | --- |
| Reading runs and projects | 300 |
| Uploading files | 60 |
| Search | 90 |
| Audit trail export | 4 |

A request above the limit is answered with status 429 and a header that says how many seconds to wait.

## Other limits

- Runs
  - A run can contain up to 2000 files.
  - A run note can be up to 20000 characters long.
- Projects
  - A project can define up to 40 metadata fields.
  - A project name can be up to 80 characters long.
- Search
  - A search returns at most 1000 results.
