"""Standalone CPU inspection of the documented IQ exchange format.

This module contains no device, network, capture-control or decoder integration.
"""
import argparse
import copy
import csv
import hashlib
import html
import json
import math
import os
from pathlib import Path
import shutil
import zipfile

import numpy as np

FORMAT = "ota-phy-lab-iq-v1"
MODULATIONS = {2: "QPSK", 4: "16-QAM", 6: "64-QAM", 8: "256-QAM"}
PRESETS = {"qpsk": 2, "16qam": 4, "64qam": 6, "256qam": 8}
IDENTITY_KEYS = {"capture_id", "stream_id", "frame", "slot", "direction", "grant_id"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def load_json(path):
    if path.stat().st_size > 1_000_000:
        raise ValueError("Manifest exceeds 1 MB")
    def reject_constant(value):
        raise ValueError(f"Non-finite JSON value: {value}")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)


def fields(value, expected, description):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError(f"Invalid {description} fields; expected {sorted(expected)}")


def finite_number(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def validate_identity(value):
    fields(value, IDENTITY_KEYS, "identity")
    for key in ("capture_id", "stream_id"):
        if not isinstance(value[key], str) or not 1 <= len(value[key]) <= 128:
            raise ValueError(f"Invalid {key}")
    if value["direction"] not in ("UL", "DL", "unknown"):
        raise ValueError("direction must be UL, DL or unknown")
    for key in ("frame", "slot"):
        if value[key] is not None and (type(value[key]) is not int or value[key] < 0):
            raise ValueError(f"{key} must be a nonnegative integer or null")
    grant = value["grant_id"]
    if grant is not None and (not isinstance(grant, str) or not 1 <= len(grant) <= 128):
        raise ValueError("grant_id must be a nonempty string or null")


def validate_modulation(value, identity):
    fields(value, {"qm", "mcs", "mcs_table", "source", "binding"}, "modulation")
    qm = value["qm"]
    if qm is not None and (type(qm) is not int or qm not in MODULATIONS):
        raise ValueError("qm must be 2, 4, 6, 8 or null")
    if not isinstance(value["source"], str) or not 1 <= len(value["source"]) <= 256:
        raise ValueError("A concise modulation evidence source is required")
    if value["mcs"] is not None and (type(value["mcs"]) is not int or not 0 <= value["mcs"] <= 31):
        raise ValueError("mcs must be 0..31 or null")
    if value["mcs_table"] is not None and (not isinstance(value["mcs_table"], str)
                                          or not 1 <= len(value["mcs_table"]) <= 128):
        raise ValueError("mcs_table must be an explicit table identifier string or null")
    if value["binding"] is not None:
        validate_identity(value["binding"])
        if value["binding"] != identity:
            raise ValueError("Modulation binding differs from this stream/frame/slot/direction/grant")
    if any(value[key] is not None for key in ("qm", "mcs", "mcs_table")) and (
            value["binding"] is None or identity["grant_id"] is None):
        raise ValueError("Known modulation/MCS metadata requires an exact binding and grant/transmission identifier; otherwise use null")


def read_record(base, record):
    fields(record, {"array_file", "array_sha256", "identity", "kind", "sample_rate_hz",
                    "segments", "modulation"}, "record")
    validate_identity(record["identity"])
    validate_modulation(record["modulation"], record["identity"])
    if record["kind"] not in ("time-iq", "symbols"):
        raise ValueError("kind must be time-iq or symbols")
    rate = record["sample_rate_hz"]
    if record["kind"] == "time-iq" and (not finite_number(rate) or rate <= 0):
        raise ValueError("time-iq requires a positive sample rate")
    if record["kind"] == "symbols" and rate is not None:
        raise ValueError("Symbol blocks have no inferred RF sample rate; use null")
    name = record["array_file"]
    if not isinstance(name, str) or Path(name).name != name or Path(name).suffix != ".npz" or "\\" in name:
        raise ValueError("array_file must be a local .npz basename")
    path = (base / name).resolve(strict=True)
    if path.parent != base.resolve():
        raise ValueError("Array path escapes the input directory")
    if path.stat().st_size > 40_000_000 or digest(path) != record["array_sha256"]:
        raise ValueError("Array checksum mismatch or compressed size limit exceeded")
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = [e.filename for e in entries]
        if len(set(names)) != len(names) or set(names) not in ({"iq.npy"}, {"iq.npy", "reference.npy"}):
            raise ValueError("NPZ must contain only iq and optional reference")
        if sum(e.file_size for e in entries) > 40_000_000:
            raise ValueError("Uncompressed array size limit exceeded")
    with np.load(path, allow_pickle=False) as archive:
        iq = archive["iq"]
        reference = archive["reference"] if "reference" in archive.files else None
    if iq.ndim != 1 or iq.dtype.kind != "c" or not 1 <= len(iq) <= 1_000_000:
        raise ValueError("iq must be a 1D complex array with 1..1000000 samples")
    ranges = record["segments"]
    if not isinstance(ranges, list) or not ranges or len(ranges) > 1024:
        raise ValueError("Explicit nonempty measured segments are required")
    previous_end = 0
    mask = np.zeros(len(iq), dtype=bool)
    for pair in ranges:
        if (not isinstance(pair, list) or len(pair) != 2 or any(type(v) is not int for v in pair)
                or not previous_end <= pair[0] < pair[1] <= len(iq)):
            raise ValueError("Segments must be sorted, disjoint, in bounds [start, stop)")
        start, stop = pair
        mask[start:stop] = True
        previous_end = stop
    if not np.isfinite(iq[mask]).all():
        raise ValueError("Measured samples must be finite")
    if reference is not None and (record["kind"] != "symbols" or reference.shape != iq.shape
                                   or reference.dtype.kind != "c" or not np.isfinite(reference[mask]).all()):
        raise ValueError("reference is allowed only for matching finite complex symbol arrays")
    return iq, reference, mask


def load_capture(path):
    value = load_json(path)
    fields(value, {"format", "origin", "description", "records"}, "manifest")
    if value["format"] != FORMAT or value["origin"] not in ("synthetic", "user-recording"):
        raise ValueError("Unsupported format or origin")
    if not isinstance(value["description"], str) or len(value["description"]) > 1024:
        raise ValueError("description must be a string of at most 1024 characters")
    if not isinstance(value["records"], list) or not 1 <= len(value["records"]) <= 16:
        raise ValueError("Provide 1..16 independent records")
    values = [read_record(path.parent, record) for record in value["records"]]
    return value, values


def square_qam(qm):
    side = math.isqrt(2**qm)
    axis = 2 * np.arange(side) - side + 1
    real, imag = np.meshgrid(axis, axis)
    return (real.ravel() + 1j * imag.ravel()) / math.sqrt(2 * (2**qm - 1) / 3)


def make_demo(folder, example, seed, snr_db):
    records = []
    choices = list(PRESETS) if example == "all" else [example]
    for name in choices:
        qm = PRESETS.get(name)
        rng = np.random.default_rng(np.random.SeedSequence([seed, qm or 0]))
        identity = dict(capture_id=f"synthetic-seed-{seed}", stream_id=name, frame=0, slot=0,
                        direction="unknown", grant_id=f"synthetic-{name}" if qm else None)
        if qm:
            points = square_qam(qm)
            reference = rng.permutation(np.tile(points, 4096 // len(points)))
            iq = reference + (rng.standard_normal(4096) + 1j*rng.standard_normal(4096)) * math.sqrt(10**(-snr_db/10)/2)
            arrays = {"iq": iq, "reference": reference}
            segments = [[0, 4096]]
        else:
            t = np.arange(4096) / 1_000_000
            iq = np.exp(2j*np.pi*125_000*t)
            iq += (rng.standard_normal(4096) + 1j*rng.standard_normal(4096)) * math.sqrt(10**(-snr_db/10)/2)
            iq[1024:1536] = 0  # Missing samples, not measured zeros.
            arrays = {"iq": iq}
            segments = [[0, 1024], [1536, 4096]]
        array_file = name + ".npz"
        np.savez(folder / array_file, **arrays)
        records.append(dict(array_file=array_file, array_sha256=digest(folder / array_file), identity=identity,
                            kind="symbols" if qm else "time-iq", sample_rate_hz=None if qm else 1_000_000,
                            segments=segments, modulation=dict(qm=qm, mcs=None, mcs_table=None,
                            source="synthetic generator input; no radio grant" if qm else "synthetic tone; modulation not applicable",
                            binding=identity.copy() if qm else None)))
    value = dict(format=FORMAT, origin="synthetic", description=f"Seed {seed}; Es/N0 {snr_db} dB. Logical IDs only; no NR timing or decoder.", records=records)
    dump(folder / "recording.json", value)


def spectrum(iq, segments, sample_rate, requested):
    start, stop = max(segments, key=lambda pair: pair[1] - pair[0])
    length = min(requested, 2 ** ((stop - start).bit_length() - 1))
    if length < 8:
        return None
    window = np.hanning(length)
    transformed = np.fft.fftshift(np.fft.fft(iq[start:start+length] * window)) / window.sum()
    frequency = np.fft.fftshift(np.fft.fftfreq(length, d=1/sample_rate))
    return frequency, transformed, [start, start+length]


def present(value):
    return "unknown" if value is None else str(value)


def render(manifest, arrays, output, nfft):
    os.environ.setdefault("MPLCONFIGDIR", str(output / ".mplconfig"))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = []
    for index, (record, (iq, reference, mask)) in enumerate(zip(manifest["records"], arrays)):
        identity, modulation = record["identity"], record["modulation"]
        name = MODULATIONS.get(modulation["qm"], "unknown")
        origin = "SYNTHETIC ONLY" if manifest["origin"] == "synthetic" else "USER RECORDING: origin/metadata not independently verified"
        row = dict(index=index, origin=manifest["origin"], identity=identity, modulation=name,
                   qm=modulation["qm"], mcs=modulation["mcs"], mcs_table=modulation["mcs_table"],
                   modulation_source=modulation["source"], measured_samples=int(mask.sum()),
                   continuity="Unknown between segments/records. No stitching or gap filling.",
                   array_sha256=record["array_sha256"], fresh_decode=False)
        caption = (f"{origin}\n{identity['capture_id']} / {identity['stream_id']} | frame {present(identity['frame'])} "
                   f"slot {present(identity['slot'])} {identity['direction']} | grant {present(identity['grant_id'])}\n"
                   f"{name} | Qm={present(modulation['qm'])} | MCS={present(modulation['mcs'])} | table={present(modulation['mcs_table'])}\n"
                   f"Source: {modulation['source']}")
        fig, axes = plt.subplots(3, 1, figsize=(11, 10), layout="constrained")
        fig.suptitle(caption, fontsize=9)
        for part, (start, stop) in enumerate(record["segments"]):
            # Separate lines even when exported segment indices are adjacent.
            axes[0].plot(np.arange(start, stop), iq[start:stop].real, color="C0", label="I" if part == 0 else None)
            axes[0].plot(np.arange(start, stop), iq[start:stop].imag, color="C1", alpha=.7, label="Q" if part == 0 else None)
        axes[0].set(xlabel="Stored sample/symbol index (gaps preserved)", ylabel="Input units", title="Measured I/Q segments")
        axes[0].legend()
        transformed = spectrum(iq, record["segments"], record["sample_rate_hz"], nfft) if record["kind"] == "time-iq" else None
        if transformed is not None:
            freq, power, bounds = transformed
            axes[1].plot(freq, 20*np.log10(np.maximum(abs(power), 1e-15)))
            axes[1].set(title=f"One segment only: samples [{bounds[0]}, {bounds[1]}); Hann FFT",
                        xlabel="Frequency relative to DC (Hz)", ylabel="dB re input amplitude; not dBm")
            row["fft_sample_range"] = bounds
            np.savez(output / f"spectrum-{index:02d}.npz", frequency_hz=freq, fft=power)
        else:
            axes[1].text(.05, .5, "Spectrum unavailable: symbol block has no RF sample rate,\nor no individual segment has at least 8 samples.", transform=axes[1].transAxes)
            axes[1].set_axis_off()
            row["fft_sample_range"] = None
        axes[2].scatter(iq[mask].real, iq[mask].imag, s=4, alpha=.4)
        if reference is not None:
            unique = np.unique(reference[mask])
            axes[2].scatter(unique.real, unique.imag, marker="x", color="black", s=20, label="Provided reference points")
            axes[2].legend()
            ref_power = float(np.mean(abs(reference[mask])**2))
            row["reference_evm_rms"] = float(np.sqrt(np.mean(abs(iq[mask]-reference[mask])**2)/ref_power)) if ref_power > 0 else None
        axes[2].set(title=f"{name}, Qm={present(modulation['qm'])}: " + ("symbol constellation" if record["kind"] == "symbols" else "raw IQ scatter, not demodulated symbols"), xlabel="I", ylabel="Q")
        axes[2].set_aspect("equal", adjustable="datalim")
        filename = f"record-{index:02d}.png"
        fig.savefig(output / filename, dpi=130)
        plt.close(fig)
        row["image"] = filename
        rows.append(row)
    report = dict(format=FORMAT, origin=manifest["origin"], description=manifest["description"],
                  fresh_capture=False, fresh_decode=False, slots=rows,
                  limits="CPU inspection only. No RF acquisition, OFDM synchronization, channel estimation, LDPC/CRC or real-time qualification.",
                  runtime=dict(numpy=np.__version__, matplotlib=matplotlib.__version__))
    dump(output / "report.json", report)
    dump(output / "slot_summary.json", rows)
    with (output / "slot_summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["record", "frame", "slot", "direction", "modulation", "qm", "mcs", "mcs_table", "source", "identity_json"])
        for row in rows:
            ident = row["identity"]
            writer.writerow([row["index"], ident["frame"], ident["slot"], ident["direction"], row["modulation"], row["qm"], row["mcs"], row["mcs_table"], row["modulation_source"], json.dumps(ident, sort_keys=True)])
    content = '<!doctype html><meta charset="utf-8"><title>IQ inspection</title><h1>IQ inspection</h1>'
    content += '<p>' + html.escape(report["limits"]) + '</p><p><a href="report.json">Report</a> | <a href="slot_summary.csv">Slot summary</a></p>'
    for row in rows:
        content += '<h2>' + html.escape(f"Record {row['index']}: {row['origin']} / {row['modulation']} / Qm={present(row['qm'])}") + '</h2>'
        content += '<pre>' + html.escape(json.dumps(row, indent=2)) + '</pre>'
        content += f'<img src="{row["image"]}" alt="IQ diagnostics" style="max-width:100%">'
    (output / "index.html").write_text(content, encoding="utf-8")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    demo = modes.add_parser("demo", help="Generate explicitly synthetic examples")
    demo.add_argument("--example", choices=["all", *PRESETS, "tone"], default="all")
    demo.add_argument("--seed", type=int, default=2026)
    demo.add_argument("--snr-db", type=float, default=32.)
    viewer = modes.add_parser("view", help="Inspect a manifest or replay a saved input/recording.json")
    viewer.add_argument("--input", type=Path, required=True)
    for command in (demo, viewer):
        command.add_argument("--output", type=Path, required=True, help="New directory; existing results are never overwritten")
        command.add_argument("--nfft", type=int, default=1024)
    args = parser.parse_args(argv)
    if not 8 <= args.nfft <= 65536 or args.nfft & (args.nfft-1):
        parser.error("nfft must be a power of two in [8, 65536]")
    output = args.output.resolve()
    if args.mode == "demo":
        if not 0 <= args.seed < 2**32 or not math.isfinite(args.snr_db) or not -10 <= args.snr_db <= 80:
            parser.error("seed must be uint32 and snr-db finite in [-10, 80]")
    else:
        source = args.input.resolve(strict=True)
        if output.is_relative_to(source.parent):
            parser.error("Output must be outside the input recording directory")
        manifest, _ = load_capture(source)
    output.mkdir(parents=True, exist_ok=False)
    frozen = output / "input"
    frozen.mkdir()
    if args.mode == "demo":
        make_demo(frozen, args.example, args.seed, args.snr_db)
    else:
        copied = copy.deepcopy(manifest)
        for index, record in enumerate(copied["records"]):
            destination = f"array-{index:02d}.npz"
            shutil.copyfile(source.parent / record["array_file"], frozen / destination)
            record["array_file"] = destination
        dump(frozen / "recording.json", copied)
    manifest, arrays = load_capture(frozen / "recording.json")
    report = render(manifest, arrays, output, args.nfft)
    dump(output / "provenance.json", dict(input_manifest_sha256=digest(frozen / "recording.json"),
         implementation_sha256={name: digest(Path(__file__).parent / name) for name in ("ota_lab.py", "run_lab.py")},
         nfft=args.nfft, runtime=report["runtime"]))
    print(json.dumps({"gallery": str(output / "index.html"), "report": str(output / "report.json"),
                      "slots": [{"identity": r["identity"], "modulation": r["modulation"], "qm": r["qm"],
                                 "source": r["modulation_source"]} for r in report["slots"]]}, indent=2))
    return 0
