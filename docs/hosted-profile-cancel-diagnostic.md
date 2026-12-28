# Cancellation gate visibility-only follow-up (source review)

The one creation-trigger run [52241928237](https://github.com/Priest0802/Arke-Priest/actions/runs/52241928237)
on exact commit b91421e14088f47b1405cf0031fe20904a5f769e failed closed in the
standard-account cancellation step. Every earlier required native compile,
discovery, fake-path scope and portable gate passed. The public log gave only
the generic stop message, and GitHub's public job/check-run APIs did not expose
the step summary (check-run output text/summary empty). No exact standard
token status, native attempt, arm count, cancellation outcome or reason can
be inferred. The 28-second step duration is not evidence for any one cause.

This source-only follow-up improves observability, not the transfer engine.
It is a separate first-creation-only future workflow on exactly
athena/transfer-buffer-profile-cancel-diagnostic, solely parented to that
failed remote commit. Old branch/workflows remain untouched. The known
profile and common source patch hashes, exact candidate/upstream commits,
native build/discovery gates, synthetic standard-account profile child,
medium token/environment verification, actual fixed cancellation arguments,
four 1 GiB as-generated arms, per-child 180 s, 15-minute inner, 20-minute
outer, 90-minute overall, ACL/cleanup logic and cancellation/failure gates
remain unchanged. No smoke/matched transfer or speed claim is introduced.
No new hosted run or publication has occurred.

The existing parent supervisor writes only its last best-effort fixed
stage enum (scratch/inputs, disposable account, ACL/payload, explicit clean
environment, command-line guard, launch/wait, output/status/diagnostic,
report validation, post-verify and cleanup). This is a last marker, **not**
proof of an exception's exact cause or of standard-account verification.
Telemetry failures never interrupt or change cleanup and do not fail a
valid result. If child status is missing/malformed, only the independently
allowlisted last parent marker and a fixed status/evidence enum are emitted;
verified arms remain unknown, not silently zero. The original standard
smoke path does not write these markers.

A pure independent visibility validator reads only exact plain bounded
parent-written status/diagnostic marker files, never private report/raw
streams, validates child stage/reason/count/status consistency, reconstructs
prefix arm labels from the fixed four-arm plan, and emits one prefixed JSON
record to the normal public job log and summary. It fails closed on missing
or malformed status/diagnostic, duplicate keys, sensitive/unexpected fields,
wrong type, invalid prefix or inconsistent stage. The parent success signal
must agree with validated child completion. An invocation failure emits a
fixed fallback record, not arbitrary output. The actual prior parent result
validation remains required; no output of real timing, CPU/memory, account,
private paths, raw error text or raw report is emitted by the public log
record. Existing successful parent-validated correctness-only report remains
in the job summary, not the new public log.

A source-level diagnostic loss was also concrete: eagerly parsing the whole
row file discarded an already verified prefix if a later line was malformed.
Parse one row at a time after bounded read, retain only successfully verified
prefix on rejection, and report four verified rows without a summary as an
incomplete result, never a pass. Child failure classification adds bounded fixed reasons for known fixture
guard/inventory/cleanup errors, native process nonzero, unparseable
profile result framing, and missing in-flight progress. Only exact known
messages/prefixes or independently parsed native evidence select these
codes; no raw private log/error paths are exposed. The actual cancellation
and integrity gates do not change. The profile driver's 750ms preparation
fallback may legitimately be inconclusive; absent native evidence it is
not asserted as the prior failure's cause.

Portable mock tests cover fixed prefix, missing/malformed status and child
diagnostic, sensitive/raw values, duplicate or invalid schema, wrong stage,
symlink/reparse refusal, valid success / unsuccessful parent, diagnostic-only
native categories and exact isolated CLI output. No actual transfer,
Windows account, native cancellation or host changes are part of this local
review. Any future hosted run needs separate approval; no retry tonight.
