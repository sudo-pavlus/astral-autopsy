# Houses redesign (visual novel), run 1: skeleton

Owner decision (not up for debate): the scroll page becomes a night map of houses. Only the front end changes; `web/data`, the export, the narration and every number stay as they are.

## What makes this hard

1. **Two kinds of hash.** Routes (`#/astrologer`) and the page's own anchors (`#chance`, `#disclaimer`, `#cert-machine-title`, `#main`) share `location.hash`. In houses mode, an anchor opens the house that holds the element (via `history.replaceState`, so no extra history entry) and scrolls to the element. In the linear page (`#/read`) the browser handles anchors as before, and the page stays linear.
2. **Hidden acts and their observers.** The acts mount lazily with IntersectionObserver and redraw with ResizeObserver, so a section hidden with `hidden` (display: none) starts or redraws when its room shows it. Nothing inside an act changes.
3. **The narrator's "current section".** It is the section crossing the line one third down the viewport. The room's chrome is moved into the room's own section as its first child, so that line falls inside the room from the start. The hub sits inside `#opening`, so the hub counts as the opening.
4. **Escape conflicts.** The certificate and trace panels close on Escape (`document`, `preventDefault`), and the contents menu stops propagation. The houses listen on `window` and ignore handled events and form fields.
5. **Hotspots under object-fit: cover.** The map box keeps the image's ratio (from `image_size`) and covers the frame, and the hotspots are placed in percent of that box. On phones and tall screens the whole map is shown at full width, with the doors listed below it.
6. **Two rooms share one section.** The theatre and the belief room both use act V's section: the theatre hides `#belief`, and the belief room hides `#autopsy-head` and `#autopsy-body`.
7. **A stale zoom.** A navigation token cancels a zoom that was overtaken by a newer navigation.

## Decisions

- `#/` (or no hash) is the hub, `#/<house>` is a room, `#/read` is the linear page, and any unknown route is the hub.
- The theatre room shows act V and then the closing (methods, sources, disclaimer).
- The root attribute is `data-houses` because the Stages already use `data-view`.
- Visited houses are stored in local storage under `astral-autopsy:visited`, through `src/audio/prefs.ts`. That file stays the only place that names the storage.
- Image budgets: the house illustrations get their own budget (2.5 MB total; 360 KB for the map, 300 KB for each other image). The first-view budget still measures what it measured before. The hub's map is reported next to it (first view plus the map: 418 KB).

## Files

`src/houses/model.ts` (pure logic: houses, guard, routing, zoom), `src/houses/controller.ts` (DOM, injected dependencies), `src/houses/index.ts` (browser wiring), `src/styles/houses.css`, and the tests `tests/unit/houses.test.ts` and `tests/unit/houses-controller.test.ts`.

# Run 2: the rooms (dialogue, evidence, the Machine's timeline)

## What makes this hard

1. **Words that must not drift.** Beats quote the narration captions, which are loaded at runtime. A changed caption could bring a digit or winner language on screen. `resolveBeats()` falls back to the built-in text whenever a loaded caption breaks the beat rules, and a test keeps the built-in text identical to the caption files.
2. **Hiding the evidence without breaking the acts.** While the beats are shown, the act's content after the room's chrome is `display: none` by CSS (`html[data-room-stage="dialogue"]`). The acts mount lazily and redraw on resize, so they start when the evidence appears. No act markup was moved or wrapped. The linear page never gets `data-room-stage`, so it looks exactly as before.
3. **The skip link is a hash link.** `#room-evidence` would go through the router and reopen the room. Its click is handled (preventDefault) and the hash stays the room's route.
4. **In-page links into a room** (for example `#cert-machine-title`) open that room on its evidence, past the beats.
5. **Keys.** Enter/Space go on only on the dialogue box or the room heading. Shift+Enter goes back. Enter on Back/Next is the button's own click, so it does not double-step.

## Decisions

- The beats are in `src/houses/beats.ts`. Each beat is a narration cue (`cue`), a page lead (`lead`, word for word or shortened) or a master's framing line (`frame`). They contain no digits and none of `BANNED_WORDS`.
- A room is remembered as heard only when its last beat is reached. Skipping does not count. The record is in local storage under `astral-autopsy:heard`, through `prefs.ts`.
- Sound uses the existing narrator, which already plays a section's narration when its room opens. The dialogue box does not mirror the live caption (optional in the brief; not done).
- Evidence frames are CSS only, scoped to `[data-houses="room"]`. They use each component's existing title and expand. Method plates are not framed again, because they already have their own frame.
- The Machine's room shows `MACHINE_TIMELINE` (design labels, `src/houses/machine-room.ts`). It also shows each pre-registered Machine certificate's test block through the existing `testBlockView()`, and the room-only label "Dashed line: trained with the answers in view, not a test". Both are hidden on the linear page (`.room-only`).

## Files

