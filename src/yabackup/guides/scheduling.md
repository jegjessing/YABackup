# Scheduling backups
<!-- level: Intermediate; order: 22; keywords: schedule, timer, systemd, automatic, daily, hourly, oncalendar, linger, missed -->

Scheduled jobs run as **systemd user timers**. They run even when the
YABackup window is closed.

## Setting it up

Edit the job, open **Schedule**, tick **Run this job automatically** and pick
a preset. *Next run* shows when it will run first.

- **Catch up on missed runs**: if the computer was off or asleep at the
  scheduled time, the backup runs shortly after it starts again. Keep this on
  for laptops.
- **Random delay**: spreads the start time a bit, useful when several
  computers back up to the same NAS.

## Custom times

The *Expression* field uses systemd's calendar format:

| Expression | Meaning |
| --- | --- |
| `hourly` | every hour |
| `daily` | every day at midnight |
| `*-*-* 12:30:00` | every day at 12:30 |
| `*-*-* 00/6:00:00` | every 6 hours |
| `Mon..Fri *-*-* 18:00:00` | weekdays at 18:00 |
| `Sun *-*-* 03:00:00` | Sundays at 03:00 |
| `*-*-01 04:00:00` | the 1st of every month at 04:00 |

An invalid expression is shown in red.

## When does it run?

User timers run while you are **logged in**. To let them run while you are
logged out (for example on a desktop that stays on), run once in a terminal:

```
loginctl enable-linger $USER
```

## Checking from a terminal

```
systemctl --user list-timers 'yabackup-*'
journalctl --user -u 'yabackup-*' --since today
```

Every scheduled run also appears on the **History** page, marked *schedule*.

## Passwords and scheduled runs

The repository password comes from your desktop keyring. If the keyring is
locked (for example right after boot, before you log in), a scheduled run
fails with a keyring error and runs again at the next scheduled time. See
[Troubleshooting](guide:troubleshooting).
