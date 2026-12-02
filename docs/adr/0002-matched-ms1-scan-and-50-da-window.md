# Each Feature carries the ±50 Da window of its Matched MS1 scan

MSnLib library files hold only MS2 peaks; SIRIUS needs MS1 to see isotope patterns and the other ions of the same compound. For each Library spectrum, the MS1 scans immediately preceding each of its `SCANS` (in its single Raw file) are candidates, and the one whose precursor peak (`PEPMASS`, within 10 ppm) is most intense is the Matched MS1 scan. Only its peaks within `|m/z − PEPMASS| ≤ 50 Da` are written. A Library spectrum with no Matched MS1 scan is written with MS2 only and counted in the run report; a Raw file or scan that cannot be found, or a Library spectrum naming more than one Raw file, fails the run.

This is the rule of feature-probabilities' ADR-0003, whose 512-spectrum SIRIUS pilot found ±50 Da best: it holds the partner ions of `[M+FA]-` (46 Da), `[M+Cl]-` (36 Da) and `[M+H-H2O]+` (18 Da), raising the share with the correct molecule in the top 200 from 37.1% (no MS1) to 52.3%, against 49.6% for the full scan.

## Considered Options

- **Full MS1 scan.** Rejected: the file is meant to be given to SIRIUS as is, and the full scan adds unrelated compounds from the same flow injection, which lowered SIRIUS's accuracy in the pilot.
- **The MS1 scan named by the mzML `<precursor spectrumRef>`.** Not chosen: it is usually one full-range scan earlier (~0.25 s) than the preceding scan, the window barely differs, and keeping ADR-0003's rule keeps this dataset consistent with feature-probabilities.
