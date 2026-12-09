# Synology REST server (fast, ransomware resistant)
<!-- level: Advanced; order: 12; keywords: synology, rest, rest-server, docker, container manager, append-only, ransomware, compose -->

restic's own server, *rest-server*, runs in a container on the NAS. It is
faster than SFTP, needs no SSH keys, and can run in **append-only** mode:
your computer can add new backups but cannot delete or change old ones. If
your computer is ever taken over by ransomware, it cannot wipe your backups.

You need **DSM 7.2 or newer** with the **Container Manager** package
(install it from the Package Center).

## 1. Make a folder for the data

In **File Station**, open the shared folder *docker* (Container Manager
creates it) and create **rest-server/data** inside it.

## 2. Create the project

**Container Manager → Project → Create**. Name it *rest-server*, choose the
folder `docker/rest-server`, select **Create docker-compose.yml** and paste:

```
services:
  rest-server:
    image: restic/rest-server:latest
    container_name: rest-server
    restart: unless-stopped
    ports:
      - "8000:8000"
    volumes:
      - /volume1/docker/rest-server/data:/data
    environment:
      OPTIONS: "--append-only --private-repos"
```

Adjust `/volume1` if your shared folder *docker* lives on another volume.
Finish the wizard; the container starts.

What the options do:

- `--append-only`: new backups may be added; nothing can be deleted or changed.
- `--private-repos`: every user only gets access to a folder with their own
  name.

## 3. Create a user

The server refuses everyone until a user exists. Open a terminal into the
container (**Container Manager → Container → rest-server → Terminal**, or as
an administrator over SSH) and run:

```
create_user alice
```

It asks for a password twice. Over SSH the full command is:

```
sudo docker exec -it rest-server create_user alice
```

This password is for the server login. It is separate from the repository
password that encrypts your data.

## 4. Add the repository in YABackup

1. **Repositories → Add…**, storage type **REST server**.
2. Server URL: `http://192.168.1.10:8000/alice/laptop`.
   With `--private-repos`, the path **must start with your user name**. The
   last part (*laptop*) is the repository name; use one per computer.
3. Username / Password: the server login from step 3.
4. Choose **Create a new repository**, set the repository password, **Save**.

## 5. Important: retention with append-only

Because nothing can be deleted, **automatic removal of old snapshots fails**
on an append-only server. In the job, open **Retention** and untick
*Automatically remove old snapshots*.

To clean up now and then, run the forget/prune from a trusted place that has
full access, for example a second rest-server container *without*
`--append-only` that you only start when needed, or restic on the NAS
itself. Many people simply buy enough disk and clean up once a year.

## About HTTP and HTTPS

On your home network plain `http://` is acceptable: your backup data is
already encrypted by restic. The server login itself is sent unencrypted,
though. If the NAS is reachable from the internet, put it behind HTTPS
(for example DSM's reverse proxy with a Let's Encrypt certificate) and use an
`https://` URL.

## Extra protection

Turn on **Snapshot Replication** snapshots for the *docker* shared folder.
Even someone with your NAS admin password then has a hard time destroying
all history.
