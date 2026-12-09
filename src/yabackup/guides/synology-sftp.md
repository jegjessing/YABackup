# Synology NAS via SFTP
<!-- level: Intermediate; order: 10; keywords: synology, nas, sftp, ssh, dsm, path, homes, volume1 -->

SFTP is file transfer over SSH. It is built into the Synology and needs no
extra packages.

## 1. Turn on the services in DSM

1. **Control Panel → File Services → FTP**: in the *SFTP* section, tick
   **Enable SFTP service** (port 22).
2. **Control Panel → User & Group → Advanced**: tick **Enable user home
   service**. This gives every user a private home folder.
3. Make sure your user has read/write permission to the shared folder you
   want to use (**Control Panel → Shared Folder → Edit → Permissions**).

## 2. Set up key login

restic cannot type a password for SFTP. Your computer must log in with an
SSH key instead. Follow [SSH key login](guide:ssh-keys), then come back.

Test it in a terminal. This must list files without asking for a password:

```
sftp alice@192.168.1.10
sftp> ls
sftp> bye
```

(Use your own user name and NAS address.)

## 3. Use the path as SFTP sees it

This is the step that trips up almost everyone. Synology shows SFTP users a
**different folder tree** than a normal SSH login or File Station:

| What you want | Path in File Station / SSH | Path to enter in YABackup |
| --- | --- | --- |
| Your home folder | `/volume1/homes/alice` or `/var/services/homes/alice` | `/home` |
| Another user's home (admins) | `/volume1/homes/bob` | `/homes/bob` |
| A shared folder named *backup* | `/volume1/backup` | `/backup` |

So for a repository in a folder *restic* inside your home, enter
**`/home/restic`**.

You can check by running `sftp alice@nas` and then `ls /` to see the tree SFTP
gives you.

## 4. Add the repository

1. **Repositories → Add…**, storage type **SFTP (SSH server)**.
2. Host: the NAS address (for example `192.168.1.10` or `nas.local`).
3. User: your DSM user. Port: leave empty for 22.
4. Path: as described above, for example `/home/restic`. Use a new or empty
   folder; restic creates it.
5. Choose **Create a new repository at this location**, set a password,
   **Save**.

## Problems?

- *No repository was found at this location*: the path is wrong (see step 3),
  or the repository was never created: edit it, choose **Create a new
  repository**, and save.
- *Permission denied (publickey)*: key login does not work yet; see
  [SSH key login](guide:ssh-keys).
- More in [Troubleshooting](guide:troubleshooting).

Want more speed and protection against ransomware? Look at
[Synology REST server](guide:synology-rest-server).
