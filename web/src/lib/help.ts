// Texts of the « i » on each page (those of the settings come from the API with their field).
// Rule: an explanation lives in an « i » next to its title; only states and figures stay on the page.
// Light markup: see components/markdown.tsx.
const CHOICE = `A click **writes your choice to Kura at once**, without the LLM.

- **Accept**: the category Classy proposes.
- **Keep**: the current one, confirmed.
- **Other… + Apply**: the one you pick.

It becomes a *human* classification: Classy **never** changes it. If the note was edited since the last run, Kura refuses and the page says why.

*Confidence* = how many passes of the LLM chose the proposal.`;

export const HELP = {
  review: `Notes Classy is unsure about. ${CHOICE}`,
  errors: `Notes Classy could not read or classify.

- **Retried** automatically at each run that reads the whole list, after the others (at least every hour).
- You can also classify them yourself.`,
  disagreements: `Notes **you** classified, for which Classy proposes another category. Yours stays in place until you decide. ${CHOICE}`,
  runs: `A run reads the list of notes from Kura and classifies **what is new or changed**.

- **Run now**: reads the whole list at once.
- A **scheduled run** first asks Kura what changed, and stops there when nothing did (the whole list is still read every hour). If it changed nothing, it leaves no line here.
- **Reclassify all**: every note again, even unchanged (long). Your *human* classifications stay.`,
  byStatus: `Where each note stands in Classy.

- *ok*: settled.
- *review*: your choice is needed.
- *disagreement*: Classy differs from your classification.
- *error*: could not be read or classified.`,
  byCategory: 'Notes per category, as Kura had them at the last run or after your last choice.',
  history: `The **last 30 runs**.

- **Classified**: notes done / notes to do.
- **Written**: classifications changed in Kura.
- **Review**: notes left for you, disagreements included.
- **Errors**: notes that failed; **Error**: why the run itself stopped (0 = nothing).
- **Renamed**: notes moved, recognised without the LLM.
- **Purged**: notes gone from Kura.`,
  admin: 'Saved settings apply **from the next run**; schedules and logs **at once**.',
  categories: 'The categories of Kura, **as of the last run**. A higher level is more sensitive.',
  chartCategories: 'Number of notes per category, with its **level**: higher = more sensitive.',
  chartAgreement: 'Number of notes by how many **passes** of the LLM chose the proposal.',
  chartSpeed: '**Seconds per note** for each run: lower is faster.',
  chartVolume: 'Number of notes classified by each run.',
};

export const TILE_HELP: Record<string, string> = {
  Notes: 'Notes known to Classy. *Settled* = nothing left to do on them.',
  'To review': 'Notes Classy is unsure about: **your choice is needed**.',
  Disagreements: 'Notes for which Classy proposes another category than **yours**. Yours stays.',
  Errors: 'Notes that could not be read or classified: to fix or check. Retried at least every hour.',
  Speed: 'Average time per note, over the last measured run.',
  'Last run': `How the last run ended.

- **Green**: complete.
- **Orange**: stopped before the end, the next run does the rest.
- **Red**: failed.`,
  'Next run': 'The next scheduled run, in Paris time. Schedules are set in *Administration*.',
};
