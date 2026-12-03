# msnlib-with-ms1

Republishes MSnLib's MS2 spectral libraries with each spectrum's measured MS1 scan attached, so every Feature can be given to SIRIUS with both its MS1 and MS2.

## Language

### Sources

**MSnLib library file**:
One of MSnLib's 18 `*_ms2.mgf` files (one per Library and Ionization mode) in the pinned MSnLib Zenodo library record.
_Avoid_: MS2 file, library, MGF

**Library**:
One MSnLib compound collection (e.g. otavapep, mcediv_50k_sub), named as in its MSnLib library files and measured in both Ionization modes.
_Avoid_: dataset, collection

**Raw file**:
One MSnLib mzML acquisition run, stored inside one of the 18 zip archives of the pinned MSnLib Zenodo raw-data record.
_Avoid_: mzML file, run, acquisition

**Ionization mode**:
Positive or negative electrospray polarity of a Raw file and of the spectra measured in it.
_Avoid_: polarity, ion mode

**MSnLib version**:
The position, counting from 1, of a pinned MSnLib Zenodo record in that record's version history, as Zenodo shows it ("Version N"). The library record and the raw-data record each have their own.
_Avoid_: MSnLib release

### Spectra

**Library spectrum**:
One entry of a MSnLib library file: a (possibly merged) MS2 spectrum of one compound, built from scans of exactly one Raw file.
_Avoid_: MS2 spectrum, entry, record

**MS1 scan**:
A full-range survey scan in a Raw file.
_Avoid_: MS1 spectrum, survey

**Matched MS1 scan**:
Of the MS1 scans immediately preceding a Library spectrum's scans, the one in which its precursor (within 10 ppm) is most intense. A Library spectrum whose precursor appears in none of them has no Matched MS1 scan.
_Avoid_: precursor scan, parent scan

**MS1 window**:
The peaks of a Matched MS1 scan within ±50 Da of the Library spectrum's precursor m/z.
_Avoid_: MS1 spectrum, isotope window

### Output

**Feature**:
One Library spectrum together with its MS1 window, the unit SIRIUS annotates. Identified by a Feature ID shared by its MS1 and MS2 entries.
_Avoid_: compound, spectrum

**Feature ID**:
The identifier unique to one Feature across the whole published dataset.
_Avoid_: spectrum key, spectrum ID

**Enriched library file**:
The output counterpart of one MSnLib library file: its Library spectra in the same order, each preceded by its MS1 window when it has a Matched MS1 scan.
_Avoid_: output MGF, result file
