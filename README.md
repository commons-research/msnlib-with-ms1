# msnlib-with-ms1

Republishes [MSnLib](https://doi.org/10.1038/s41592-025-02813-0)'s MS2 spectral libraries with each Library spectrum's measured MS1 window attached, so every Feature can be given to SIRIUS with both its MS1 and MS2. Terms are defined in [GLOSSARY.md](GLOSSARY.md); design decisions in [docs/adr/](docs/adr/).

## Install

```sh
uv sync
```

This installs the `msnlib-with-ms1` command into the project's virtual environment; prefix the examples below with `uv run` or activate `.venv` first.

## Data directory

Every command needs a data directory, given as `--data-dir DIR` or through the `MSNLIB_WITH_MS1_DATA_DIR` environment variable (the option wins when both are set):

```sh
export MSNLIB_WITH_MS1_DATA_DIR=/data/msnlib-with-ms1
```

Inside it, the commands read and write:

| Directory    | Written by | Contents                                                                                       |
| ------------ | ---------- | ---------------------------------------------------------------------------------------------- |
| `libraries/` | `download` | MSnLib library files (`*_ms2.mgf`) from the pinned MSnLib library record                       |
| `mzml/`      | `download` | Raw-file zip archives from the pinned MSnLib raw-data record; `enrich` reads them unextracted |
| `output/`    | `enrich`   | One Enriched library file per MSnLib library file (`*_ms2_with_ms1.mgf`) and `run_report.json` |

## Commands

### `download`

Fetches the MSnLib library files into `libraries/` and the Raw-file archives into `mzml/`, verifying each against Zenodo's MD5. Files already on disk with the right MD5 are skipped, so an interrupted download can be rerun; a file with the wrong MD5 is deleted and named in the error.

```sh
msnlib-with-ms1 download --library otavapep
```

- `--library NAME`: download only this Library (its two MSnLib library files and its two Raw-file archives); repeatable. Without it, every Library is downloaded.
- `--sandbox`: fetch from `sandbox.zenodo.org` instead of `zenodo.org`.

### `enrich`

Writes into `output/` one Enriched library file per MSnLib library file in `libraries/`: its Library spectra in the same order, each preceded by its MS1 window when it has a Matched MS1 scan. Each Feature gets a new `FEATURE_ID` shared by its MS1 and MS2 entries; MSnLib's value moves to `MSNLIB_FEATURE_ID`. `run_report.json` records the pinned record IDs and, per Enriched library file, how many Library spectra it holds with and without an MS1 window.

```sh
msnlib-with-ms1 enrich --jobs 4
```

- `--jobs N`: worker processes, each taking one MSnLib library file at a time (default 1, in-process).

#### SIRIUS version

Import Enriched library files with **SIRIUS 6.6.4 or later**. Every MS2 entry keeps MSnLib's `ION_SOURCE=ESI` field. SIRIUS 6.6.3 and earlier read every MGF key that starts with `ION` as the ion type, so they fail to parse `ESI` and skip the whole MS2 entry. The import does not fail: each Feature comes in with only its MS1 window, and the log shows `Compound … ignored because of: Cannot parse ESI`. SIRIUS 6.6.4 stopped reading `ION_SOURCE` as an ion type ([sirius-ms/sirius@d5e1ca4](https://github.com/sirius-ms/sirius/commit/d5e1ca4b79caed9d5d7113609a76afc976883b8d), issue #324). The same problem affects MSnLib's original library files.

### `upload`

Creates a **draft** Zenodo deposition holding the Enriched library files listed in `output/run_report.json` and the report itself, with the checked-in metadata, and prints the draft's URL. It never publishes: review and publish the draft on Zenodo yourself.

```sh
ZENODO_ACCESS_TOKEN=… msnlib-with-ms1 upload
```

- `ZENODO_ACCESS_TOKEN` (required): a Zenodo personal access token with the `deposit:write` scope.
- `--sandbox`: upload to `sandbox.zenodo.org` instead, using `ZENODO_ACCESS_TOKEN_SANDBOX` (a sandbox token).

Either token may also be set in a `.env` file in the working directory or a parent; real environment variables take precedence.

## Development

```sh
uv run pytest            # offline tests
uv run pytest -m network # only the smoke test: download otavapep from Zenodo and enrich it (~490 MB)
uv run mypy
uv run ruff check
```
