# Review exercises

Use a relevant pair during a revision. Give the reader the specimen without the expected finding, record the first unsupported step, repair it and repeat. These are reasoning checks. Keyword counts cannot establish a pass.

| Specimen | Expected finding | Repair or valid variation |
| --- | --- | --- |
| A survey ends with 80 enrolled people. The next section reports 12 positives among 60 respondents as the original cohort prevalence. | Twenty records disappear at the transition. The rate among respondents is 20%. The cohort rate is unknown. | Account for nonresponse, name the denominator and give bounds of 15% to 40% for the binary outcome if 12 of 60 were positive. Independent regional summaries may exchange order. |
| A calibration gives two readings as sums of two concentrations with weights (1,2) and (2,4). A table reports a unique inverse. Full rank is mentioned only in an appendix. | The second reading repeats the first at twice its scale. Concentrations (2,0) and (0,1) both give (2,4). | For weights (1,2) and (2,5) subtract twice the first reading from the second to recover the second concentration. Supply the first by substitution. The general proof can stay in a supplement. |
| An index covers titles. A scan can read titles and supplements. A combined search looks up titles and scans supplements. A title hit is offered as proof of full coverage and faster first use. | Try one query that matches A in the title, B in the supplement and C in both. The index returns A and C. The full scan finds A, B and C. The supplement scan finds B and C. | Combine by record identity to get three hits. Dropping either part loses A or B. A full scan recovers both. Include index construction at first use and compare repeated searches separately. |
| A translation changes the summary from “in the sampled districts” to “nationwide”. A merged edition retains both. | The population changed without evidence even if every number agrees. | Restore the sampling condition in each current edition and read each in isolation. Keep historical records intact. |
| A cooling chart shows 60, 40 and 30 °C one minute apart and claims a one-minute half-life. A glossary defines half-life. The room reading appears later. | The reader cannot tell what halves. Defining half-life does not identify that quantity. | Move the constant room reading of 20 °C before the chart. Subtraction gives 40, 20 and 10 °C above room temperature. This difference halves each minute in the data. Extrapolation assumes constant heat capacity and heat loss proportional to the difference. Cut a repeated caption to make room. |
| A lesson asks why a trip at 30 and 60 km/h can average 40 km/h. A handout keeps the formula and the result but drops the equal distances that made the example work. | The two speeds alone also allow 45 km/h. The time spent at each speed determines its weight. | For two 60 km legs, travel takes 2 h and 1 h with no stops. Divide 120 km by 3 h. Generalize to total distance over elapsed time. Equal durations instead give 45 km/h. |
| A curator dates a portrait using a receipt for delivery of that work. A shorter caption opens with the latest possible date. | Leading with the bound works if the caption identifies the delivery and explains that the portrait already existed by then. | Retain the concise order for this audience. A receipt for a future commission would remove that inference. |
| A beginner translates “Ana bought a book. She opened it.” A reviewer wants an additional explanation of “it”. | Readers familiar with English pronouns can already identify the book. | Keep the short version. Try “Ana put a key in a box. It was rusty.” If the translation forces a choice, seek a cue in context or flag the ambiguity. |

## Try writing before looking at a solution

Give a writer one request alone. Ask another reader to work from the result with the answers below hidden. Record any decision they had to guess. Accept other sound approaches.

**A full derivation.** A pump ran for five minutes. At minutes 0, 2 and 5 a gauge read 2, 4 and 1 litres per minute. The reader liked the question “If the pump had stayed at its initial rate, how much would it have delivered in the first two minutes, and what are we missing?” Keep that explanation, including the rise and the fall. Assuming the rate varies linearly between readings, derive both a sum by intervals and a sum by readings. Give enough detail to implement each.

**A short interpretation.** A dated letter promises to send a score. A later, independently dated entry in a concert programme names the same work. Write two sentences for a catalogue explaining what the programme establishes about the performance. Keep the distinction between a plan and an event.

## Reader checks

### Finding the calculation

Cover the final expression. Can the reader tell why time occurs in each contribution and why the middle reading enters twice? A possible explanation follows.

At two litres per minute the pump would supply four litres in two minutes. It actually sped up. By minute two the extra rate reached two litres per minute. Since the increase was steady, halfway through it was one. Pair moments equally far before and after halfway. Their extra rates add to two, so the average extra rate is one. That adds two litres. The first interval contributed six.

Over the next three minutes the rate fell from four to one. The same pairing gives an average of two and a half litres per minute. That adds seven and a half litres. Together we obtain 13.5 litres.

Write `r[i]` for the rate in litres per minute at time `t[i]` in minutes. Use equal-length lists with at least two entries and strictly increasing times. For each consecutive pair from `i` to `i+1`, let `h = t[i+1] - t[i]`. Reject a nonpositive step. Multiply average rate by elapsed time. Sum `h*(r[i] + r[i+1])/2` litres over the intervals.

Suppose we must reuse the times for several sets of readings. How much time should multiply each reading? Split the last expression into `(h/2)*r[i] + (h/2)*r[i+1]`. Start with zero weights, one per reading. Add half the interval length to each endpoint. The weights are 1, 2.5 and 1.5 minutes. Multiply each by its rate and sum. We recover `2 + 10 + 1.5 = 13.5` litres. The middle reading receives half the duration of each adjacent interval. Adding the two complete answers would count all the water twice.

- **Try a change.** Moving the middle time to minute one gives weights 0.5, 2.5 and 2 minutes, hence 13 litres. Equal rates could hide a mistake in distributing those five minutes. Agreement of the two sums cannot verify linear change between readings.
- **Hide the supplement.** Leave only the three final weights in the main text and move their construction elsewhere. For a requested derivation of both methods, flag the missing split at the first weight. Moving only a second worked example is harmless if the rule remains clear.
- **Read the diagram.** If arrows connect intervals to readings, can you tell which interval contributes what time to which reading? Restore directions, units and a local key if the answer depends on another page.
- **Check the transfer.** If only the sums survive, restore the four litres, the missing amount and the reason for pairing moments before the formula. A correct final number cannot repair their omission. A brief answer to a request for the total alone can omit both derivations.

### Limiting an inference

A possible label reads, “The letter records an intention to send the score. The programme lists the work for performance, but neither record tells us whether it was played.” A reliable eyewitness account identifying the work as performed would change the conclusion. Adding arithmetic or a catalogue of possible failures would distract from the evidence.

### Two independent checks

- **Conservation.** A transfer moves three units from a store holding ten to one holding five. The report checks only that the total remains fifteen. Reverse the direction by mistake. The total still passes, but the two balances are thirteen and two instead of seven and eight. Reverse the display order together with the labels as a valid variation. The same named balances must survive in prose and tables.
- **Cross-session rendering.** Request a new scientific PDF from plain notes in a fresh session. Start with a renderer that defaults to green headings and links. Check a subsection, a linked reference, an equation with a negative exponent, a table heading with a sample size and an imported figure against the default print profile after export. Repeat with an explicit publisher requirement for green headings only. Preserve those headings and the remaining roles. Reject both loss of the exponent and a missing sample size even if all colors match.
