# 0022. Basecoat as the design kit, as one unchanged file

- **Status**: accepted
- **Date**: 2027-01-01
- **Decided by**: the owner chose the style from pictures of a sketch. The building agent compared the kits
- **Touches**: the front door, the part to protect most. Changes how pages look, not how they are made ([0017](0017-web-interface.md))

## Question

Our own style sheet was plain and looked unfinished. Which free design kit should the pages use?

## Criteria

1. Isolation and control: works under today's content policy, so no inline styles or scripts, and nothing from another address.
2. Little to add to the front door, and little to review.
3. Has what we need: conversation, card, field, notice, and a dark appearance.
4. Modern look, free licence, active project.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Keep our own 3 KB style sheet, and improve it | Nothing to add. Good design is slow work, and we are not designers | Assumed |
| **Basecoat 1.5.2** | MIT. The look of shadcn/ui as plain CSS, without React or a build. A sketch in Chrome and Edge broke no rule of our policy, and axe-core found no accessibility fault in it. First published in May 2025, and mostly by one author | Tested |
| daisyUI 5.8.3 | MIT, plain CSS, a large community. Its usual setup needs Node and Tailwind, and its look is more playful | Documented |
| Tabler 1.8.8 | MIT, mature. Made for dashboards | Documented |
| Web Awesome 3.16.0 | MIT. Needs scripts for every component, and some parts are paid | Documented |
| shadcn/ui with its chat components, or assistant-ui 0.16.1 | MIT, the richest choice for chat. Examples are for React, so the front door would get a second language, a build and many packages. The base library says that its helper for strict policies does not cover inline style attributes | Documented |
| Pico CSS 2.1.1 | MIT, tiny. The project is archived | Documented |

## Decision

Basecoat's ready-made file, unchanged, in [`src/penstroke/look/`](../../src/penstroke/look/). Our own [`site.css`](../../src/penstroke/look/site.css) adds the layout.

- **The whole file**, although we use a part: 328 KB, or 34 KB compressed. Anyone can compare it with the original by its hash, and a test does. A smaller file would need a build.
- **Its scripts are not used.**
- **Only these files are compressed, never pages.** Pages hold the request token together with text that others can influence, which is what the BREACH attack needs.
- **Browsers keep the files, but ask each time whether they changed.** Pages are still never kept.
- **"Confirm" looks no stronger than "Reject"**, although most kits suggest it. A person who clicks the obvious button without reading is a risk that [the design](../architecture.md#16-open-risks) names.
- **Our colors replace the kit's greys, in a file of our own.** Navy and blue come from [the brand](../../brand/README.md), and a test compares them. The letters stay those of the device: the brand's font would be one more download on a first visit.
- **The files are in a folder of their own**, because the test sign-in shows them too and must not contain the front door's code.

## Best argument against

The kit is young and depends on one person. If it stops, nobody fixes its faults but us.

## Look again when

An update of the kit breaks the policy or accessibility, or we need parts that only exist for React. Its names follow shadcn/ui, so a kit with that look can replace it.

## Sources

All read on 2027-01-01. Versions, licences and dates come from npm and GitHub.

- Basecoat: [introduction](https://basecoatui.com/introduction/) and [installation](https://basecoatui.com/installation/)
- daisyUI: [installation](https://daisyui.com/docs/install/)
- shadcn/ui: [AI elements](https://ui.shadcn.com/docs/ai-elements)
- Base UI: [helper for content policies](https://base-ui.com/react/utils/csp-provider)
- [BREACH attack](https://www.breachattack.com/)
