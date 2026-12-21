# Source provenance and release scope

The initial repository README introduction is retained. The standalone viewer,
entry point, tests, IDE launch file and format documentation were newly authored
for this repository. No external radio-stack parser, private source history,
capture, operational configuration or dataset is included. Examples are generated
locally from mathematical QAM points and a complex sinusoid plus seeded noise.

NumPy and Matplotlib are installed as dependencies, not vendored source. Their
respective distributions retain their own licenses and notices, as do transitive
dependencies.

No project-wide license grant has been declared in this staging repository.
The maintainer must choose and review licensing before public distribution; this
document does not relicense the initial README or any third-party material.

The viewer is offline software, not a hardware-validated acquisition backend or a
complete NR receiver. Runtime outputs and user data are ignored by Git and must
not be added to a source-only publication without a separate data review.
