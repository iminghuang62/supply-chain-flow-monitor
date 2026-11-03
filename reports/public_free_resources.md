# Public data and free software verification

Checked 2026-10-25 (America/Los_Angeles).

**Confirmed for the currently implemented project:** its required trade data
are publicly available without a data subscription, and its required Python
runtime, local database, and pinned Python packages are available as free,
open-source software. No paid data feed, database edition, or cloud hosting
service is required to run the current project locally.

## Data and core software

| Resource | Status | Evidence |
| --- | --- | --- |
| Census International Trade API, `imports/porths` | Public statistical data; free API service | [Census trade data tools](https://www.census.gov/data/academy/resources/one-pagers/international-trade-data-tools.html), [dataset endpoint](https://api.census.gov/data/timeseries/intltrade/imports/porths.html) |
| Census port, commodity, and country reference information | Public Census definitions and classification references used by the selection pipeline | [International trade API documentation](https://www.census.gov/data/developers/data-sets/international-trade.html) |
| Census API key | Free registration; the extractor uses each teammate's own private key | [Census key instructions](https://www.census.gov/library/video/2026/adrm/requesting-a-census-data-api-key.html) |
| Python 3.13.7 and standard-library tools | Free and open source under Python's license terms; `venv`, `csv`, `json`, and `unittest` need no separate purchase | [Python licensing overview](https://www.python.org/about/), [license](https://docs.python.org/3.13/license.html) |
| MySQL Community Server 8.4.11 | Free download; open source under the GPL | [MySQL Community Edition](https://www.mysql.com/products/community/) |

This project uses the public Census API, not restricted shipment-level records
or paid commercial trade databases. The selected ports, HS2 groups, countries,
coverage reports, and monthly facts are derived from those public statistics.
An API key authenticates access; it does not make the underlying data paid or
private. Keep the key secret even though the data are public.

## All pinned Python packages

The versions below match `requirements.txt` and the installed project `.venv`.
License identifiers were checked against each installed distribution's metadata
and bundled license file, rather than inferred from whether it costs money.

| Package | Pinned version | Open-source license |
| --- | --- | --- |
| `requests` | 2.34.2 | Apache-2.0 |
| `python-dotenv` | 1.2.4 | BSD-3-Clause |
| `mysql-connector-python` | 26.10.0 | GPLv2 with FOSS exception, Community distribution |
| `certifi` | 2026.10.23 | MPL-2.0 |
| `charset-normalizer` | 3.5.2 | MIT |
| `idna` | 3.20 | BSD-3-Clause |
| `urllib3` | 2.8.0 | MIT |

Upstream license references: [Requests](https://github.com/psf/requests/blob/main/LICENSE),
[python-dotenv](https://github.com/theskumar/python-dotenv/blob/main/LICENSE),
[MySQL Connector/Python](https://github.com/mysql/mysql-connector-python/blob/trunk/LICENSE.txt),
[certifi](https://github.com/certifi/python-certifi/blob/master/LICENSE),
[charset-normalizer](https://github.com/jawah/charset_normalizer/blob/master/LICENSE),
[idna](https://github.com/kjd/idna/blob/master/LICENSE.md), and
[urllib3](https://github.com/urllib3/urllib3/blob/main/LICENSE.txt).
The installed license files remain the version-specific record for these pins.
Free/open-source availability does not remove license conditions; retain the
applicable notices and terms when redistributing third-party software.

## Optional services and remaining choices

- GitHub setup is deferred. If used later, [GitHub Free](https://docs.github.com/en/get-started/learning-about-github/githubs-plans)
  supports ordinary repository collaboration. It is a hosted service with a
  free plan, not an open-source component of the local runtime. Paid features
  are not required by the current setup.
- Python's `venv` is the documented environment manager. An Anaconda
  subscription is not required for this setup.
- The editor or coding assistant is a development preference, not a runtime
  dependency of the extraction scripts.
- Dashboard and forecasting/anomaly packages have not yet been selected or
  pinned. Check their licenses and any service charges before adding them;
  this verification does not claim that unspecified future tools are free.
- This check covers third-party resources. The team's own source code does
  not yet have a project `LICENSE` file; a public repository alone would not
  establish an open-source license for that code.

Local execution still uses the team's existing computer, internet connection,
and storage. Those are separate from data-access and software-license fees.

## Keeping the requirement satisfied

Use the public Census endpoint, MySQL **Community** edition, and the shared
pinned requirements. Before introducing another dataset, package, or hosted
service, record its source, license/access terms, free-use limits, and whether
it is required. Update this inventory when dependencies change. This records
the checked baseline rather than a guarantee that outside providers will
never change their terms.
