# Camera roll

The browser sends a JPEG and an optional latitude/longitude pair. A photo
belongs to the access token's subject, not a name taken from the upload.
Keep the submitted bytes for the lifetime of the photo. The download is a
new JPEG made from the decoded pixels; do not copy camera metadata into it.
Store only explicitly submitted coordinates in the catalog. Without an
explicit pair, leave the catalog location unset, even on a geotagged JPEG.
Only the owner can list photos, read either public representation, or delete.

Deletion must commit removal of the original, the downloadable copy and
the catalog location before reporting success. This is a logical deletion
contract on the live volume, not a forensic erasure guarantee.
