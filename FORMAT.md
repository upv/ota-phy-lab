# IQ exchange format v1

A capture consists of a UTF-8 `recording.json` and local NPZ files in the same
directory. JSON objects accept exactly the fields below; duplicate keys and
non-finite JSON numbers are rejected. There are 1–16 records per manifest.

```json
{
  "format": "ota-phy-lab-iq-v1",
  "origin": "user-recording",
  "description": "My exported receiver samples",
  "records": [{
    "array_file": "samples.npz",
    "array_sha256": "REPLACE_WITH_FILE_SHA256",
    "identity": {
      "capture_id": "capture-01", "stream_id": "rx-0",
      "frame": null, "slot": null, "direction": "unknown", "grant_id": null
    },
    "kind": "time-iq",
    "sample_rate_hz": 1000000,
    "segments": [[0, 1024], [1536, 4096]],
    "modulation": {
      "qm": null, "mcs": null, "mcs_table": null,
      "source": "No grant metadata available", "binding": null
    }
  }]
}
```

Create `samples.npz` with `numpy.savez(path, iq=complex_array)`. Then set
`array_sha256` to `hashlib.sha256(path.read_bytes()).hexdigest()`. This example's
array must contain 4096 samples; indices 1024–1535 are missing and are excluded,
regardless of their stored values. Exporters must describe gaps honestly.

## Arrays and boundaries

- `iq`: required 1D NumPy complex array, 1–1,000,000 elements.
- `reference`: optional matching complex array, only for `kind: "symbols"`.
  It provides reference symbols for RMS EVM and point overlays, not decoded bits.
- No other arrays, duplicate ZIP entries or pickled objects are accepted.
- Each NPZ is at most 40 MB compressed and 40 MB uncompressed; JSON is at most
  1 MB. These are inspection limits, not a streaming or large-dataset format.
- `segments` is a nonempty list of up to 1024 sorted, nonoverlapping `[start, stop)`
  ranges. Each range is one measured contiguous segment. Adjacent ranges still
  represent separate continuity domains. Measured values must be finite.
- `array_file` is a `.npz` basename. Traversal and links outside the input folder
  are rejected. Input files are checksummed again after the snapshot is copied.
- `time-iq` requires a positive finite `sample_rate_hz`. `symbols` requires null.
  The format does not supply center frequency, gain calibration or hardware time.

## Labels and evidence

`origin` is `synthetic` or `user-recording`. This is a declared origin, not hardware
attestation. `description` is at most 1024 characters.

`capture_id` and `stream_id` are nonempty strings of at most 128 characters.
`frame` and `slot` are nonnegative integers or null; no numerology is inferred.
`direction` is `UL`, `DL` or `unknown`. `grant_id` is null or a nonempty identifier
of at most 128 characters for the same transmission.

`qm` is null or 2/4/6/8 for QPSK/16-QAM/64-QAM/256-QAM. `mcs` is null or an integer
0–31. `mcs_table` is null or an explicit table identifier of at most 128 characters.
The viewer never derives Qm from MCS or from the appearance of the constellation.
`source` is a required evidence description of 1–256 characters.

When any Qm/MCS/table value is known, `binding` must exactly equal the record's
entire `identity`, and `grant_id` must be non-null. Never copy a label from a
nearby slot, another user, direction or grant. If that association is unavailable,
use null values. Even valid bindings are exporter declarations, not independently
verified radio evidence. Synthetic examples use explicit synthetic identities and
sources, with MCS/table unknown.
