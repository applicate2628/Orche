# Scientific evidence method

Use only the sections relevant to the accepted scientific claim and its
parameter domain. The existing computational model package or scientific
conformance report is the carrier; add evidence by reference within that
artifact and its existing numbered claims, not a new packet or review gate.
The accepted model, claim, scope, evidence class and tolerances remain the
authority. The method does not authorize research acquisition, instrument
access, solver work, other professions, external calls or publication.

## Representation to computation

At each material boundary between a physical or mathematical domain, its
representation and an implemented discrete operator, specify the contract
needed to compute the accepted observable. For the selected cases:

- Identify the exact input representation and revision, its semantic entity
  identities and the corresponding variables, supports, conditions and
  parameter labels in the discrete model. State units/scales, reference
  frame, index and orientation/sign conventions where they affect meaning.
  Identify the geometric or representation owner and the model/discretization
  owner; the former does not select the governing equations or tolerances.
- Specify the mapping, transformations and their domain: for example,
  mesh entity to material/interface/boundary condition, local to global
  degree of freedom, basis orientation, constraint or interpolation map,
  or sampled observation to a computational input. Name what must remain
  invariant, what transforms equivalently, and what approximation or loss
  affects the observable. A noninvertible map is not necessarily a defect;
  account for discarded components when they could change the result.
  State behavior for relevant unmapped, ambiguous, degenerate or invalid
  inputs under the existing failure contract.
- In modeling mode, carry those requirements through the existing model
  claims to the geometry or representation implementer and Scientific
  Software Engineer. Specify the independently expected mapping result
  and applicable discriminating checks; naming a planned check does not
  establish its execution. When the delivered mapping and its authorized
  evidence are available within the accepted inspection or explicitly
  assigned conformance-review scope, check the actual mapping against
  that independent result, not just shape, counts or a round-trip using
  the same implementation on both sides. Use a valid relabeling,
  reorientation or equivalent representation and a distinguishable wrong
  association or sign where that risk matters. A structural topology pass, a residual
  convergence flag, or agreement after both routes reuse the same mapping
  cannot alone establish preservation of the scientific observable.

## Reference, measurement and uncertainty

Use the accepted evidence class for each claim. A proof states hypotheses,
quantifiers and the argument; an exact or manufactured solution checks the
specified method over its applicable domain. Numerical refinement or
reference calculations estimate actual error; experimental observations
answer a physical validation claim. Finite tests do not prove a universal
theorem. Independent code agreement does not establish physical validity.

For a claimed physical validation or data-dependent result, link the
actual independently originating observation or dataset and version to the
specific observable, specimen or case, selection and conditions. Record
measurement procedure, relevant instrument/reference calibration and
traceability, units, sampling range and resolution, preprocessing and
exclusions, and uncertainty components (including systematic effects and
correlation when material). State what is unavailable; a generated or
simulated value is not a measurement. Observations used to fit, calibrate
or tune the model are fitting evidence, not independent physical validation
of that fitted model. For an accepted physical-validation claim, use
independently admissible separate evidence for the claim and its parameter
domain, and document material shared provenance that limits independence.

Construct the comparison on the same physical or statistical quantity,
scope and convention, with the accepted metric and decision threshold.
Account for reference, measurement, model, discretization and numerical
uncertainties without counting shared errors twice or inventing an
uncertainty distribution. Compare discrepancies and uncertainty to the
preaccepted decision rule; overlapping intervals alone need not establish
equivalence. An inconclusive result, absent independent reference, or
different evidence class does not support a positive verdict on that
comparison or validation claim. When such a comparison is future work
in the accepted modeling assignment, record its reference and check as
planned or unverified; this neither asserts validation nor changes the
existing modeling gate or waives any explicitly required evidence. Report
the currently supported claim and the missing resolving evidence, rather
than changing the tolerance or discarding inconvenient observations.

## Comparable numerical cost

For an accepted comparative computational-performance claim, the
computational model owner supplies the common scientific task, observable,
norm or accuracy target, admitted parameter domain, and correctness
constraints. The Performance Engineer owns the measurements, workload and
budget under the existing role contract; the independent Performance
Reviewer owns the scoped performance verdict.

Choose the comparison that answers the stated question: equal accepted
solution quality to compare time and resources, equal resource budget to
compare quality, or equal problem/discrete size for a narrowly stated
scaling question. Equal numbers of unknowns, iterations or mesh elements
do not alone imply equal accuracy or useful work. If either solution fails
to meet the same accepted target, report the accuracy/cost tradeoff instead
of a speedup at equal quality. Separate proved complexity from measurements of
finite cases.

Name what each cost includes (for example, representation preparation,
assembly, factorization or setup, transfer, solve, postprocessing and
reusable work) and use equivalent scope and amortization assumptions.
Record the actual accuracy alongside time, relevant memory and resource
costs, convergence or failure outcome, and observed regime. Follow the
existing Performance Engineer sampling, baseline and environment rules;
do not add a second benchmark protocol or count an omitted stage as a gain.

## Reproducible handoff

Reference the exact accepted claim, input and artifact revisions,
independent reference identity and available raw observations, commands,
observed results, and applicable uncertainty or computation records.
Use the existing D3 reproducibility manifest only when its stated
conditions apply. Retain enough of the selected evidence to inspect or
recompute the deciding quantity without silently substituting a changed
dataset, mapping, physical convention or solver configuration. The
Analyst may gather factual provenance within approved read-only scope;
it does not decide the model or recommend an unadmitted method.

In explicitly assigned scientific-conformance review, map the existing
claims one-to-one to the existing S4 evidence verdicts. Distinguish
observable mismatch from missing admissible evidence and use the role's
existing overall decision. The method grants neither self-approval nor independent scientific,
performance or QA signoff.
