# External tools for photo and scan plans: status and licenses

Checked 2026-12-17. Licenses and activity change; check again before
you rely on a row. This skill bundles none of these tools. It takes
their output, or a hand-made record, and converts it to specs.

| Tool | Input | Output | License | State at check |
|---|---|---|---|---|
| Roomsmith (Rumeasiyan/roomsmith) | Room photos | Scaled floor plans, wall elevations, renders, a design report; runs as agents in Claude Code | MIT | Pushed 2026-08-27 |
| SpatialLM (manycore-research/SpatialLM) | 3D point cloud, or monocular video through MASt3R-SLAM | Structured walls, doors, windows, object boxes | Mixed: point cloud encoder weights CC-BY-NC-4.0 (non-commercial); Llama variant under the Llama 3.2 license; Qwen variant Apache-2.0 parts | Pushed 2026-06-26; NeurIPS 2025 |
| OpenHouse 3D (yunfanye/openhouse-3d) | Listing photo plus a hand-written plan description in Python | 3D house model and walkthrough video in Blender | MIT code | Pushed 2026-09-26; needs Blender 5.2.x and manual plan code |

## What this means for office work

- Roomsmith and OpenHouse 3D code is MIT. A person may run them on
  office work. Read the current license file first; a repository can
  change its license.
- SpatialLM model weights carry CC-BY-NC-4.0 parts. That is a
  non-commercial license. Do not use SpatialLM output for paid work
  unless the office holds a separate commercial agreement. A free
  study or a personal test is a different case; the user decides,
  with the warning in front of them.
- OpenHouse 3D does not read the plan from the photo by itself. A
  person writes the plan description by hand. Treat its output as a
  hand-made record with a render attached.
- No tool in this list measures a room. Each one estimates size
  from images or a point cloud. The scale reference and the site
  measure stay with the user.

## Sources

- https://github.com/Rumeasiyan/roomsmith (license and push date
  read through the GitHub API, 2026-12-17)
- https://github.com/manycore-research/SpatialLM (license section
  of the README; encoder weights CC-BY-NC-4.0)
- https://github.com/yunfanye/openhouse-3d (license and push date
  read through the GitHub API, 2026-12-17)
