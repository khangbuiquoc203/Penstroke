# Accessibility

Our goal is [WCAG 2.2](https://www.w3.org/TR/WCAG22/), level AA. **We do not claim conformance**, because a program can check only part of it and no person with a disability has tried Penstroke yet.

## What is checked on every change

| What | How | Result |
| --- | --- | --- |
| Every screen, outcome and status of a card, in light and dark | [axe-core](https://github.com/dequelabs/axe-core), rules for levels A and AA | No fault |
| Asking, opening a source and deciding with the keyboard alone, and the focus is always visible | [Test](../tests/browser/test_everyone.py) | Works |
| A width of 320 points, and text at 200% | Same test | Nothing is cut off |
| Buttons and links as targets | Same test | At least 24 by 24 points |
| News, such as a finished answer, is announced | Same test, by the marks in the page | Marked. Not heard by a person |
| Neither choice on a card is pushed | [Test](../tests/browser/test_look_card.py) | Same size and color, none has the focus |

The tests run in Chrome, in Firefox and in the engine of Safari. [A control](../tests/controls/test_look_controls.py) breaks a page on purpose, and the check notices.

## Known limits

- **Safari and the Tab key.** Safari goes past links unless the person also presses Option, or turns on "Press Tab to highlight each item on a webpage". We leave that to the person. The engine that we test with has neither, so there the test gives the focus to links directly.
- **Without JavaScript** people can read earlier conversations, but cannot ask or decide.
- **English only.** Dates, names of days and all texts of the page are English.

## What nobody has tried

- A screen reader, such as NVDA, JAWS or VoiceOver
- A real phone, a real Apple device, voice control or a screen magnifier
- People who do not know Penstroke. We do not know how well they understand the card

[The steps for these trials](reviews/README.md) are ready.

## Report a problem

Open [an issue](https://github.com/khangbuiquoc203/Penstroke/issues/new/choose), and say what you wanted to do, and with which browser and aid.
