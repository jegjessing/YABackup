# Keeping old snapshots: retention explained
<!-- level: Intermediate; order: 21; keywords: retention, forget, prune, keep, daily, weekly, monthly, old snapshots, space -->

Without retention, every snapshot is kept forever. That is safe but the
repository slowly grows. A retention policy removes old snapshots by rules.

## How the rules work

Each rule *keeps* snapshots. A snapshot survives if **any** rule keeps it.

- **Last**: the newest N snapshots.
- **Hourly / Daily / Weekly / Monthly / Yearly**: for the last N hours, days,
  weeks, months or years that have snapshots, keep the newest one of each.
- **Keep all within**: everything newer than a duration, for example `30d`,
  `6m` or `1y6m`.

### Example

*Daily 7, Weekly 4, Monthly 12* keeps:

- one snapshot for each of the last 7 days,
- one for each of the last 4 weeks,
- one for each of the last 12 months.

That is at most 23 snapshots, yet you can go back a whole year.

## Pruning

Removing a snapshot only deletes its *index*. The data it used is freed by
**pruning**. Tick *Prune unreferenced data afterwards* to do that
automatically; it takes longer, so on slow cloud storage you may prefer to
run **Repositories → Prune** once a month instead.

## Safety

- Rules only affect snapshots **made by this job**. Other jobs and other
  computers in the same repository are not touched.
- Use **Preview what would be removed…** before enabling.
- A policy that keeps nothing is refused.
- On an *append-only* REST server, deleting is not allowed; leave retention
  off there (see [Synology REST server](guide:synology-rest-server)).
