// Generate scripts/revit_api_members.json from RevitAPI.dll metadata (TODO-9993).
//
// The JSON holds Autodesk API names only: every type under Autodesk.Revit.DB,
// its sub-namespaces, and the flattened public members (inherited included) of
// the types the skill scripts use. scripts/check_revit_api_members.py checks
// the scripts against it in CI, with no Revit installed.
//
// Regenerate when a script starts using a new Revit type, or to move the year
// window. Needs the .NET SDK and one RevitAPI.dll per year (from a Revit
// install, or the Nice3point.Revit.Api.RevitAPI NuGet package):
//
//   dotnet run scripts/generate-revit-api-members.cs -- \
//     --dll 2024="C:\Program Files\Autodesk\Revit 2024\RevitAPI.dll" \
//     --dll 2026="C:\Program Files\Autodesk\Revit 2026\RevitAPI.dll"
//
// Run from the repository root. Output defaults to scripts/revit_api_members.json.
using System.Collections.Immutable;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

var dlls = new List<(string Year, string Path)>();
var outPath = "scripts/revit_api_members.json";
var root = ".";
for (var i = 0; i < args.Length; i++)
{
    if (args[i] == "--dll" && i + 1 < args.Length)
    {
        var pair = args[++i].Split('=', 2);
        dlls.Add((pair[0], pair[1]));
    }
    else if (args[i] == "--out" && i + 1 < args.Length) outPath = args[++i];
    else if (args[i] == "--root" && i + 1 < args.Length) root = args[++i];
    else { Console.Error.WriteLine($"unknown argument: {args[i]}"); return 2; }
}
if (dlls.Count == 0)
{
    Console.Error.WriteLine("usage: dotnet run scripts/generate-revit-api-members.cs -- --dll 2026=<RevitAPI.dll> [--dll 2024=<RevitAPI.dll>]");
    return 2;
}

const string DbPrefix = "Autodesk.Revit.DB";
var allTypes = new SortedSet<string>();
var namespaces = new SortedSet<string>();
// type -> declared public members, and type -> base type (DB-relative), unioned over years
var declared = new Dictionary<string, SortedSet<string>>();
var bases = new Dictionary<string, string>();

foreach (var (year, path) in dlls)
{
    using var stream = File.OpenRead(path);
    using var pe = new PEReader(stream);
    var md = pe.GetMetadataReader();

    string FullName(TypeDefinitionHandle handle)
    {
        var def = md.GetTypeDefinition(handle);
        var name = md.GetString(def.Name);
        if (!def.GetDeclaringType().IsNil)
            return FullName(def.GetDeclaringType()) + "." + name;
        var ns = md.GetString(def.Namespace);
        return ns.Length == 0 ? name : ns + "." + name;
    }
    string? Relative(string full) =>
        full == DbPrefix ? "" :
        full.StartsWith(DbPrefix + ".") ? full[(DbPrefix.Length + 1)..] : null;

    foreach (var handle in md.TypeDefinitions)
    {
        var def = md.GetTypeDefinition(handle);
        var rel = Relative(FullName(handle));
        if (rel is null || rel.Length == 0) continue;
        // Compiler-generated and private nested helpers are not API surface.
        if ((def.Attributes & TypeAttributes.VisibilityMask) is
            TypeAttributes.NestedPrivate or TypeAttributes.NestedFamANDAssem) continue;
        allTypes.Add(rel);
        var parts = rel.Split('.');
        for (var cut = 1; cut < parts.Length; cut++)
            namespaces.Add(string.Join(".", parts[..cut]));

        if (!declared.TryGetValue(rel, out var members))
            declared[rel] = members = new SortedSet<string>();
        foreach (var mh in def.GetMethods())
        {
            var m = md.GetMethodDefinition(mh);
            if ((m.Attributes & MethodAttributes.MemberAccessMask) != MethodAttributes.Public) continue;
            if ((m.Attributes & MethodAttributes.SpecialName) != 0) continue;
            members.Add(md.GetString(m.Name));
        }
        foreach (var fh in def.GetFields())
        {
            var f = md.GetFieldDefinition(fh);
            if ((f.Attributes & FieldAttributes.FieldAccessMask) != FieldAttributes.Public) continue;
            members.Add(md.GetString(f.Name));
        }
        foreach (var ph in def.GetProperties())
            members.Add(md.GetString(md.GetPropertyDefinition(ph).Name));
        foreach (var eh in def.GetEvents())
            members.Add(md.GetString(md.GetEventDefinition(eh).Name));

        if (!def.BaseType.IsNil && !bases.ContainsKey(rel))
        {
            string? baseFull = def.BaseType.Kind switch
            {
                HandleKind.TypeDefinition => FullName((TypeDefinitionHandle)def.BaseType),
                HandleKind.TypeReference => ReferenceName(md, (TypeReferenceHandle)def.BaseType),
                _ => null,
            };
            var baseRel = baseFull is null ? null : Relative(baseFull);
            if (baseRel is { Length: > 0 }) bases[rel] = baseRel;
        }
    }
    Console.WriteLine($"{year}: {path} read");
}

