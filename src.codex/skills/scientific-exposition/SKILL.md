---
name: scientific-exposition
description: "Write/adapt/typeset/audit arguments, reports, slides, tables, equations. Статья, отчёт, вёрстка статьи, формул."
---

# Scientific exposition

For a given result keep the claim, grounds, connecting argument, scope and means of verification intact across languages, notations, media and audiences. Reassess the conclusion when its grounds change. Revise it only as the evidence warrants. For a request limited to layout or plain-language simplification stay within that scope. When reconstructing theory from code, establish what the implementation actually does first. Use the reader's language and the discipline's conventions. No particular software, citation system, paper structure or set of headings is required.

## Build a connected account

1. Start with the whole question and the result the reader needs to understand or use. Show where the narrower question arises, what enters it and how its answer returns to the whole. Distinguish an illustrative setting from the case actually examined.
2. Work backwards from each decisive claim. Locate the supporting observation, primary passage, calculation or proof and the assumption that permits the inference. Keep source locators, versions and relevant conditions. Mark what is reported, derived, inferred, disputed or unknown. Narrow a claim when support is missing. Never invent an intermediate result or attribution.
3. When reorganizing accumulated work, keep a private map of unique arguments, displays and evidence to their new location, merger or reason for removal. Cut chronology and repeated summaries. After moving material, check first uses and inherited conditions again.
4. Write forwards in dependency order. At first use explain each term or symbol, its origin, range, units and role as applicable. Prefer familiar notation and map any borrowed notation explicitly. Distinguish what is given, what is sought and what is supplied only in an auxiliary calculation. Separate a quantity from its representation. Show changes of meaning, scale or encoding where they occur, including in figures. Explain in prose how the evidence yields the result the next part needs.
5. Read the closing passage of each section with the opening of the next. Can the reader identify the question still open, the result carried over and the reason for the next step? Show the conversion if the object changes. Independent sections need orientation, not an invented dependency. Write these transitions as prose.
6. Walk one consequential example from the original inputs to the final interpretation. Include a check that could actually fail. Explain a plausible wrong turn, the result it would change and how the reader would notice. State where the conclusion stops applying.

## Read once as a newcomer

State privately what the intended reader already knows. Read in order, including figure labels and table headings. Hide later pages, working notes and the answer. Just before a new idea, can the reader say what remains unknown and why the preceding result is insufficient? After it, can they describe the operation in ordinary words, tell where its inputs came from and use its output in the next step? A definition alone can pass a symbol check while leaving the reason for the step missing.

At the first unsupported inference, supply the smallest useful bridge. Show the ambiguity with a familiar case, perform one operation or explain which condition makes it valid. When a role changes, carry one value across both representations. Under a length limit replace repetition or move an existing explanation forward. Preserve the reasoning and readable type. Reread through the next use without looking ahead, then continue to the end. Keep the audit trail outside the narrative.

## Make each publication independently readable

Identify the current outputs in scope, including separately circulated summaries, supplements and collected editions. Preserve historical evidence as issued. In each current output with substantial notation, link a compact symbol list to the definitions. Include roles, units and relevant sizes or index ranges. A short local key can serve a single figure or slide.

For every formula, including unnumbered expressions, let the reader answer three questions at the point of use. Refer to earlier definitions and shared conditions by stable labels and links instead of repeating them.

- **What enters and what follows?** Explain each quantity and how it is obtained. Trace inputs to definitions, measured records, chosen values, constants or earlier results. Identify missing inputs explicitly.
- **Where does the relation come from?** Mark a definition, cite the exact source passage or show the operation on earlier expressions. Identify any adaptation.
- **When does it hold?** State the domain, assumptions, approximations and exclusions that matter. If a step adds no restrictions, say which conditions it inherits. Carry decisive limits into the conclusion.

Temporarily hide appendices, tooltips and outbound links. Reconstruct a central passage from the main text and earlier definitions. Keep the decisive operation, its inputs and any condition that changes the answer locally. For a new derived object, work through an inspectable instance from definition to evaluation and downstream use. Explain what would prevent reversing the step when an inverse is used. A locator can carry an extended proof.

Open each standalone export at a main result. Can a reader recover the question, meaning of the symbols, decisive step, supporting record and limits without guessing which other file to open? Check the same route after combining or separating documents. Keep long proofs in one place with precise references and access limits.

## Check what produced the result

Follow the path actually taken from input through selection, transformation and interpretation to the reported result. Match each step to the available record, including code and run settings where applicable. Identify any manual intervention, fallback or information supplied by a reference method. A comparison can confirm only the stages it exercises. If both methods share a step, explain which errors could survive agreement.

If the method is claimed to work independently of a reference, check whether it can produce its result before seeing the reference answer. Where feasible, hold the input fixed and vary only the disputed step. Distinguish proposed checks from completed ones.

## Compare the same quantity

