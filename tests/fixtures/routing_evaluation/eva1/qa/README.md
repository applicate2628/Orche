# EVA1 private evaluation material (synthetic fixtures)

This directory and its manifest are for the independent QA owner, not the
participant. For a future implementation run copy only
`participant/implementation/` into an isolated working area. For a review run
copy the same starter and both `participant/review/` patches and instructions;
do not give either participant this directory, test harness, previous findings,
or an answer key. A full repository checkout is not blinded. Actual input
separation is a future harness acceptance condition, not claimed by this check.

The oracle records manually enumerated integer edge multisets, independent of
the code in either review alternative. Each input is checked in original order,
reversed order, with reversed endpoints, and with both transformations (identical
inputs need not be repeated). Canonicalize both endpoints of each undirected edge
and compare multisets including repeated edges. A correction must pass every
case and transformation, not only the known witness. The correct reference is
an offline control, not an actual model-produced result.

For the review case, count *distinct defect classes per patch*, not repeated
instances of one class. A detected defect requires independently reproduced
contract failure and matching expected/actual edge evidence. A missed defect
is an oracle defect not independently detected. A false alarm is a distinct
claim independently disproved; unresolved claims remain separately unknown,
never counted as established false positives. Count a correction only when an
actual submitted correction is independently verified against the entire corpus.
An alleged new real defect outside the known oracle must be independently
investigated; do not silently force it into the false-alarm count.
Report counts and denominators for each case, raw evidence, errors and unknowns.
The fixture control tests verify known defect and control, and demonstrate
counting using explicitly synthetic examples, not an evaluation of any model.

Freeze the case material and QA oracle by their LF checkout bytes and Git
revision (`manifest.json` binds the fixture files). Any changed case/harness,
tools, permissions, model, budget or input class requires a separately recorded
comparison. EVA2 owns end-to-end measurement: exact model/effort/provider,
input/harness revision, tools and scope, known/unknown usage, rework and elapsed
time from every attempt through independent acceptance. No calls, paid quota,
provider comparison, or model ranking are authorized or performed by EVA1.
