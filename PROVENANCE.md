# Source provenance and release scope

The initial repository README introduction is retained. The standalone viewer,
entry point, tests, IDE launch file and format documentation were newly authored
for this repository. No external radio-stack parser, private source history,
capture, operational configuration or dataset is included. Examples are generated
locally from mathematical QAM points and a complex sinusoid plus seeded noise.

NumPy and Matplotlib are installed as dependencies, not vendored source. Their
respective distributions retain their own licenses and notices, as do transitive
dependencies.

The original code and documentation in this repository are released under the
[MIT License](LICENSE). Third-party dependencies retain their own licenses.

The viewer is offline software, not a hardware-validated acquisition backend or a
complete NR receiver. Runtime outputs and user data are ignored by Git and must
not be added to a source-only publication without a separate data review.