`src/houses/beats.ts`, `src/houses/dialogue.ts`, `src/houses/machine-room.ts`; changes to `controller.ts`, `index.ts`, `audio/prefs.ts`, `main.ts`, `index.html`, `houses.css` and `tokens.css`; tests `tests/unit/dialogue.test.ts`, `tests/unit/machine-room.test.ts` and one added case in `houses-controller.test.ts`. `scripts/shoot.mjs` now saves `room-<id>-dialogue.png` and `room-<id>-evidence.png` and checks the first beat, the speaker, the skip link, the hidden evidence, the focus order, Enter, skip, and reduced motion. `scripts/axe-scan.mjs` scans every room in both states.

## Known limits

- The "The evidence" focus target shows an underline when it takes keyboard focus, not an outline. It is a heading, not a control.
- The dialogue box does not show the live narration caption while the voice plays.

## Run 3 (polish; summary added by the orchestrator, Kiro ran out of time for it)

- Phone header below 800 px: brand, menu, Motion and Sound as 44 px icon buttons (words kept for screen readers);
  "Read as one page" also in the menu (`#mode-link-menu`), kept in step with the header link.
- Phone hub: the map is sliced per house; each door is a large card showing its own crop of the night map with
  the numeral, name and one line; the small overview map stays on top; the list remains the fallback.
- Desktop hub: labels sit below each house; the one-line text shows on hover/focus; numerals stay visible.
- Leaving a room fades its narration; no room narration continues on the hub.
- Rooms: a lighter scrim over the middle of the interior; every text block on its own opaque panel.
- The evidence heading uses the theatre's focus ring.
- Live caption: while a room's narration plays, the dialogue box shows the current cue as the narrator's line
  (no live-region announcement); the beats resume after the voice; Back/Next hand control back to the beats.
- CSS 19.0 of 20 KB gzipped (dead rules removed; budget not raised).

## Run 4 (match the inked illustrations)

- Inked frame on the dialogue box, the portrait frame and the hub labels: a 3 px dark stroke (`--ink-w`,
  `--c-ink`), the gold hairline inside it (`--ink-inner`), square corners, no soft glow. Focus ring unchanged.
- Portraits: `filter: contrast(1.12) saturate(0.8)` and an inset dark vignette at the frame edge, CSS only;
  image files untouched.
- Hotspots: each `.hub__spot::before` is `max(100%, 44px)` in both directions, centred on the drawn rectangle,
  at every width. The link keeps the rectangle, so label and building do not move. On phones the belief and
  vigil areas overlap by about 10 px at 375 px (the later one wins); the labelled doors stay the phone targets.
- Footer after `<main>`, both modes: "Illustrations generated with Google Gemini for this project." (no link).
- No README hero image in the rooms (tested).
- Tests: `tests/unit/houses-run4.test.ts`.

# Menu round, run 3: the belief room gets the menu

## What makes this hard

1. **480 files, one at a time.** Only `menu/index.json` loads when the room comes near; a Combo file loads when a sky state is chosen (and the pick's file for the scene). Tested with a counting fetch and in `shoot.mjs`.
2. **Unavailable combinations.** The index's `unavailable` reasons are shown next to the disabled radio; the checked choice is never disabled (its reason replaces the certificate, with a "Show that rule" button when `same_as` is set). A `same_as` may point to another unavailable key; the guard allows any grid key.
3. **Order of the scene.** The caveat (`pick.before_reveal_text`, which holds E and n) comes before any number of the pick; then its development line; then its test block, whatever it says.
4. **Words.** Beats built here are parts: literal parts have no digit and no winner language (tested); data parts are the files' Display and text fields. The scene title "the best of the menu" is the only place the word "best" appears in the menu copy.

## Decisions

- `src/data/menu.ts`: types, `checkMenuIndex`, `checkCombo` (no verdict, no test p, a known test block), the picker model (`choices`, `lookup`, `stateGroups`), and `comboView`. Plain names for mappings, groups and markets live there (the index has no group labels).
- `src/acts/belief.ts`: the picker and the certificate (development block: Sharpe, its own Chance median, one-sided p, the detection limit, the 1x curve in its Chance cloud; test block: Sharpe, its own test Chance median, above/below and the block's text). The same section serves the room and the linear page.
- `src/houses/menu-scene.ts`: `sceneBeats(index, combo)`; the dialogue takes data beats through a new optional `extra(house)` dependency, appended after the house's own beats (`data-beat="data"`).
- Fixtures: a small synthetic menu (three states, 28 Combos, sealed test blocks, a twin, a pick); manifest `availability.menu` is now `built`.

## Known limits

- The Combo files carry no detection-limit sentence (`dev.certificate` has none), so that row reads "not in this rule's data". The export should add it.
- The certificate's verdict text from the export says "beat … of … shifted calendars"; it is data and shown as is.
- Leverage (2x/3x curves, liquidation days) and the Combo's trades are in the files but not shown yet.
