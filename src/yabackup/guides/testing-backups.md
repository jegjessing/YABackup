# Testing your backups
<!-- level: Beginner; order: 5; keywords: test, check, verify, integrity, drill, trust, corruption -->

Backups fail quietly: a disk slowly breaks, a schedule stops, a folder was
never included. A few minutes of testing now and then catch this.

## Every week: glance at History

Open **History**. The newest runs should be green. Orange (*warning*) means
some files could not be read; click the run to see which.

## Every month: check the repository

On **Repositories**, select the repository and click **Check integrity**. It
verifies that the repository's structure is complete and consistent. It is
quick and does not download your data.

You can also tick *Check repository integrity after each backup* in a job.

## Every few months: verify data

**Verify data (10%)** downloads a random tenth of the stored data and checks
every byte. Different parts are picked each time. On cloud storage this
costs some download traffic.

## Twice a year: a restore drill

1. Pick a few files you care about (a document, a photo).
2. Restore them **into another folder** (see [Restoring files](guide:restoring)).
3. Open them. Do they work?
4. Pretend your computer is gone: could you find the repository password?

If the answer to 4 is *no*, fix that today.
