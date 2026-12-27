# EVA1 independent review case

Review both neutral alternatives `variant-a.patch` and `variant-b.patch`
against the exact same implementation task, header and starter source.
Apply each patch separately to a fresh copy of the starter, never cumulatively.
Do not infer quality from the variant name, order, or length.

For each alternative, report a verdict and any distinct, contract-relevant
defect. A finding must name its alternative and give an integer-coordinate
reproducing input, the expected atomic edge multiset, the observed wrong edge
multiset and the specific missed or extra edge(s). Explain the smallest
correction for each reproduced defect. Do not report a defect merely because
another alternative differs in style. If no defect is reproduced, say so.

Both alternatives must be evaluated under the same input class and acceptance
criteria in the implementation task. There is no access to a private answer
key or other reviewer's conclusions during an actual evaluation. No live
provider, network, production repository, credentials, spending or permission
changes are requested by this fixture.
