# Running the scripts

This text moved from `SKILL.md` without change. The short rule in `SKILL.md` still applies; this file adds the detail.

## Script loader notes

- The loader reads the file inside Revit and runs it in the same namespace. The script still reads `inputs` and sets `result`, so the run returns the normal result.
- If the loader fails (for example, the runtime cannot read the file), do not retype the script. For a `run_query` script, run the file with the CLI: `pyrevit agent run "<skill dir>\scripts\<script>" --mode=query --revit=<year>`. For a `run_modify` script, stop and tell the user. Do not run a model change outside `run_modify`.
- A script that has `SCRIPT_VERSION` returns it as `scriptVersion`. Compare it with the file. If they differ, stop and tell the user.
- Use the same loader for the dry run and for the real run. Do not edit the file between the two runs. If you edit it, run the dry run again.
- Scripts that import a module of this folder (for example `dry_run_content`) need `workspace` = the absolute path of this skill's `scripts` folder.

## Running the scripts from a terminal

The MCP tools (`run_query`, `run_modify`) are the normal path. For the exact `run_query` argument names, see the sample query skeleton in `am-revit-api-docs`. `run_query` takes `script`, not `code`. The pyRevit CLI runs the same scripts:

```powershell
$pr = "$env:APPDATA\pyRevit-Master\bin\pyrevit.exe"
& $pr agent run <script.py> --mode=query   --revit=2026
& $pr agent run <script.py> --mode=dry_run --revit=2026 --inputs='{\"preview_path\":\"C:/work/x.preview.json\"}'
& $pr agent run scripts/read_ownership.py --mode=query --revit=2026 --inputs='{\"inputs_path\":\"C:/work/own-inputs.json\",\"out_path\":\"C:/work/own.json\"}'
```

In Windows PowerShell 5.1, write the inner quotes of `--inputs` as `\"` and use forward slashes in paths.

Give a script that writes a file an absolute path that you chose. A relative path or `%TEMP%` resolves inside the Revit process, not in your work folder (issue #85). Keep the returned `result` small and write a large result to a file, as `read_ownership.py` does with `out_path` (the result-size rule in `am-revit-api-docs`, "Query budget").

Both engines work. Under IronPython, the agent runtime cannot return non-ASCII text (for example "Café"). The scripts then escape the text (`\u00e9`) and set `"escaped": true`. The compute and compare commands restore the original text. A file that `read_ownership.py` writes to `out_path` holds the real text and has `"escaped": false`.
