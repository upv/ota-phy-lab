# ota-phy-lab

Hands-on 5G NR PHY lab for inspecting I/Q, spectra, and constellations from reproducible examples and SDR captures.

This first portable build is an **offline CPU viewer**. It generates synthetic
QPSK, 16-QAM, 64-QAM and 256-QAM symbol examples and inspects recordings exported
into the documented JSON/NPZ format. It preserves measured segment boundaries,
saves plots and input snapshots, and attaches modulation metadata to the exact
stream/frame/slot/direction/grant supplied by the exporter.

It does not acquire SDR data, demodulate raw IQ, implement a 5G receiver, or
calculate BLER. Synthetic frame/slot identifiers are logical example identifiers,
not NR timing. User-recording origin and metadata are not independently verified.

## Quick start

Use Python 3.10 or later. No CUDA, radio drivers, network service or external
project checkout is required at runtime.

```sh
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell instead: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run_lab.py demo --example all --output runs/qam-01
python run_lab.py demo --example tone --output runs/tone-01
python -m unittest -v
```

Open `runs/qam-01/index.html` in a browser to see all four constellation images.
Open `runs/tone-01/index.html` for segmented IQ and an FFT of a synthetic tone.
The terminal prints the gallery and report locations. Rendering uses a headless
backend: **no plot window opens automatically**. PNG files also open directly in
an IDE image viewer. A run must use a new output directory; an existing result is
never deleted or overwritten. Change `qam-01` to `qam-02` when running again.

## Run and debug in Cursor / VS Code

Open this repository folder, install the Python debugger extension, and select
this project's `.venv` interpreter. Open **Run and Debug**, select one of:

- **IQ: four synthetic modulations**
- **IQ: tone with a gap**
- **IQ: view recording or replay**

Press F5 and provide a new run name. The recording configuration also asks for
a manifest path; relative paths resolve from this folder. Set breakpoints in
`make_demo`, `read_record`, `spectrum` or `render` in `ota_lab.py` to inspect arrays.
The launch file uses the selected interpreter and relative workspace paths.

## Your own recordings and replay

Export your own samples according to [FORMAT.md](FORMAT.md), then run:

```sh
python run_lab.py view --input data/example/recording.json --output runs/recording-01
python run_lab.py view --input runs/qam-01/input/recording.json --output runs/replay-01
```

The output must be outside the input recording directory. The viewer validates
checksums and saves a validated copy of the input before rendering. It does not
modify the source. Keep original captures backed up separately.

Each output contains:

- `index.html` and `record-XX.png`: gallery and images for every record.
- `report.json`, `slot_summary.json`, `slot_summary.csv`: measurements and labels.
- `input/recording.json` and NPZ arrays: frozen input for offline replay.
- `spectrum-XX.npz`: complex FFT and frequency bins when an FFT is applicable.
- `provenance.json`: input/code SHA-256, FFT size and dependency versions.

Replay preserves samples and metadata. Exact image bytes across dependency
versions are not guaranteed. Provenance records code hashes but does not enforce
an old implementation; retain the corresponding code revision for reproducibility.
Partial outputs from an interrupted run remain for inspection; use a new name to
retry. The exclusive creation of the output directory prevents two writers from
sharing one result directory; no persistent `workers.lock` file is needed here.

## Interpretation

`--example qpsk|16qam|64qam|256qam` selects one modulation. `--seed` controls the
reproducible sample sequence and `--snr-db` controls synthetic Es/N0. All four
constellations have unit average reference energy. Reference RMS EVM is computed
only when the exporter provides matching reference symbols; there is no blind
modulation inference, MCS-to-Qm inference or decoder.

The FFT uses a Hann window on one contiguous measured segment, normalized by the
window sum. Its vertical axis is amplitude dB relative to input units, not dBm or
calibrated PSD. Separate segments are never concatenated, even if adjacent in
storage. Padding is excluded from all measurements. Symbol blocks have no inferred
RF sample rate and therefore no RF spectrum. Raw IQ scatter is not a demodulated
constellation. Unknown metadata stays unknown.

Runtime dependencies are NumPy and Matplotlib. Tests use the Python standard
library plus these runtime dependencies. See [PROVENANCE.md](PROVENANCE.md) for
source scope. This project is available under the [MIT License](LICENSE).
