# Scheduling backups
<!-- level: Intermediate; order: 22; keywords: schedule, timer, systemd, launchd, task scheduler, automatic, daily, hourly, weekly, monthly, oncalendar, linger, missed -->

Scheduled jobs are handed to your operating system's own scheduler, so they
run even when the YABackup window is closed:

| System | Scheduler |
| --- | --- |
| Linux | systemd user timers |
| macOS | launchd agents (`~/Library/LaunchAgents`) |
| Windows | Task Scheduler (folder *YABackup*) |

## Setting it up

Edit the job, open **Schedule**, tick **Run this job automatically** and
choose how often:

- **Every hour**, at a number of minutes past the hour.
- **Every few hours**: every 2, 3, 4, 6, 8 or 12 hours, from a first time of
  the day.
- **Daily** at a time.
- **Weekly** on one or more days, at a time.
- **Monthly** on a day (1–28, so every month has it), at a time.

*Next run* shows when it will run first.

- **Catch up on missed runs**: if the computer was off or asleep at the
  scheduled time, the backup runs shortly after it starts again (on macOS:
  when you log in or the Mac wakes). Keep this on for laptops.
- **Random delay**: starts each run up to this many minutes later, at
  random. Useful when several computers back up to the same NAS.

## Custom times (Linux)

On Linux you can also choose **Custom (systemd OnCalendar)** and type an
expression in systemd's calendar format:

| Expression | Meaning |
| --- | --- |
| `Mon..Fri *-*-* 18:00:00` | weekdays at 18:00 |
| `*-*-1,15 04:00:00` | the 1st and 15th of every month at 04:00 |

An invalid expression is shown in red. A job with a custom expression cannot
be scheduled on macOS or Windows; choose one of the options above there.

## When does it run?

Scheduled jobs run while you are **logged in** to your user account.

- **Linux**: to let timers run while you are logged out (for example on a
  desktop that stays on), run once in a terminal:
  `loginctl enable-linger $USER`
- **macOS**: launchd runs a job missed during sleep when the Mac wakes. With
  *catch up* on, the job also checks at login whether it missed a run while
  the Mac was off.
- **Windows**: tasks run only while you are logged on, so no password needs
  to be stored. They also run on battery power.

## Checking it

Every scheduled run appears on the **History** page, marked *schedule*.

Linux:

```
systemctl --user list-timers 'yabackup-*'
journalctl --user -u 'yabackup-*' --since today
```

macOS (Terminal): `launchctl list | grep yabackup`. The output of each run is
in `~/Library/Application Support/YABackup/logs/`.

Windows: open **Task Scheduler** and look in the *YABackup* folder; it shows
the last and next run times.

## Passwords and scheduled runs

The repository password comes from your system keyring (see
[Security](guide:security)). If the keyring is locked (for example right
after boot, before you log in), a scheduled run fails with a keyring error and
runs again at the next scheduled time. See
[Troubleshooting](guide:troubleshooting).