static string ReferenceName(MetadataReader md, TypeReferenceHandle handle)
{
    var r = md.GetTypeReference(handle);
    var name = md.GetString(r.Name);
    if (r.ResolutionScope.Kind == HandleKind.TypeReference)
        return ReferenceName(md, (TypeReferenceHandle)r.ResolutionScope) + "." + name;
    var ns = md.GetString(r.Namespace);
    return ns.Length == 0 ? name : ns + "." + name;
}

// Flatten inherited members (DWGExportOptions.ExportOfSolids is declared on
// ExportOptions). Cycles cannot occur in a valid assembly; the seen set is a guard.
SortedSet<string> Flatten(string type, HashSet<string> seen)
{
    var result = new SortedSet<string>();
    if (!seen.Add(type)) return result;
    if (declared.TryGetValue(type, out var own)) result.UnionWith(own);
    if (bases.TryGetValue(type, out var baseType)) result.UnionWith(Flatten(baseType, seen));
    return result;
}

// Which types do the skill scripts use? DB.<chain> and direct DB imports.
var used = new SortedSet<string>();
var chainRe = new Regex(@"\bDB\.([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)");
var importRe = new Regex(@"from\s+Autodesk\.Revit\.DB((?:\.\w+)*)\s+import\s+\(?([^)\n]*)");
foreach (var file in Directory.EnumerateFiles(
             Path.Combine(root, "plugins"), "*.py", SearchOption.AllDirectories))
{
    var norm = file.Replace('\\', '/');
    if (!Regex.IsMatch(norm, @"/skills/[^/]+/scripts/[^/]+\.py$")) continue;
    var text = File.ReadAllText(file);
    foreach (Match m in chainRe.Matches(text))
    {
        var parts = m.Groups[1].Value.Split('.');
        for (var cut = parts.Length; cut > 0; cut--)
        {
            var candidate = string.Join(".", parts[..cut]);
            if (allTypes.Contains(candidate)) { used.Add(candidate); break; }
        }
    }
    foreach (Match m in importRe.Matches(text))
    {
        var sub = m.Groups[1].Value.Trim('.');
        foreach (var name in m.Groups[2].Value.Split(','))
        {
            var clean = name.Trim().Split(' ')[0].Trim();
            if (clean.Length == 0) continue;
            var full = sub.Length == 0 ? clean : sub + "." + clean;
            if (allTypes.Contains(full)) used.Add(full);
        }
    }
}

var membersOut = new SortedDictionary<string, List<string>>();
foreach (var type in used)
    membersOut[type] = Flatten(type, new HashSet<string>()).ToList();

// Written with Utf8JsonWriter: file-based apps disable reflection-based JSON.
using var buffer = new MemoryStream();
using (var w = new Utf8JsonWriter(buffer, new JsonWriterOptions { Indented = true }))
{
    void StringArray(string name, IEnumerable<string> values)
    {
        w.WritePropertyName(name);
        w.WriteStartArray();
        foreach (var v in values) w.WriteStringValue(v);
        w.WriteEndArray();
    }
    w.WriteStartObject();
    w.WritePropertyName("meta");
    w.WriteStartObject();
    w.WriteString("source", "RevitAPI.dll metadata (Autodesk.Revit.DB), names only");
    StringArray("years", dlls.Select(d => d.Year));
    w.WriteString("generatedBy", "scripts/generate-revit-api-members.cs");
    w.WriteString("note", "types: every DB type; members: flattened public members of the types the skill scripts use. A name must exist in at least one listed year.");
    w.WriteEndObject();
    StringArray("namespaces", namespaces);
    StringArray("types", allTypes);
    w.WritePropertyName("members");
    w.WriteStartObject();
    foreach (var (type, members) in membersOut) StringArray(type, members);
    w.WriteEndObject();
    w.WriteEndObject();
}
File.WriteAllText(outPath, Encoding.UTF8.GetString(buffer.ToArray()) + "\n", new UTF8Encoding(false));
Console.WriteLine($"wrote {outPath}: {allTypes.Count} types, {membersOut.Count} types with members, years {string.Join("+", dlls.Select(d => d.Year))}");
return 0;
