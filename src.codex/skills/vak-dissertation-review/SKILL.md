---
name: vak-dissertation-review
description: "Рецензия, нормоконтроль диссертации. Диссертация, автореферат, курсовая, дипломная работа, ВАК. Scientific work."
---

# Рецензирование научной и учебной работы (ВАК — по применимости)

Methodology for reviewing one scientific or student work, or a related document package. Select
the work type and review purpose first; use VAK degree requirements only where they apply.
The output is **рекомендательный** (advisory), never a qualification verdict. For a degree defense,
that decision belongs to the диссертационный совет and ВАК. The review includes **нормоконтроль**:
formatting control and normative-compliance control under the selected requirements.

**Contents:** [Input profile](#input-profile-and-applicability) · [Deliverables](#what-you-produce) ·
[Evidence](#from-evidence-to-a-finding) · [Discipline](#non-negotiable-discipline-the-hard-won-rules) ·
[Workflow](#workflow) · [Scope](#scope-honesty) · [Terms](#terms-and-abbreviations).

This file is the map. Each `references/` file holds the depth — read the relevant one when you
reach that part of the work; don't load all of them up front.

- `references/verification-discipline.md` — the non-negotiable verification rules (read FIRST).
- `references/review-dimensions.md` — the full checklist: what to inspect, dimension by dimension.
- `references/vak-norms.md` — ПП РФ № 842, ГОСТ Р 7.0.11, ГОСТ Р 7.0.5, паспорт специальности,
  publication criteria. These change — verify the current redaction before relying.
- `references/deliverables-and-pipeline.md` — an adaptable deliverable set, optional DOCX toolchain,
  and verification of the exact final artifacts.

## Input profile and applicability

Accept **1..N documents** under one applicability profile: work type and level, review purpose,
institution/program where relevant, current document identities and versions, and governing
requirements with their sources and scope. Record each document's role: review target, supporting
data, primary reference, prior expert review, or layout example, and which targets form a related
package. Apply the relevant dimensions to review targets; inspect other materials to the extent
needed for their stated use. An expert review supplies comments to recheck, not established truth;
a layout example supplies formatting guidance, not another scientific audit target. Do not invent
missing expert materials. If applicable sources conflict or their scope/priority cannot be
established, record the uncertainty without inventing a universal hierarchy. Use the source/version
discipline in `references/vak-norms.md` for normative claims.

| Input scenario | Review scope |
|---|---|
| Dissertation-only review of a current or corrected text without an autoreferat | Review that dissertation. Do not require a new autoreferat, count its absence as a defect, or create a review of it; pairwise identity checks are not applicable to this task. |
| Standalone autoreferat | Review the supplied text and its support. Identity with an unavailable dissertation remains unverified if requested; it is not required to complete checks supported by the autoreferat alone. |
| Coursework or diploma / graduation work | Use the assignment and applicable institutional requirements; do not impose dissertation novelty, VAK publication thresholds, council or degree criteria without an applicable basis. |
| Dissertation and autoreferat, or another related package | Review the actual targets and their stated relationships; compare only corresponding claims under comparable conditions. Supporting articles and data retain their assigned roles. |

For any incomplete package, distinguish an absent optional document (not a defect), an absent
document required for the stated purpose by an established applicable requirement (a documented
completeness gap), and unavailable evidence for a claim (the dependent conclusion stays unverified).
Identify the governing requirement before calling a document mandatory; uncertainty does not
establish an omission. Continue independently supported checks in all three cases.

For each requested dimension record applicability and check status (verified, unverified or not
performed); use `NOT APPLICABLE` only with a scope reason. An applicable check lacking evidence is unverified,
not inapplicable. A gap limits the dependent conclusion or deliverable at its stage; it does not
automatically prohibit the rest of the review. Preserve distinct experimental bases and configurations
when mapping results; do not merge them because a label or numerical value is similar.

## What you produce

For any agreed file output, read
`references/deliverables-and-pipeline.md` for the selected format and scope. Advisory text alone
does not require a document build.

Return the requested advisory findings with severity labels and proof under every note. The following **6-document** set is a reference for a full VAK package, not a mandatory count. Adapt names and split to the input profile; omit outputs for absent targets or inapplicable criteria:

1. **Замечания к диссертации** — formulas (render-checked), numbers, figures/tables, structure,
   references, numbering.
2. **Замечания к автореферату** — same dimensions for the автореферат + PDF/metadata passport +
   автореферат↔диссертация identity.
3. **Новизна / ВАК-аудит** — научная новизна (form + substance), паспорт-специальности fit,
   ПП 842 compliance, publication/patent registry, **§ степень разработанности (ДО → приращение)**.
4. **Русский язык и атрибуция** — language proofread + borrowings (заимствования) + internal repeats.
5. **Сводная рецензия** — executive summary + достоверность table + priority recommendations.
6. **Предложения по усилению работы** — constructive, forward-looking "how to strengthen" (outside
   the defect review).

Tone throughout: рекомендательный. Phrase findings as "рекомендуется…", not "обязан/провал".
Mark priority by consequence under §9 of `references/verification-discipline.md`. Record evidence
status and resolution separately. Label a supported issue or the urgency of an open question,
explain its consequence and keep the text label visible. A preference alone carries no defect rating.

## From evidence to a finding

For each decisive claim record what follows, under which conditions, what would change the
conclusion and which passages depend on it. Use the existing register. Choose the relevant checks
in §1 of `references/verification-discipline.md`. Keep an unresolved question local to its claim.

- Establish the rule, addressee, stage and required location before calling an omission a defect.
  A local example alone gives guidance. Thematic fit cannot establish the degree branch.
  A repeated passage calls for a comparison of its function, context, source and attribution.
  Similarity alone establishes neither copying nor priority.
- Test the inference as well as the evidence. Check excluded cases in a proof, the actual branch
  that produced a number, group composition and selection before generalizing a comparison.
  Separate automatic output from corrections made using the answer key. For a causal claim
  with competing explanations name a design or evidence that would distinguish them.
  Compare a summary with the original claim including qualifiers and quantifiers.
- In each applicable target trace notation, derivations and exhibits under J and O of
  `references/review-dimensions.md`. Check whether a shortened account changes the question,
  the role of an input or the conditions of a result. Distinguish a misleading change of meaning
  from an editorial preference or a separately established formal requirement.
- Match records by their identifiers and conditions. Distinguish independent units from repeated
  entries, and an aggregate from a claim about each unit. For a threshold, check the original
  values and the rule actually applied, including any tolerance. Keep enough digits to justify
  the decision. Rounding an upper bound down can invalidate it. A passing check under a looser
  rule can leave the stated claim unresolved. Report which claims the evidence supports,
  contradicts or leaves open. See §4 of `references/verification-discipline.md`.
- For a full page review of even one manuscript, account for every physical page, inspect the
  render and transitions, and test whether links and position words still identify the intended
  evidence. Give the distinct inspected count over the expected count and locate gaps.
  Attribute log observations to the log. An unviewed page stays open. Follow §11 after reflow
  or a change of evidence.

## Non-negotiable discipline (the hard-won rules)

These exist because each was learned by getting it wrong once. Full detail + the war stories are in
`references/verification-discipline.md`; the short form:

- **Proof under every note.** Identify the current claim's document/version and exact location,
  plus the exact relevant location in every supporting source. An internal comparison needs both
  locations. A title, DOI/URL or unbound instrumental result alone does not close a finding.
  Apply §1 of `references/verification-discipline.md`; missing support leaves it unverified.
- **Judge formula STRUCTURE by visual render, never by the OCR/text layer.** Cyrillic and math text
  layers can be damaged; misreading them produces false "errors". Render the page (`pdftoppm`) and look.
- **No fabricated references.** Every reference you propose (DOI, source for a textual parallel, a
  предшественник) must be one you actually retrieved this session. Target: zero fabrications.
- **Verify arithmetic with a calculator/Wolfram**, not by eye — units, conversions, percentages,
  trig. Cite the provenance triad for any computed value (formula/model · code path · inputs).
- **Prior-art separates OWN from OTHERS'.** Establish the exact claim, relative chronology and
  personal contribution. Own prior publication proves neither absence nor sufficiency of novelty,
  and a later own paper does not establish priority over an earlier result of others. Narrow the
  affected claim to the supported contribution; do not infer a verdict on the whole work or prescribe
  a unifying methodology. Follow §5 and read the work's own список литературы.
- **Adversarial review-loop at the boundary.** Before merging any batch of findings into the
  documents, use an independent, permission-scoped reviewer (human or separately authorized agent)
  to refute findings and catch overclaims or wrong anchors. Never transmit private source material
  or invoke a paid runner just because this workflow calls for independence. Without a permitted
  independent check, mark findings provisional and say independent readiness remains unverified.
- **Text and page anchors:** follow Unicode extraction and source-anchor checks in
  `references/verification-discipline.md`; rendering, not the text layer, controls formula findings.

## Workflow

1. **Ingest.** Establish the input profile above. Extract the supplied review targets and needed
   reference text into working files; locate the exact source versions for render checks.
2. **Pass per applicable dimension** (see `references/review-dimensions.md`). For each finding,
   capture document identity, claim type and source anchor as you go; use §11 of
   `references/verification-discipline.md` when revisiting an earlier review.
3. **Verify before writing.** Render formulas, run arithmetic, confirm each reference exists, check
   each norm against its applicable version and scope. Treat agent / external-model output as a hypothesis until you
   verify it.
4. **Boundary review-loop.** Use an available, authorized independent reviewer; leave independently
   unverified findings provisional and retain the exact source anchors.
5. **Prepare the agreed file outputs.** Run DOCX assembly only for a requested DOCX; reuse the
   selected toolchain and its source of truth, keeping requested equations editable. Do not add a
   DOCX requirement for PDF, XLSX or HTML output alone.
6. **Verify the exact final deliverables against their applicable format checks** in
   `references/deliverables-and-pipeline.md`, including readback and navigation where applicable.
   Inspect every page of a newly generated report; reuse unchanged-page evidence for a local revision
   only under that reference's conditions. Pending artifact acceptance does not close or invalidate
   an independent scientific check; factual closure follows the verification rules.
7. **Reconcile and report.** State what was covered, what stays out of scope (see below), and keep
   the tone advisory. When the current task has `work-items/active/<slug>/`, persist only the
   canonical VAK artifact there and return concise result/provenance for the root
   `agent-runs.jsonl`; do not duplicate it in `.reports/` or `.plans/`. With no active work-item, a
   meaningful standalone VAK result MAY use one `.reports/YYYY-MM/` summary; do not create a
   `.plans/` duplicate.

## Scope honesty

Some checks are **principally outside** a text/render/web review and need closed access or the
author — say so plainly instead of faking them: a full Антиплагиат.ВУЗ run, re-running the work's own
simulations or experiments, regenerating experimental data, full closed-database registries
(РИНЦ/Scopus/WoS over every publication), and co-author contribution verification. For prior-art and
reference existence, close them to the *feasible* limit (existence, completeness, open-source
priority) and label the residual as `ASSUMPTION (UNVERIFIED)`.

If the dissertation carries personal data, unpublished or embargoed results, or third-party confidential
material, keep verbatim excerpts minimal — only as much as a finding's proof needs — and never copy them
outside the user's own delivery channel (no external service, ticket, or log).

## Terms and Abbreviations

| Term | Meaning |
|---|---|
| ВАК | Высшая аттестационная комиссия (Higher Attestation Commission). |
| ГОСТ / ПП РФ | State standard / Government Resolution of the Russian Federation; applicability requires the governing source. |
| DOCX / PDF | Office Open XML word-processing document / Portable Document Format. |
| OCR | Optical character recognition, extraction of text from images. |
| DOI / URL | Digital Object Identifier / Uniform Resource Locator, used to identify and locate sources. |
| РИНЦ / WoS | Российский индекс научного цитирования / Web of Science, bibliographic indexes. |
| КРИТ / ВАЖНО / КОСМ | Critical / important / cosmetic advisory severity labels. |
| UNVERIFIED / NOT APPLICABLE | Evidence is insufficient for the applicable check / the check is outside the established scope. |
