# Excluding files: patterns that work
<!-- level: Beginner; order: 20; keywords: exclude, exclusion, pattern, skip, ignore, cache, node_modules, glob, dry run -->

Skipping junk makes backups faster and smaller.

## The easy way: untick it

On the job's **What** tab, expand a folder you back up and untick any folder
or file inside it you don't want. Tick it again to bring it back. Unticked
items are listed by their full path on the **Exclusions** tab. Delete a line
there and the item is ticked again; add a full path there and it is unticked.

## Patterns

For rules that apply everywhere, such as "every `.tmp` file", write patterns
in the job's **Exclusions** tab, one per line.

## Test first with a dry run

Click **Dry run…** in the job editor. Choose **Excluded** in the *Show* list
to see exactly what your patterns skip, and **New and changed** to see what
would be uploaded. Nothing is changed by a dry run.

## How patterns work

- `*` matches any characters inside one folder or file name.
- `**` matches any number of folders.
- A pattern **without** a `/` matches that name anywhere: `*.tmp` skips every
  `.tmp` file in every folder.
- A pattern **starting with** `/` is a full path: `/home/me/Downloads` skips
  exactly that folder.

## Useful examples

| Pattern | Skips |
| --- | --- |
| `*.tmp` | temporary files everywhere |
| `**/node_modules` | JavaScript dependency folders |
| `**/.cache` | application caches in any folder |
| `**/__pycache__` | Python byte code |
| `/home/me/Downloads` | your Downloads folder |
| `*.iso` | disk images |
| `**/.local/share/Trash` | the desktop trash |
| `**/Steam/steamapps` | installed games (easy to download again) |

## Other options in the tab

- **Skip folders containing**: put an empty file called `.nobackup` in any
  folder you want skipped, then enter `.nobackup` here.
- **Skip files larger than**: for example `2G` skips huge files such as
  virtual machine disks.
- **Skip cache folders**: folders marked as caches by programs (with a
  `CACHEDIR.TAG` file) are skipped. Leave this on.
- **Stay on one file system**: do not descend into other mounted disks, such
  as a USB stick mounted inside your home folder.
