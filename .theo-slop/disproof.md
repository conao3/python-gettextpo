# Independent review of f920d402e837b89ac7d3f5c0ed7b135ff04d0466

2 survived, 3 disproved, 0 vetoed.

## 1. Uninserted messages retain native allocations (survived)

`src/lib.rs:223,458-460`

PoMessage stores a raw pointer without Drop. Creation sets the owner to None. Only successful insertion transfers ownership to a file. Iterator results already retain an Rc, and FileHandle frees the native file. The standalone optional metadata test drops an unattached message. The missing-ID and invalid-domain tests retry with the same handle, so failed insertion must leave it usable.

To distinguish allocator retention from live allocations, I called Debian libgettextpo 0.23.1-2 through ctypes and measured glibc mallinfo2().uordblks after 100 warmups per case. Three blocks of 50,000 discarded po_message_create results added 17,600,016, 17,600,000 and 17,600,000 bytes. The control created a file, iterator and message per iteration, set an ID, inserted, freed the iterator and freed the file. Each block added zero bytes. This isolates the native lifetime independently of Python RSS.

The public gettext-po.h has no standalone message destructor. Require a supported cleanup strategy before implementation. A blanket free would risk corrupting file-owned handles and would miss nested allocations.

## 2. Descriptor failures can damage the destination undetected (disproved)

`tests/test_main.py:237-263`

The test name promises more than it checks. The final Bonjour read cannot detect earlier truncation. But po_file_write_v2 propagates render errors before write_contents opens the destination. The pipe, probe and duplicate failures therefore leave it untouched. The proposed sentinel would improve regression coverage only. No current truncation bug or deterministic speedup was established. Preserve the retry and timeout.

## 3. Two loops copy null-terminated string arrays (disproved)

`src/lib.rs:186-194,770-784`

Both loops call required_string and propagate conversion failures. FileHandle snapshots domains once and insertion updates that cache. PoFile.domains and explicit-domain lookup depend on it. po_format_list produces an independent list tested for c-format. Neither traversal is dead. Sharing the pointer walk is optional refactoring with no demonstrated correctness or timing benefit.

## 4. Generic module documentation (survived)

`src/lib.rs:822`

Git history traces the exact generic module sentence to 58c1f0c (maturin init). It is leftover template text exposed as the native module docstring. Limit cleanup to describing the GNU gettext PO bindings. Preserve the GIL rationale, gil_used setting, module name and every registered symbol.

## 5. Four flag bindings always return success (disproved)

`src/lib.rs:684-714`

The four Ok paths are infallible after PyO3 argument extraction, but each function performs a distinct public native operation. The stubs already expose bool and None. PoFile.find_message uses the obsolete getter, and the context lookup test exercises both getters. The setters are public even without local callers. Changing internal return types has no demonstrated user benefit or measured win. Keep all four and their argument checks.

## API

The native stub matches the recorded snapshot. All 60 class, function and alias names match Rust registrations. Keep the aliases, sum_as_string, range APIs, PoFile and PoHeader interfaces, including editable message handles. Local usage cannot rule out downstream callers.

## Timeouts

No victim sleeps found. Preserve all three 60-second subprocess limits. No veto applies.

## Batch lookup

Recomputing the 12 supplied ratios gives a 32.08x median and 26.64x third-smallest ratio. This compares a separate batch algorithm to repeated scans. No shipped batch caller exists. A full index loses early return and can decode later invalid strings. Native edits can stale stored keys or obsolete flags. Reject a cache or API expansion. The benchmark was not rerun.

## CI

CI.yml runs Clippy without a Cargo cache. A second local invocation reuses an unchanged target directory. No hosted cache transfer or invalidation costs were measured. Wheel overlap and release archive equivalence remain unverified. No workflow or lock action.

## Scope

Reviewed all six Stage 1 artifacts. Counts cover the five audit.json findings. Disproved includes accurate observations that do not qualify for action. Native measurements and static checks were independent. Rust tooling was unavailable, so the Python extension suite was not rerun.
