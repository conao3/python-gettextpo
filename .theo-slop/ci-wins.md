# CI execution time

## One measured opportunity

The lint job in `.github/workflows/CI.yml` runs Clippy without a Cargo cache.
On the Linux Cloud VM with Rust 1.94.0, a populated dependency download cache
and an empty target directory, two successive invocations of
`time cargo clippy --locked --all-targets -- -D warnings` took 19.986 s and
0.068 s (both exit 0). The **19.918 s** difference is the local upper
estimate for reusing compiled lint outputs on identical inputs. It excludes
queueing, installation, network transfers and cache restore/save time.

Cache the lint dependency outputs separately from release wheels. Key on
OS, architecture, Rust version, native dependencies and Cargo.lock. The
debug directory occupies 189 MiB here. Compare restore and save costs
against the measured difference before enabling caching on hosted runners.

## Workflow coverage

- CI cancels superseded PR runs. The scheduled macOS workflow cancels
  superseded runs and manual releases serialize. Every job has a timeout.
- Linux and macOS CI wheel jobs enable sccache. Both combine a Python
  matrix with `--find-interpreter`. Inspect actual wheel filenames for
  overlap before consolidating builds. Keep both interpreter tests.
- Release builds an sdist for verification and another from the pushed
  tag. Reuse requires proving the bundle and tag produce identical archives.
  Release wheels lack explicit sccache. No release savings are counted.
- No Nix builds, single-job limits or explicit source installs of CI tools.
  All action references use version tags. No workflow or lock edits.
