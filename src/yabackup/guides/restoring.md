# Restoring files
<!-- level: Beginner; order: 4; keywords: restore, recover, get back, deleted, lost, file, folder, snapshot -->

## Find the right snapshot

1. Open **Snapshots & Restore** and choose the repository.
2. Optionally pick a **Job** to show only its snapshots.
3. Click a snapshot. Its files appear on the right; expand folders to look
   inside.

Looking for an older version of a file? Click older snapshots until you find
it. **Compare two** (select two snapshots with Ctrl) shows which files were
added, removed or changed between them.

## Choose what to restore

- **One file or a few folders**: tick them in the file list.
- **Everything**: tick nothing.

Ticking a folder includes everything inside it.

## Restore

Click **Restore…** and choose:

- **Into another folder** (safest): the files are restored with their full
  path inside that folder, for example
  `~/restore-1a2b3c4d/home/me/Documents/report.odt`. Copy what you need from
  there. On Windows the drive letter becomes the first folder, for example
  `restore-1a2b3c4d\C\Users\me\Documents\report.odt`.
- **Original location**: files go back where they came from (on Windows to
  the drive they were backed up from).

On Windows the snapshot browser shows each drive as a top folder (`C`, `D`).

*Existing files* decides what happens when a file already exists:

| Choice | Use when |
| --- | --- |
| Replace files that differ | normal restore |
| Replace only if the backup copy is newer | rarely needed |
| Never replace existing files | you only want missing files back |
| Always replace | you want everything exactly as in the snapshot |

Tick **Dry run** first if you are unsure; it shows what would happen.

## Restoring on a new computer

Install YABackup, add the repository with **Connect to an existing
repository**, same location and the **same password**. All snapshots appear
and you can restore as above.
