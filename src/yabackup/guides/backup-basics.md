# Backup basics: how this works
<!-- level: Beginner; order: 2; keywords: concepts, repository, snapshot, dedup, deduplication, encryption, compression, 3-2-1 -->

## The words you will see

- **Repository**: the storage place for your backups. One repository can hold
  backups from many jobs and many computers.
- **Snapshot**: one backup run. It is a full picture of your selected folders
  at that moment. You can browse and restore any snapshot.
- **Job**: your settings for a backup: which folders, which repository, what
  to skip, when to run and how long to keep old snapshots.

## Every snapshot is complete, but small

Each snapshot looks like a full copy, yet only new or changed data is stored.
Files are cut into pieces, and a piece that is already in the repository is
never stored again. This is called **deduplication**. It also works across
computers and across renamed or moved files.

So keeping 30 daily snapshots of a 100 GB folder does not take 3 TB. It takes
100 GB plus whatever actually changed.

## Encryption

Everything in the repository is encrypted on your computer before it leaves
(AES-256). The storage provider, your NAS or a thief with your USB disk only
sees scrambled data. The price: **if you lose the password, the backup is
gone for good.** YABackup keeps it in your system keyring, but you should
also keep a copy on paper or in a password manager.

## Compression

Data is compressed before it is stored. Text and documents shrink a lot;
photos and videos are already compressed and barely change. The *Auto*
setting is a good choice for almost everyone.

## The 3-2-1 rule

A common rule of thumb for important data:

- **3** copies of your data (the original plus two backups),
- on **2** different kinds of storage,
- **1** of them in another place (off-site), so a fire or burglary does not
  take everything.

With YABackup: one job to a USB disk or NAS at home, and a second job with the
same folders to cloud storage.

## What a backup does not protect against

- Files you never selected.
- A backup that silently stopped running. Check **History** now and then, or
  keep notifications on.
- A forgotten password.

Next: [Choosing where to store backups](guide:choosing-storage).
