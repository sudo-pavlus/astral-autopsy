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
