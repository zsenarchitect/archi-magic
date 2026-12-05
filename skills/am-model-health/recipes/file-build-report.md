# Recipe: report the Revit build each file was saved in

A BIM execution plan (BEP) can fix one Revit build for all firms. The host model and each linked model must be saved in that build. The model facts query reports the build of the running Revit (`app.VersionBuild`). It does not report the build of each file. This recipe reports the build in which each file was last saved. It flags each file whose build differs from the BEP build.

Every step is read-only. No step opens a model in Revit. No step changes a file.

## When to use

- The user asks "which Revit build is each link saved in?".
- The user asks "does every file match the BEP build?".
- A link shows a version warning, or the team suspects a mix of builds.

## Before you start

- Ask the user for the BEP build. Accept a build code such as `20230405_1134`. Accept a year such as `2025` (this checks only the saved-in year). If the user has only a name such as "2024.2", ask for the build code. The script cannot map an update name to a build code.
- The result holds file names. It holds no folder paths. Use it only where the project allows sending file names to the AI provider.
- For a cloud model, Revit must have loaded the model before. The check reads the local cache copy. It does not read the cloud.

## What the check reads

| Item | Source |
|---|---|
| Saved-in year | `BasicFileInfo.Extract(path).Format` (Revit 2019 and later). This is the year only. |
| Saved-in build | The `BasicFileInfo` stream of the file. The Revit API has no build property for it. The script reads the stream from the OLE compound file, with no Revit call. |
| File of a link | `RevitLinkType.GetExternalFileReference().GetAbsolutePath()`, then `ModelPathUtils.ConvertModelPathToUserVisiblePath`. |
| File of a cloud model | The newest `.rvt` under `%LOCALAPPDATA%\Autodesk\Revit\Autodesk Revit <year>\CollaborationCache`. The match is by model GUID or file name. |
| Running build | `app.VersionBuild`. The report shows it for comparison only. |

Revit 2024, 2025 and 2026 have the same members (`BasicFileInfo.Format` since 2019, `ExternalFileUtils.GetExternalFileReference`). No year has a build property on `BasicFileInfo`.

## Steps in Revit

1. Call `get_context` for the Revit PID. Confirm the active project. Call `get_skill("revit-scripting")`.
2. Check the `run_query` schema for a `workspace` input. If it exists, set it to the `scripts` folder of this skill. If it does not exist, use "Steps without Revit" for files on disk.
3. Run `scripts/read_file_builds.py` as a read-only `run_query`. Pass `{"bep_build": "<build from the BEP>"}`. Optional inputs:
   - `cache_roots`: a list of `CollaborationCache` folders. The default is every Revit year folder under `%LOCALAPPDATA%`.
   - `include_host`: `false` skips the host model.
   - `scan_bytes`: the size of the fallback scan (see "Limits").
4. Parse the JSON string once. If the response is truncated, call `get_run`.
5. Report one row for each file: name, role (host or link), saved-in year, saved-in build, `source` and `flag`.
   - `flag` is `match`, `mismatch`, `unknown` or `not_checked`.
   - `source` is `path` (the file at its path) or `cache` (a local cache copy).
   - `summary.distinct_builds` lists every build found. `summary.mixed_builds` is `true` when there is more than one.
6. For each `mismatch`, tell the user which file differs and which build it has. The user decides what to do. Do not upgrade, resave or reload anything yourself. Any change goes through `am-safe-change`.
7. For each `unknown`, say why. `status` gives the reason: `no_file` (no file at the path and no cache copy), `not_found`, `not_found_in_limit`, `not_ole` or `unreadable`.

## Steps without Revit

Use these steps for files on disk, for example cache copies that you have found. The command reads only the header of each file.

1. Run `python scripts/file_build_report.py --bep-build <build> <file.rvt> [<file.rvt> ...]` with a real Python 3.
2. Read the JSON. The exit code is 1 when a file has a different build.

## How to read the result

- The build is the date and time part (`20230405_1134`). A hash or `(x64)` after it is ignored in the comparison.
- A file with no date in its build text (for example `Development Build` or `1515(x64)`) is flagged `mismatch`. The text is in the `build` field. Some Autodesk sample files have such text.
- The saved-in build is the build of the last save of that file copy. A cache copy can be older than the cloud version. Tell the user when `source` is `cache`.
- A host model that is open in Revit has its last saved build on disk. The unsaved state in memory is not in the file.

## Limits

- The script reads the `BasicFileInfo` stream through the OLE directory. If that fails, it scans the first `scan_bytes` bytes (default 4 MiB) for the UTF-16LE text `Build:`. The stream can sit at the end of a large file. The scan cannot see it there and reports `not_found_in_limit`. It never guesses.
- Tested on 36 Autodesk sample files of Revit 2024, 2025 and 2026. The OLE read found the build in all of them. In 2 files of one year, the stream sits at the end of the file (near 68 MB of 69 MB).
- A cloud cache folder layout is not documented by Autodesk. The script walks up to 8 folder levels and 20,000 files, skips folders that end in `_backup`, and matches by GUID or file name.
- A link that Revit has not loaded, or a link whose cache copy does not exist, has no readable file. The row is `unknown`.
- Not verified in a live Revit: `BasicFileInfo.Extract` on links and on cache copies. A failure there leaves `api_format` empty. The build still comes from the header.

## Related

- [recipes/bep-sync.md](bep-sync.md): the model facts and the document check.
- Issue #229 (BEP facts) and issue #357 (this check).
