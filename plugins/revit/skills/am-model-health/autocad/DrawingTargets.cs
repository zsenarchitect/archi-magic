using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;

namespace ArchiMagic.AutoCAD;

// Read-only. Writes the exact handles and old values that an edit request needs.
public static class DrawingTargets
{
    private const int MaxRows = 20000;

    [CommandMethod("AMCADTARGETS", CommandFlags.Modal)]
    public static void WriteTargets() => DrawingTrial.Execute(document =>
    {
        var selected = document.Editor.GetFileNameForSave(new PromptSaveFileOptions("\nNew JSON file for the target list: ")
        {
            Filter = "JSON files (*.json)|*.json",
            PreferCommandLine = DrawingTrial.NoDialogs,
        });
        if (selected.Status != PromptStatus.OK)
            return;
        var path = selected.StringResult;
        if (!Path.IsPathFullyQualified(path) || !Path.GetExtension(path).Equals(".json", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Give the full path of a new JSON file.");

        var identity = DrawingTrial.ReadDrawing(document);
        var json = JsonSerializer.Serialize(Read(document.Database, identity.Fingerprint, identity.Version, identity.Digest),
            new JsonSerializerOptions { WriteIndented = true });
        using (var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write))
            stream.Write(Encoding.UTF8.GetBytes(json));
        DrawingTrial.Write(document.Editor, new { status = "targets_written", drawing_changed = false });
    });

    private static object Read(Database database, string fingerprint, string version, string digest)
    {
        using var transaction = database.TransactionManager.StartOpenCloseTransaction();
        var layers = new List<object>();
        var layerIds = new List<ObjectId>();
        foreach (ObjectId id in (LayerTable)transaction.GetObject(database.LayerTableId, OpenMode.ForRead))
        {
            var layer = (LayerTableRecord)transaction.GetObject(id, OpenMode.ForRead);
            layerIds.Add(id);
            layers.Add(new { handle = id.Handle.ToString(), native_class = layer.GetRXClass().DxfName, name = layer.Name,
                editable = !layer.IsDependent && !layer.IsLocked && !DrawingTrial.ReservedLayer(layer.Name),
                current = id == database.Clayer });
        }

        var xrefs = new List<object>();
        var entities = new List<object>();
        var attributes = new List<object>();
        var emptyTexts = new List<string>();
        var emptyBlockIds = new List<ObjectId>();
        foreach (ObjectId id in (BlockTable)transaction.GetObject(database.BlockTableId, OpenMode.ForRead))
        {
            var block = (BlockTableRecord)transaction.GetObject(id, OpenMode.ForRead);
            if (block.IsFromExternalReference || block.IsFromOverlayReference)
            {
                if (!block.IsDependent)
                    xrefs.Add(new { handle = id.Handle.ToString(), native_class = block.GetRXClass().DxfName, name = block.Name,
                        path = block.PathName, status = block.XrefStatus.ToString(), overlay = block.IsFromOverlayReference });
            }
            else if (block.IsLayout)
            {
                foreach (ObjectId entityId in block)
                {
                    if (transaction.GetObject(entityId, OpenMode.ForRead) is not Entity entity || entity is ProxyEntity)
                        continue;
                    if (entities.Count >= MaxRows || attributes.Count >= MaxRows)
                        throw new InvalidOperationException("The drawing has more than 20,000 entities or attributes in its layouts.");
                    entities.Add(new { handle = entityId.Handle.ToString(), native_class = entity.GetRXClass().DxfName,
                        layer = entity.LayerId.Handle.ToString() });
                    if (entity is DBText and not (AttributeReference or AttributeDefinition) && ((DBText)entity).TextString.Length == 0
                        || entity is MText { Contents.Length: 0 })
                        emptyTexts.Add(entityId.Handle.ToString());
                    if (entity is not BlockReference insert)
                        continue;
                    foreach (ObjectId attributeId in insert.AttributeCollection)
                    {
                        var attribute = (AttributeReference)transaction.GetObject(attributeId, OpenMode.ForRead);
                        attributes.Add(new { handle = attributeId.Handle.ToString(), native_class = attribute.GetRXClass().DxfName,
                            owner_handle = entityId.Handle.ToString(), block = insert.Name, tag = attribute.Tag, text = attribute.TextString,
                            editable = !attribute.IsConstant && !attribute.IsMTextAttribute && !attribute.HasFields });
                    }
                }
            }
            else if (!block.IsAnonymous && !block.IsDependent && !block.IsDynamicBlock && !block.Cast<ObjectId>().Any())
            {
                emptyBlockIds.Add(id);
            }
        }

        var styleIds = ((DimStyleTable)transaction.GetObject(database.DimStyleTableId, OpenMode.ForRead)).Cast<ObjectId>()
            .Where(id => id != database.Dimstyle);
        // Database.Purge only filters the list: it leaves the IDs that nothing uses. It erases nothing.
        object[] Purgeable(IEnumerable<ObjectId> ids)
        {
            var candidates = new ObjectIdCollection(ids.Where(id =>
                !((SymbolTableRecord)transaction.GetObject(id, OpenMode.ForRead)).IsDependent).ToArray());
            if (candidates.Count > 0)
                database.Purge(candidates);
            return candidates.Cast<ObjectId>().Select(id =>
            {
                var record = (SymbolTableRecord)transaction.GetObject(id, OpenMode.ForRead);
                return (object)new { handle = id.Handle.ToString(), native_class = record.GetRXClass().DxfName, name = record.Name,
                    owned_handles = record is BlockTableRecord block
                        ? new[] { block.BlockBeginId.Handle.ToString(), block.BlockEndId.Handle.ToString() } : null };
            }).ToArray();
        }

        return new
        {
            format = "archi-magic-cad-targets-1",
            drawing_fingerprint = fingerprint,
            drawing_version = version,
            file_sha256 = digest,
            layers,
            xrefs,
            entities,
            attributes,
            empty_texts = emptyTexts,
            purge = new
            {
                layers = Purgeable(layerIds.Where(id => id != database.Clayer)),
                blocks = Purgeable(emptyBlockIds),
                dim_styles = Purgeable(styleIds),
            },
        };
    }
}
