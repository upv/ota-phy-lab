# Portable viewer validation

Validated in a newly created Python 3.12 virtual environment using only
`requirements.txt`. Resolved runtime versions: NumPy 2.5.5 and Matplotlib 3.11.2.
`python -m pip check` reported no broken requirements.

`python -m unittest -v`: **10 tests passed**. Coverage includes:

- QAM cardinality/unit reference energy and reproducibility of individual versus
  aggregate examples; expected synthetic reference EVM.
- Gap exclusion, a known tone's FFT frequency/amplitude, and no concatenation of
  adjacent but independently declared segments.
- Checksum/path rejection, invalid ranges, invalid measured values, duplicate
  JSON fields and invalid sample rates.
- Exact modulation binding across capture/stream/frame/slot/direction/grant;
  unknown Qm is not inferred from MCS.
- Generated gallery references, image decoding, escaped HTML metadata,
  preserved input/results, and replay equality in the same environment.
- Two simultaneous CLI writers targeting one directory: exactly one succeeds;
  the other refuses the existing directory without removing its output.

The documented `demo --example all` and `demo --example tone` commands completed.
All four modulation plots and a gap-aware tone FFT were generated. Tone and
256-QAM plots were visually inspected. Tests validate linked files and PNG data.
A browser rendering check could not run because the installed browser launcher
fails in the execution environment. Actual IDE/F5 interaction was not automated;
its JSON configuration and command-line equivalents were checked.

This validates offline CPU behavior only. There was no SDR access, live capture,
GPU execution, NR decoding or BLER measurement. Other Python/OS/dependency
combinations have not been exercised. Generated outputs are excluded from Git.
