# Cloud storage: Backblaze B2, S3, Wasabi, MinIO
<!-- level: Intermediate; order: 13; keywords: cloud, b2, backblaze, s3, aws, wasabi, minio, bucket, keys, off-site -->

Cloud storage is the easy way to keep one copy off-site. Your data is
encrypted before it leaves your computer, so the provider cannot read it.

## Backblaze B2

1. Create an account at backblaze.com and create a **private bucket**.
2. Under **Application Keys**, create a key limited to that bucket. Note the
   *keyID* and the *applicationKey*; the key is shown only once.
3. In YABackup you have two choices:
   - **S3 compatible** (recommended by restic's documentation for B2):
     endpoint is the *S3 endpoint* shown on the bucket page (for example
     `s3.eu-central-003.backblazeb2.com`), bucket name, *Access key ID* = keyID,
     *Secret access key* = applicationKey.
   - **Backblaze B2**: bucket name, Key ID and Application key.

## Amazon S3

1. Create a bucket (keep *Block all public access* on).
2. Create an IAM user with access to only that bucket and make an access key.
3. In YABackup: **S3 compatible**, leave the endpoint empty (or
   `s3.amazonaws.com`), fill in bucket, region, access key ID and secret key.

## Wasabi, MinIO and other S3-compatible services

Same as Amazon S3, but enter the provider's endpoint, for example
`s3.eu-central-1.wasabisys.com`, or for MinIO on your network
`http://minio.local:9000`.

## Costs to keep in mind

- Storage is billed per GB per month.
- Some providers charge for downloads (restores) or have minimum storage
  durations. Check before you choose.
- Pruning old snapshots rewrites some data; with providers that charge for
  early deletion, prune less often (for example monthly).

## Upload speed

The first upload can take days on a slow line. Set an **Upload limit** on the
repository so your internet stays usable, and let the schedule continue where
it left off: restic never re-uploads data it already stored.
