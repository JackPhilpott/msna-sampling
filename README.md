# MSNA sampling

[![CI](https://github.com/JackPhilpott/msna-sampling/actions/workflows/ci.yml/badge.svg)](https://github.com/JackPhilpott/msna-sampling/actions/workflows/ci.yml)

Stage 1 of the [MSNA pipeline](https://github.com/JackPhilpott/msna-pipeline): drawing a two-stage
cluster sample of households for a large humanitarian survey, then redrawing it when places turn
out to be unreachable.

This is a public, runnable version of the sampling I built for the 2026 northern Nigeria
Multi-Sector Needs Assessment (MSNA). The 2026 northern Nigeria MSNA collected 30,544 household
interviews across 11 states and 170 local government areas (LGAs), with 22 partner organisations
and more than 1,000 submissions a day at peak. 27,333 were kept after cleaning. Field teams could
not always reach every selected cluster, so the sample had to be redrawn while data collection
ran, without breaking the design. This repo runs the same design
from start to end, on open population data with a synthetic access layer and synthetic partners.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/map_sample_dark.png">
  <img alt="Map of the 11 states with the sample after two rounds of resampling: stage 1 clusters, replacement clusters and clusters reported inaccessible. Synthetic data, not real findings." src="docs/img/map_sample_light.png">
</picture>

## What it does

| Step | Result in the demo run |
| :- | :- |
| Sampling frame | 22,492 hexagon pieces with households from WorldPop, plus 490 synthetic IDP sites, across 11 states and 233 LGAs |
| Access | A synthetic access layer leaves 192 LGAs where data collection is possible |
| Stage 1 | 319 strata (LGA × IDP or non-IDP), 4,751 clusters, 28,506 households |
| Resampling | Two rounds of partner reports: 1,080 clusters reported inaccessible, 786 replaced, 294 that could not be replaced |
| Stage 2 | 6 primary and 6 reserve households for each of the 4,457 active clusters: 53,484 households |
| Partner outputs | One Excel workbook per partner, "Partner A" to "Partner T" |

## How it works

The pipeline alternates between R and Python, as the real one did. Each step reads the previous
step's output from `data/synthetic/`.

```mermaid
flowchart LR
  D["00 Download open data<br/>Python"] --> F["01 Build frame<br/>R"]
  F --> S1["02 Stage 1 draw<br/>R"]
  S1 --> RS["03 Resampling<br/>Python"]
  RS --> S2["04 Stage 2 households<br/>R"]
  S2 --> W["05 Partner workbooks<br/>Python"]
  S2 --> M["06 Maps<br/>R"]
```

**Frame.** The area is covered with 5 km hexagons, cut at LGA boundaries so that each piece sits in
one LGA. Each piece is a primary sampling unit (PSU) for the non-IDP population, with households
estimated from WorldPop. For the IDP population, each IDP site is a PSU.

**Access.** A band along the international border and a set of randomly placed zones are treated as
inaccessible and left out of the frame. An LGA with less than 30% of its households accessible is
not surveyed.

**Sample size.** Each LGA and population group (IDP or non-IDP) is a stratum. Every stratum gets
the standard two-stage cluster-survey sample size:
- 90% confidence, a 10% margin of error and an expected proportion of 0.5
- a design effect from an intra-cluster correlation of 0.06 and clusters of 6 households
- a finite-population correction, plus 10% for attrition, rounded up to whole clusters

A stratum with fewer than 36 households takes every PSU instead.

**Stage 1.** Clusters are drawn by systematic sampling with probability proportional to size, from
a random start along the frame in geographic order. The seed is fixed, so the draw is
reproducible. A large PSU can hold more than one cluster.

**Resampling.** In each round, every partner reports which of its clusters its teams cannot reach.
When a place is unreachable, all the clusters in it go together. Each lost cluster is replaced by a
new draw from what is left of its stratum: accessible PSUs that are not already selected and have
not been reported inaccessible. When a stratum runs out of PSUs, the gap is logged as a shortfall.
Shortfalls happen mostly in IDP strata, where there are few sites to draw from.

**Stage 2.** Each active cluster gets 6 primary and 6 reserve households, drawn at random from
synthetic buildings in its hexagon, or from dwellings around its IDP site.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/stage2_example_dark.png">
  <img alt="One cluster's hexagon with synthetic buildings and the 6 primary and 6 reserve households drawn from them. Synthetic data, not real findings." src="docs/img/stage2_example_light.png" width="560">
</picture>

The R and Python steps each implement the same systematic PPS rule, and both are unit-tested.
Integrity tests also check the outputs. For example, every PSU must lie inside its own LGA, every
replacement must stay in its stratum, and every cluster must have exactly 6 + 6 households.

### Simplified from the real pipeline

- **Buildings:** the real stage 2 drew households from satellite building footprints. Here the
  buildings are synthetic.
- **IDP households:** real IDP household selection used listing procedures that differ between camps
  and host communities. Here households are drawn at random around the site.
- **Population data:** WorldPop at 1 km instead of 100 m. It's the same release, 4 MB instead of
  151 MB, and makes little difference for 5 km hexagons.
- **Left out:** the partner field packages (cluster maps, KML files, factsheets), the daily frame
  refresh and the Kobo integration.

## Quick start

You need R (4.4 or later) and Python (3.11 or later).

```bash
git clone https://github.com/JackPhilpott/msna-sampling.git
cd msna-sampling
Rscript -e "renv::restore()"                 # renv installs itself on first start
python -m venv .venv
.venv/bin/pip install -r requirements.txt    # Windows: .venv\Scripts\pip install -r requirements.txt
.venv/bin/python run_all.py                  # Windows: .venv\Scripts\python run_all.py
```

The first run downloads about 11 MB of open data, then takes about 5 minutes. Later runs are
quicker, because step 1 caches its slowest part in `data/interim/`. `python run_all.py 3` reruns
from step 3 onwards. The seed is fixed, so every run gives byte-identical outputs. All settings are in `config.yml`, including the
seed, the states, the hexagon size, the sample-size parameters, the access layer and the
resampling rates.

To run the linters and tests (lintr isn't in `renv.lock`, so install it once with
`Rscript -e "renv::install('lintr')"`):

```bash
Rscript -e "lintr::lint_dir()"
Rscript -e "testthat::test_dir('tests/testthat')"
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/python -m pytest tests/python
```

GitHub Actions runs all four on every push and pull request. There, the checks on the pipeline
outputs in `test-outputs.R` are skipped, because they need the frame built from the downloaded
open data.

## Outputs

Everything in `data/synthetic/` is committed, so you can inspect the outputs without running
anything. The next stage, `msna-monitoring`, copies these files into
`data/synthetic/from_sampling/`.

| File | What it holds |
| :- | :- |
| `frame_psus.csv` | Every PSU (hexagon piece or IDP site): households, accessibility, coordinates |
| `lgas.csv` | Each LGA: households, accessible share, whether it is surveyed, partner |
| `idp_sites_synthetic.csv` | The synthetic IDP sites |
| `access_layer_synthetic.geojson` | The synthetic inaccessible area (GitHub shows it as a map) |
| `strata.csv` | Each stratum's size and number of clusters |
| `clusters.csv` | The stage 1 draw |
| `accessibility_reports/` | Each partner's report, per round |
| `clusters_after_resampling.csv` | Every cluster with its status, the round it was added or removed, and what it replaces |
| `resample_log.csv` | Per stratum and round: clusters reported inaccessible, replaced, and shortfall |
| `households/` | The household lists, one file per state |
| `partner_workbooks/` | One workbook per partner: summary, clusters, households, resampling history |

## Data and confidentiality

No real survey data is used. That means no real sampling frames, partner details, IDP site names or
locations, or security data. The only real data is open data, which is downloaded by script and not
committed:

- **Boundaries:** Source: OCHA / HDX,
  [Nigeria – Subnational Administrative Boundaries (COD-AB)](https://data.humdata.org/dataset/cod-ab-nga),
  published by HDX on 18 Dec 2026, from the Office of the Surveyor General of the Federation
  (OSGOF), Ehealth and the UN Cartographic Section. Licence:
  [CC BY-IGO](https://creativecommons.org/licenses/by/3.0/igo/). The boundaries and names shown and
  the designations used do not imply official endorsement or acceptance by the United Nations.
  HDX deletes the old file when it republishes the dataset, which it did twice in December 2026, so
  a link to HDX doesn't last. Step 0 therefore downloads an exact copy of the 18 Dec file
  (`nga_admin_boundaries.shp.zip`, 6,294,441 bytes), attached to this repo's release
  [`cod-ab-nga-2026-12-18`](https://github.com/JackPhilpott/msna-sampling/releases/tag/cod-ab-nga-2026-12-18).
- **Population:** WorldPop, Bondarenko M. et al. (2025), *Constrained estimates of 2015–2030 total
  number of people per grid square*, release R2025A v1, University of Southampton,
  [doi:10.5258/SOTON/WP00839](https://doi.org/10.5258/SOTON/WP00839). Licence:
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Step 0 downloads an exact copy
  (`nga_pop_2026_CN_1km_R2025A_UA_v1.tif`, 4,376,727 bytes) from the same release, because
  [WorldPop's own server](https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2026/NGA/v1/1km_ua/constrained/)
  was unreachable for several days in December 2026.

Both files are checked against the SHA-256 in `config.yml`, and the pipeline stops if either
differs, instead of quietly building different outputs. Together they are a 10,671,168-byte
download (6,294,441 + 4,376,727). The boundaries are extracted again whenever the zip changes.

**New HDX versions (maintainers).** `python scripts/00_download_open_data.py --from-hdx` finds
HDX's current boundaries file through the HDX API (dataset `cod-ab-nga`, file
`nga_admin_boundaries.shp.zip`) and uses it only if its SHA-256 is the pinned one. Otherwise it
stops, shows the new file's SHA-256, size and HDX date, and changes nothing. To re-pin to a new
version:

1. Set `sha256` under `open_data.boundaries` in `config.yml` to the new SHA-256.
2. Run `python scripts/00_download_open_data.py --from-hdx`, then `python run_all.py 1`, and review
   how the outputs change.
3. Upload the zip as the asset of a new GitHub release, tagged `cod-ab-nga-<HDX date>`.
4. Change the tag in `open_data.boundaries.url` in `config.yml`, and update this README.

A GitHub Actions workflow (`hdx-check.yml`) makes the same comparison on the 1st of every month
and reports the result in its run summary. It only reports: it never fails and never changes the
pin.

The 11 states are the real ones covered by the survey, because state and LGA names are public.
Which LGAs are surveyed is decided by the synthetic access layer, not by the real list, so this repo
says nothing about real access or security. The IDP sites, access layer, partners, accessibility
reports, buildings and households are all synthetic, made by seeded scripts. Every map and
workbook carries the label "Synthetic data – not real findings".

Before every commit, the repo is checked against a private deny-list of names, contacts, internal
paths and site names. It is also scanned for secrets with gitleaks, checked so that no file matches
a real data file, and kept to files under 2 MB.

## Part of the MSNA pipeline

| Stages | Repo | Status |
| :- | :- | :- |
| Overview | [`msna-pipeline`](https://github.com/JackPhilpott/msna-pipeline) | Live |
| 1 | `msna-sampling` (this repo) | Live |
| 2–3 | `msna-monitoring`: field monitoring, cleaning and validity checks | Planned |
| 4–5 | `msna-results`: analysis and reporting | Planned, mid-Nov 2026 |

---

Built with AI-assisted development, reviewed and tested by me.