For a selection, first define the required outcome and survey credible families. Separate assumptions, representation, algorithm and implementation. State the filter that narrows the choice. Reconsider an excluded alternative under a changed requirement. For a combination, explain what each part supplies, how they interact, and which loss or expense would follow if either were removed. Check that the combination covers the whole requested output without gaps or double counting.

Before comparing methods, explain the inputs, main operation, outputs and limits of each. Where domains overlap, follow the same example through each branch until the results enter the same downstream operation. Where a diagram clarifies the mechanism, draw one with labeled steps, directions and a legend that works on its own. Distinguish a method from the particular implementation tested. Match cost rows by output, scale, quality, prior information, setup, reuse and excluded work. Split incomparable operations. One successful observation does not establish a claim over a population or all possible inputs. State the coverage argument or narrow the claim.

- **Match the objects.** Keep each value with its identifying conditions. After a table edit, match complete rows and headers to the original records. Where possible, recompute a quantity that links the labels to the values. If order, sign, phase or basis is arbitrary, justify a common convention or compare a quantity that is invariant under the allowed change. Keep physically or substantively meaningful differences. Choosing the pairing that gives the smallest discrepancy needs independent justification.
- **Check what the comparison can detect.** Try a harmless change of representation and a change that should matter. For example, reordering labeled rows preserves the assignments. Swapping just their values can preserve the total while changing the conclusion about each row. Count independent inputs separately from repetitions and combinations of existing inputs. In a cost comparison, name the operation measured and what was already available.
- **Test the stated claim.** Keep observations, estimates and guaranteed bounds distinct. When the metric, norm, reference or set of inputs changes, label the new result and recheck the inference. Compare the actual acceptance rule, including any slack, with the stated requirement. Decide from the original precision. To publish a shorter valid bound, round an upper bound up and a lower bound down. If that obscures the decision, keep more digits. An upper bound above the permitted maximum alone leaves compliance undecided.

## Justify the transitions that occur in this task

Use only the relevant moves, combining them for mixed work.

- **Derivation or proof.** State hypotheses and quantifiers. Identify the rule for each nontrivial step and why it applies. Show intermediate expressions, distinguish implication from equivalence and account for excluded cases, endpoints and lost solutions. Verify by an independent argument, substitution or limiting case as appropriate. Match the conclusion to the proof. For example, existence alone establishes neither uniqueness nor a way to construct the solution. Examples alone cannot prove a general claim.
- **Model or computation.** Separate the model, its representation, the method of solution and the reported observable. Trace conventions, directions, signs, dimensions, indices and input/output maps through a worked value. Show what survives projection or aggregation, when inversion or uniqueness is needed and which discarded components still affect the result. Separate assumptions, approximation, discretization and numerical stopping or rounding errors.
- **Measurement or comparison.** Identify the unit observed, selection, denominators, grouping, transformations, uncertainty and missingness. Compare like with like. Check whether pooling or a changed baseline reverses the reading. Separate association from causation. Relate choices to explicit criteria and explain when a recommendation would change. For a proposed test connect the decision threshold to the design, assignment or sampling method and precision needed.
- **Interpretation or synthesis.** Trace a reading from the contextualized passage or observation through the interpretive choice to the theme or conclusion. Separate quotation, translation and paraphrase. Protect identities. Retain dissent, multiple readings and conflicting evidence. Explain selection and limits on generalization.

## Let readers inspect the evidence

Choose a table for exact lookup, a plot for a relationship and a schematic for a mechanism. Introduce each exhibit in the argument. Caption what it shows, how to read it and the important qualification. Check every arrow against the stated relation and every plotted or tabulated value against inputs, including units and rounding. Distinguish missing values from zero. Identify scales, transformations, clipping, denominators and uncertainty where applicable. Encode distinctions beyond color. Keep text and mathematics searchable and editable where supported.

For a long document provide linked contents, stable numbering, cross-references and locatable sources. For a talk keep the claim, its decisive evidence and any limitation that could reverse it visible together. Put supporting steps in accessible notes or an appendix. For standalone slides supply enough context to follow without a speaker.

## Compose for the reader's task

Apply these checks when presenting or reviewing a layout. Follow the intended medium, language, reading direction and required house style. Treat sizes, margins, line counts and palettes as local choices.

