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

```
browser / Postman --loopback:8784--> web (NGINX, static files)
                                      | front network: /oidc -> app:8091
                                      |                /api  -> app:8080
                                      v
                             app (C++ API + fixture issuer)
                                | API -> 127.0.0.1:8091 introspection
                                | private back network: subject + media
                                v
                             storage:8090 -> media volume -> SQLite
```

The development issuer is not a production identity provider. The client
uses the authorization-code flow with S256, a fixed callback and single-use
state. The browser verifies the ID token signature, issuer, audience, time
and nonce. The API accepts only an opaque access token introspected over
loopback; it checks activity, issuer, API audience, lifetime, scope and
subject. No browser subject header goes to storage. Storage trusts the
private app network, not callers on the public proxy; every object lookup
and deletion uses both subject and ID. A Docker administrator is trusted.

The camera and companion workstation origins are `http://127.0.0.1:8784`
and `http://127.0.0.1:8785`. The latter may use the photo API with an
explicit bearer token, not ambient credentials. Only the former hosts sign-in.
NGINX handles OPTIONS without introspection; actual requests still go to
the API. NGINX allows 1152 KiB on the wire, connects within 3 seconds
and gives the upstream 20 seconds between reads/writes. The app allows
1 MiB per JPEG, at most 4096 pixels per side and 4,000,000 pixels total,
and caps a newly encoded download at 2 MiB. Check the header dimensions
before allocating pixels; require a successful full decode. The declared
type must be `image/jpeg`. Camera metadata is opaque, not a location parser
input; malformed metadata and a decoder crash are different observations.

Original bytes (including any EXIF) and catalog GPS pass through NGINX and
the app to storage; the image decoder sees the original but does not copy
application metadata into the new JPEG. The original, derivative and catalog
location are SQLite values on a volume mounted only by storage. The API
returns the derivative, never the original. Catalog coordinates go to the
owner in JSON but not into the derivative. No scheduled expiry: retain
until the owner's delete, or until the operator discards the volume. There
is no recycle bin, backup service, thumbnail cache or file-name-based media
route. Already-downloaded client copies are outside the deletion contract.
