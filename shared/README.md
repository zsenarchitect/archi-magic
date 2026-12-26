# Shared parts

A part is a file or a folder in `shared/` that more than one skill uses. An installed skill cannot
read files above its own folder. Thus each skill holds a copy of the part in `<skill>/_shared/`.

**Edit the part here, never in `_shared/`.** The sync script writes over each change in `_shared/`.

## Add a part

1. Put the file or the folder in `shared/`, for example `shared/apps/demo/card.md`.
2. Add the part to `$AmSharedParts` in `scripts/lib/shared-files.ps1`. The key is the skill folder.
   The value is a list of paths below `shared/`:

   ```powershell
   $AmSharedParts = [ordered]@{
       'plugins/<plugin>/skills/<skill>' = @('apps/demo')
   }
   ```

3. Run `scripts/sync-shared-files.ps1`.
4. Run `scripts/check-skills.ps1`.

## Paths and links

- Write each entry in one way only: `plugins/<plugin>/skills/<skill>` for the key, and a path with
  `/` for the part. Use the same case as on disk. Do not use `.`, `..` or `\`.
- The copy has the same path below `_shared/` as the part has below `shared/`. A relative link
  between two parts works in the source and in the copy. Add the two parts to the same skill.
- A skill reads the copy, for example `_shared/apps/demo/card.md`.

## Remove a part

Remove the part from the list, then run `scripts/sync-shared-files.ps1`. The script removes each
file in `_shared/` that no part on the list explains. It also removes a file that you added there.
