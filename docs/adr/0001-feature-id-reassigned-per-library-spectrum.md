# FEATURE_ID is reassigned per Library spectrum

SIRIUS groups MGF entries into one Feature by `FEATURE_ID`, so each Library spectrum and its MS1 window must share a `FEATURE_ID` that no other Library spectrum has. MSnLib's own `FEATURE_ID` cannot serve: it names the mzmine MSn tree (2024 libraries) or a row number (2025 libraries) and is shared by every spectrum type built from it (1,102 distinct values across the 6,040 spectra of `20241003_otavapep_neg_ms2.mgf`, 24 across the 8,331 of `20250828_targetmol_hts_np_neg_ms2.mgf`). Every Enriched library file therefore sets `FEATURE_ID` to `<MSnLib library file stem>:<1-based position in that file>` on both entries of a Feature, and moves MSnLib's value to `MSNLIB_FEATURE_ID` on the MS2 entry.

## Considered Options

- **Keep MSnLib's `FEATURE_ID`.** Rejected: SIRIUS would merge unrelated spectra (all spectrum types of a tree, or unrelated compounds sharing a row number) into one Feature.
- **A new key under a different name (`SPECTRUM_KEY`).** Rejected: SIRIUS only groups by `FEATURE_ID`.
- **Drop MSnLib's value.** Rejected: it is the only link back to the mzmine tree and cannot be recovered downstream.

## Consequences

- Feature IDs are stable only for the pinned MSnLib library record; a new MSnLib version may reorder entries and so renumber Features.
