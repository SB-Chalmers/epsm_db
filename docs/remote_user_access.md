# Database access for registered readers

The national lake `epsm_lake` runs on a private PostgreSQL server. Readers reach
it over [Tailscale](https://tailscale.com) with their own PostgreSQL account. They
do not need a Linux account or SSH keys on the server.

## Request access

Ask the EPSM maintainers for a reader account. Chalmers staff and students give
their CID; the account name is always that CID. The maintainers register it and
you receive an email with:

1. Tailscale instructions. Install Tailscale, sign in to your own account, and
   accept the device share in the email if you do not already have access. Your
   Tailscale login can differ from your CID.
2. A one-time HTTPS link, valid for 24 hours, where you choose your database
   password (12 to 256 characters). The password is never emailed or shown again.

After you set the password, the confirmation page and a second email give the
connection fields:

| Field | Value |
|---|---|
| Host | The lake's private Tailscale host name, from the email |
| Port | The lake's port, from the email |
| Database | `epsm_lake` |
| Username | Your CID |
| Password | The password you chose |
| PostgreSQL SSL mode | Disable; Tailscale encrypts the connection |

Use the full host name from the email and keep Tailscale connected while you use
QGIS or Python. The SSL setting applies only to that private host name; never
reuse it for a public address. Registration gives database access only, not
access to any private GitHub repository. Install `epsm_db` in your own Python
environment. [GIS lake access](gis_lake_access.md) shows the QGIS and Python
connection settings.

If the link has expired or you have forgotten the password, ask the maintainers
for a reset; you then receive a fresh link.

## What a reader account can do

Accounts inherit the `ubem_readonly` group plus the two catalogue metadata reads
the Python API needs. They can read every granted `gis` and `mart` view in the
database. They cannot write, administer roles, or reach the server's operating
system. Each account allows up to 20 simultaneous connections, because QGIS keeps
several connections open while browsing.

Source import completion does not mean a processed dataset is accepted or
published. Check `gis.publication_status` before treating contents as
analysis-ready.

## QGIS mapping layers

Refresh the PostgreSQL connection in the Browser panel, then expand **qgis**.
Drag **footprints** onto the map for building polygons, or **component_heights**
for component polygons with height attributes already joined. The geometry column
is `geom`, declared as 2D MultiPolygon in EPSG:3006 (SWEREF 99 TM). No manual
geometry type, CRS or feature-ID selection is needed with the normal QGIS
defaults.

The first attribute, `fid`, encodes both dataset and building or component
identity as a JSON array string. It is stable and unique by the underlying source
keys. QGIS uses this first attribute automatically for a view.
`component_heights` keeps components without height evidence, with NULL heights
and `height_record_available=false`. Heights are attributes in metres; the map
geometry is 2D. Original geometries remain available in `mart` and `stock`.

The views are live projections over the `mart` views. They do not copy national
geometry or imply that processing is complete.

References: [QGIS view identifiers](https://docs.qgis.org/3.44/en/docs/user_manual/managing_data_source/opening_data.html),
[PostGIS geometry metadata](https://postgis.net/docs/using_postgis_dbmanagement.html#geometry_columns).

## For server administrators

`scripts/manage_db_access.py` installs and runs the registration service on the
database server. Run it as root from the server's checkout:

```sh
sudo python3 /path/to/epsm_db/scripts/manage_db_access.py setup     # once
sudo python3 /path/to/epsm_db/scripts/manage_db_access.py check     # readiness
sudo python3 /path/to/epsm_db/scripts/manage_db_access.py register CID
sudo python3 /path/to/epsm_db/scripts/manage_db_access.py reset CID
sudo python3 /path/to/epsm_db/scripts/manage_db_access.py disable CID
sudo python3 /path/to/epsm_db/scripts/manage_db_access.py mapping   # QGIS views
```

The service is a small Flask/Gunicorn application run by a non-login service
account. It is published only inside the tailnet with Tailscale Serve (HTTPS for
the password page and TCP for PostgreSQL) and refuses to run behind a public
Funnel route. The web service holds no administrative privileges: it calls one
owner-controlled activation function that checks the token, its expiry and the
role's state. Only a SHA-256 digest of each invitation token is stored, and
PostgreSQL keeps only the SCRAM verifier of the chosen password.

Share recipients need TCP 443 and the PostgreSQL port in the tailnet policy.
Disabling a PostgreSQL account does not revoke its Tailscale share: remove the
share separately. Treat device-share links and saved invitation drafts as secrets.

For another installation, run `sql/access/qgis.sql` as the database owner, in a
transaction, after creating the standard `mart` views and the `ubem_readonly`
group. To give an existing group access to a newly published lake, run
`epsm-db grant ubem_readonly`.

The deployment's host names, policy, mail set-up and operating notes are kept
with the server administrators, not in this public repository.

References: [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve),
[device sharing](https://tailscale.com/docs/features/sharing).
