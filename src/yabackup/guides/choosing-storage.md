# Choosing where to store backups
<!-- level: Beginner; order: 3; keywords: storage, backend, where, usb, nas, cloud, sftp, s3, b2, rest -->

| Storage | Good for | Things to know |
| --- | --- | --- |
| **Local folder / USB disk** | Getting started, fast restores | Keep the disk away from the computer when not in use; it is not off-site. |
| **SFTP (SSH server, NAS)** | A NAS at home, a Linux server | Needs SSH key login. See [Synology via SFTP](guide:synology-sftp). |
| **REST server** | A NAS or server you control | Fastest option for a NAS, can be made *append-only* against ransomware. See [Synology REST server](guide:synology-rest-server). |
| **S3 compatible** | Amazon S3, Wasabi, MinIO, Backblaze (S3 API) | Costs money per GB stored; check prices for downloading too. |
| **Backblaze B2** | Cheap off-site storage | See [Cloud storage](guide:cloud-storage). |
| **Azure / Google Cloud** | If you already use them | Needs keys from their consoles. |
| **rclone** | OneDrive, Google Drive, Dropbox and 40+ others | Needs the separate rclone program. See [rclone remotes](guide:rclone). |

## A simple, solid setup

1. **At home:** a NAS or USB disk, backed up every day or every hour.
2. **Off-site:** a cloud repository, backed up every day or every week.

Both jobs can back up the same folders. They are independent, so if one
storage fails the other still has everything.

## How much space do I need?

Plan for roughly the size of the folders you back up, plus 20–50% for history.
After a few backups, **Repositories → Statistics** shows the real numbers.
