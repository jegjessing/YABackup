# Getting started: your first backup
<!-- level: Beginner; order: 1; keywords: start, first, setup, new, quick -->

This guide takes you from nothing to a working backup in about ten minutes.

## 1. Make sure restic is ready

YABackup uses a program called **restic** to do the actual backup work. If it
is missing or too old, a red bar appears at the top of the window. Click
**Fix… → Download and install** and wait a moment.

## 2. Decide where the backup goes

A backup on the same disk as your files does not protect you when that disk
dies. Pick something else:

- an **external USB disk** (easiest to start with),
- a **NAS** at home, for example a Synology (see [Synology via SFTP](guide:synology-sftp)),
- **cloud storage** such as Backblaze B2 (see [Cloud storage](guide:cloud-storage)).

Not sure? Read [Choosing where to store backups](guide:choosing-storage).

## 3. Add a repository

A *repository* is the place where restic keeps your backups.

1. Open **Repositories** and click **Add…**.
2. Give it a name, for example *USB disk*.
3. Choose the storage type and fill in the location.
4. Keep **Create a new repository at this location** selected.
5. Choose a **password** and type it twice.
6. Click **Save**. The panel at the bottom says *Repository created* when it worked.

> **Write the password down and keep it somewhere safe.** Everything in the
> repository is encrypted with it. Without it, nobody can restore your files,
> not even you.

## 4. Create a job

A *job* says what to back up and where to.

1. Open **Jobs** and click **New job…**.
2. Give it a name, for example *Home folder*.
3. Pick the repository you just made.
4. Click **Add folder…** and choose the folders to protect (for example your
   Documents and Pictures).
5. Click **Dry run…** to see exactly which files would be backed up. Adjust
   the **Exclusions** tab if it picks up things you do not want.
6. Click **Save**.

## 5. Run it

Select the job and click **Run now**. The first backup takes the longest,
because everything is new. Later backups only send what changed.

## 6. Make it automatic

Edit the job, open the **Schedule** tab, tick **Run this job automatically**
and choose for example *Daily* at 12:30. YABackup hands the schedule to your
system's scheduler (systemd on Linux, launchd on macOS, Task Scheduler on
Windows), so it runs even when YABackup is closed. See
[Scheduling](guide:scheduling).

> **On a Mac**, backing up protected folders such as Documents or Desktop
> needs *Full Disk Access* (see [Troubleshooting](guide:troubleshooting)).

## 7. Check that you can get files back

Open **Snapshots & Restore**, pick the newest snapshot, tick a file and
restore it to another folder. A backup you have never restored from is only
a hope. See [Restoring files](guide:restoring).
