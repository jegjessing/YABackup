# rclone remotes (OneDrive, Google Drive, Dropbox, ...)
<!-- level: Intermediate; order: 14; keywords: rclone, onedrive, google drive, dropbox, pcloud, mega, remote -->

restic can store a repository on any service that **rclone** supports.

## 1. Install and configure rclone

Install rclone from your package manager or rclone.org, then run:

```
rclone config
```

Choose **n** (new remote), give it a short name such as `onedrive`, pick the
service and follow the steps. A browser window opens to log in.

Check it works:

```
rclone lsd onedrive:
```

## 2. Add the repository in YABackup

- Storage type: **rclone remote**.
- Remote name: `onedrive` (the name you chose, without the colon).
- Path: a folder for the repository, for example `Backups/restic`.

## Notes

- Consumer cloud drives are slower than real object storage and some have
  daily upload limits. Fine for documents; slow for large photo libraries.
- Do not let the cloud drive's own sync client download the repository folder
  to your computer; exclude it in the sync client.
