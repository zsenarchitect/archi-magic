# Guided tour, video record, stills and slides (issue #324)

The page plays a scripted camera tour over any model.
It records the tour as video.
It also exports fixed stills and one slide PDF.
The pilot page proved the shape on 2026-11-25.
No project data lives in this code.
The pure logic is the tour section at the end of
`viewer/viewer-core.mjs`.
The tests are `tests/tour-stills.test.mjs`.
The schema and loop are in [simulation.md](simulation.md).
Foot traffic is in [foot-traffic.md](foot-traffic.md).

## The tour

Click **tour** in the header.
Seven shots play in about 75 s:

1. Overview: a slow arc over the model.
2. Arrival: eye level from the lobby toward the station.
3. The station: an eye-level approach.
4. A room door: an eye-level approach.
5. The corridor at shift change: the clock jumps to 18:48.
6. Following a person: the camera rides behind a nurse.
7. The plan and its numbers: plan view with heat focus.

With foot traffic, each eye-level shot walks the floor and looks ahead.

Camera rules come from the pilot.
Eye height is 5.2 ft.
The lens is 46 degrees.
The horizon stays level on eye-level shots.
Motion eases with smoothstep on Catmull-Rom paths.
Each shot fades for 0.35 s at both edges.
One caption shows per shot.
Side panels step aside during the tour.
People within 3 ft of an eye-level camera are not drawn.
Eye-level shots and the eye still show the generated walls, ceiling and signs.
Heading turns cap at 35 degrees per second.
Press Esc to stop.
Esc restores the view, clock and heat state from before the tour.

With foot traffic, the anchors come from the model.
The lobby, first station and first room door set the shots.
Without foot traffic, the bounds set the shots.
The follow shot needs a visible person.
Without one, it plays its generic path.

## Tour config

Put the config in the model file.
Every field is optional.
Config shots replace the generic seven shots.

```json
"simulation": { "tour": {
  "eyeHeightFt": 5.2, "lensDeg": 46, "fadeSec": 0.35,
  "followRole": "nurse",
  "shots": [
    { "id": "entry", "caption": "Entry", "seconds": 10,
      "path": [[0, 20], [20, 20], [40, 24]],
      "lookAt": [60, 24] },
    { "id": "plan", "caption": "The plan", "seconds": 11,
      "projection": "parallel", "heat": "focus",
      "path": [[80, 0, 160], [80, 32, 160]],
      "lookAt": [80, 32, 0] }
  ]
} }
```

A shot needs a `path` of two or more points.
One `at` point with a `lookAt` also works.
Points are feet, `[x, y]` or `[x, y, z]`.
A missing z reads as eye height over the floor.
`lookPath` moves the look point along the shot.
`clockHour` jumps the foot-traffic clock at the shot start.
`heat` is `"focus"` or `false`.
`followRole` tracks a person of that role.
Bad shots drop and count in `droppedShots`.
Bad numbers fall back to the defaults.
The build check rejects only a `tour` value that is not an object.
Set `"enabled": false` to turn the tour off.

## Record the tour as video

Click **record**.
The tour plays and the page records it.
A 2D canvas combines the WebGL frame, the fade and the caption.
`MediaRecorder` captures that canvas at 30 frames per second.
The format is H.264 MP4 where the browser supports it.
Else the format is WebM.
No new library is used.
The record canvas is at least 1080 px tall.
The file downloads when the tour ends or stops.
Esc stops the tour and saves the part that played.

## Stills and slides

Click **stills** for three PNG files.
Click **slides** for one PDF.
The fixed views are plan, axon and eye level.
Plan is a parallel top view.
Axon is a parallel isometric view.
Eye level stands where the arrival shot starts.
Each render is 1920 by 1080 px.
The stats card and legend draw under each still.
A page stands alone in a deck.
The PDF holds the same pages as JPEG images.
Title and stats also write as real PDF text.
No card means no stats lines.
The code never invents numbers.

The PDF writer is `buildPdf` in the core.
It embeds JPEG bytes and writes a plain PDF 1.4 file.
A page with no JPEG stops the export with an error.
A silent empty slide is worse than a loud error.

## One command: page, video and stills

```
node "<this skill dir>\scripts\share-pack.mjs" <model.json> <out folder> --deny "<client name>"
```

The input is a model JSON file from the Revit or Rhino exporter.
The export is a separate step.
The command writes these files:

- `public.json`: a public copy of the model.
- `page.html`: the page to publish.
- `tour.mp4`: the tour, about 75 s. A browser with no MP4 support writes `tour.webm`.
- `stills.pdf`: plan, axon and eye-level stills.

The public copy keeps geometry, colours, known category words and numbers.
It drops names, families, levels, layers, parameters, notes and captions.
It drops station names and team names.
A check reads the public copy and the PDF text before the command reports success.
`--deny <word>` adds a word that no output text can hold.
Give it for each client, office or project name.
`--title <text>` sets the title. The default is `Model`.
The check reads no pixels. Look at the video and the stills.

The command needs Playwright and a local browser.
Chrome or Edge can record MP4.
`--browser <path>` selects a browser program.
With no browser, the command prints one line and writes nothing.
The command publishes nothing. The user publishes `page.html`.
See [public-embed.md](../recipes/public-embed.md).

## Test hooks

`__bim.tour` holds `get()`, `start()`, `stop()`, `step(dt)`,
`seek(t)`, `freeze(on)`, `record()` and `recording()`.
`__bim.stills` holds `get()`, `view(name)`, `pages()`,
`download()` and `slides()`.
See [test-hooks.md](test-hooks.md).

## Limits and not verified

| Limit | Value |
|---|---|
| Generic tour | 7 shots, 75 s |
| Eye height | 5.2 ft, level horizon |
| Lens | 46 degrees |
| Fade | 0.35 s at each shot edge |
| Turn cap | 35 degrees per second |
| Record size | at least 1080 px tall |
| Still size | 1920 by 1080 px, plus card and legend |

Not verified:

- A full-length 1080p recording in a foreground browser tab.
  The headless tests cover the format choice and the size.
  They do not prove encoder speed or file size on a real GPU.
- MP4 support varies by browser.
  WebM is the fallback, and the toast names the format.
- The tour feel in a real browser tab.
  Shot timing and captions need a human look.
- The one command on Windows, with a real GPU, or on a real Revit or Rhino export.
  It was run on a synthetic floor with software graphics.
- Stills on a model with no foot traffic.
  The views render; the card and legend stay empty.
