# Glossary
<!-- level: Beginner; order: 99; keywords: glossary, words, terms, meaning, what is -->

**Append-only**: a server mode that allows adding backups but not deleting
them. Protects against ransomware.

**Backend**: the kind of storage a repository uses (local folder, SFTP, S3, ...).

**Bucket**: a storage container at a cloud provider, like a top-level folder.

**Check**: verifying a repository's integrity.

**Deduplication**: storing identical pieces of data only once, even across
files, snapshots and computers.

**Dry run**: showing what an action would do without doing it.

**Exclude pattern**: a rule that skips files or folders.

**Forget**: removing a snapshot from the list. The data is freed by *prune*.

**Job**: YABackup's settings for one backup: what, where, when, how long.

**Keyring**: the system's secure password store (KWallet or GNOME Keyring on
Linux, Keychain on macOS, Credential Manager on Windows).

**Off-site**: in another building, so one disaster does not destroy both the
original and the backup.

**Prune**: deleting data that no snapshot uses anymore, to free space.

**Repository**: the storage place where restic keeps encrypted backups.

**REST server**: restic's own small server program for storing repositories.

**restic**: the open source backup program that YABackup controls.

**Retention policy**: rules for which old snapshots to keep.

**SFTP**: file transfer over SSH, supported by most servers and NAS devices.

**Snapshot**: one backup run; a complete, browsable picture of your files at
that moment.

**SSH key**: a pair of files that lets a computer log in to a server without
a password.

**systemd timer**: the Linux mechanism YABackup uses to run scheduled backups
(on macOS launchd, on Windows Task Scheduler).