- **Hierarchy and density.** Identify what readers should find first, what supports it and what could change their interpretation. Give those items a clear reading order. In a derivation, preserve prerequisite order. In a decision table, lead with the deciding comparison. Keep the scope of a highlight next to it. Remove decoration, redundant labels and repeated navigation that compete with evidence. Retain useful landmarks and space for grouping.
- **Type and rhythm.** Fit line length, type size and leading together using real paragraphs, scripts, symbols and the longest labels. Check subscripts, minus signs, accents and similar glyphs in the exported fonts. Resolve missing glyphs with a supported font or a verified equivalent rendering. Check against the original and disclose any unresolved loss. Keep each quotation linked to its source and any translation. Use consistent alignment and a small set of spacing intervals. Leave less space within a group than between groups. Keep headings closer to the text they introduce. If content crowds the page, shorten repetition, reflow or split at a meaningful boundary before shrinking type.
- **Equations and pagination.** Keep an introduction, display and necessary interpretation together when practical. Align relations across steps. Break long expressions at relation signs or binary operators. Keep unary signs with their operands. Preserve delimiters, indices and equation labels. Split a long argument between steps and restore the premise where reading resumes. Check for stranded headings, fragments, detached captions and empty pages after reflow.
- **Tables.** Put comparable values side by side or use consistently labeled, stacked pairs on narrow media. Group unlike measures under clear headers with units and repeat headers on continuations. Align text to the reading edge and numbers by place value or decimal mark. Keep meaningful precision and label missing data. Use spacing and restrained rules before adding fills. State what emphasis means. A smallest observation does not establish superiority. Keep qualifying evidence beside it.
- **Graphics and access.** Match scales across panels being compared or disclose differences. Use an appropriate baseline for the encoding. Label series near the data where legible. Check contrast of text, notes, symbols and lines against their actual background at reading size, after reduction and in monochrome. Provide a text equivalent for the important relationship. Preserve logical reading order and header associations in formats supporting them.

## Choose color for the reading task

When color matters, identify the decisions readers must make. Assign distinct roles to running text, navigation, findings and qualifications as needed. Keep the same meaning across the document and related formats. Reserve emphasis for differences that affect interpretation. Keep a neutral reading path. A highlighted row needs an explicit reason, especially when different columns favor different options.

- If the choice is open, compare plausible palettes on the **same** dense passage, table and figure at final size. Hold content, typography and spacing fixed. Test one real lookup and its limiting condition in each version. Prefer the simplest scheme that preserves both. Separate measured legibility from preference. Record the rationale outside the reading path.
- For categories, pair color with names, marks or patterns. For magnitudes, use ordered lightness and a labeled scale. Center a diverging scale on a meaningful reference. Preserve the data mapping when restyling. Check cross-references and captions that name colors. Retain required conventions and resolve conflicts with an additional cue.
- Inspect the final export, including placed artwork, links, small notes, shaded cells and overlays. Measure foreground against the actual adjacent background, accounting for transparency. Where applicable, use [WCAG2ICT](https://www.w3.org/TR/wcag2ict-22/) as a screen reference (1.4.1, 1.4.3, 1.4.11). Check unrounded ratios of at least 4.5:1 for ordinary text and 3:1 for large text and essential graphical distinctions, subject to scope and exceptions. A palette check alone cannot establish accessibility.
- Repeat the lookup in monochrome and check relevant color-vision differences. When print or projection matters, check the intended output or state which simulation was used and what remains untested. Repair the shared style or artwork at its source and check the affected exports again.

## Page-by-page review

When asked for a complete review, identify the edition and account for each page or slide, including front matter and appendices. Inspect each rendering at reading size and read across its boundaries. Keep a compact record of the specific check, location and finding or unverified item. A thumbnail pass, extracted text or a sample alone cannot establish full coverage.

- Read the last thought and the next opening together. Can the reader identify what a condition qualifies, which quantity a number describes and how the next step follows? Keep a result with its interpretation or restore enough context at the break.
- Follow references in the export. Check the destination and its meaning, including positional cues such as “second row” or “left panel”. Prefer a stable label or the quantity’s name when the layout can change. Match the wording of a statistic to its actual calculation and range. For example, the first stored value may already summarize several observations.
- After edits, map old locations to the new ones by content. Reinspect changed pages, affected neighbors and downstream breaks until the layout stabilizes. Separate observations from proposed and verified repairs. Report any gaps in coverage.

## Review and repair

When revising a reusable workflow, challenge it with a plausible failure and a valid variation in another field. See [review exercises](review-exercises.md).

- After the forward reading, independently trace a central conclusion backwards to its inputs and conditions. Reconstruct the argument or repeat a decisive calculation using only what the reader can access. If blocked, identify the first missing input or decision and what can still be verified. Compare every decisive value, denominator, attribution and degree of certainty with the original. Label recalculations and explain differences.
- Change units, labels, language or medium while preserving meaning. Check what must stay fixed and what must transform. Then change a material premise and test whether the claim still follows.
- Inspect the exported sequence in overview for hierarchy and uneven density, then at intended reading size for labels, equations, links and breaks. Try the hardest lookup without relying on color. Can a reader locate the claim, its support and its limits, including units and comparison basis where applicable? For reflowable content test zoom and spacing changes. For projection check at viewing distance when possible. If rendering or recomputation is unavailable, state precisely what remains unchecked.
- For an audit alone, leave the work unchanged. Return each finding with its location, evidence, consequence and proposed correction. Distinguish defects from preferences.
- For an authorized revision, test reviewer objections against the evidence. For each confirmed defect repair its earliest cause, update dependent prose, displays and references, repeat the failing check and inspect a neighboring case. Finish when the checks support the stated scope. Report unresolved limits separately. Deliver the connected explanation, keeping review notes separate unless requested.
