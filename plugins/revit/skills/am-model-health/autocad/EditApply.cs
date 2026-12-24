using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;
using AcadException = Autodesk.AutoCAD.Runtime.Exception;

namespace ArchiMagic.AutoCAD;

// Applies one reviewed request to the open drawing: preview, rollback trial, Keep or Discard.
// This command never saves the drawing. The user saves, or undoes the command with one U.
public static class EditApply
{
    private const int MaxEvents = 2048;

    private sealed record Step(EditRow Row, Func<DrawingTrial.Target> Inspect,
        Func<Transaction, DrawingTrial.Target, string> Edit, IDisposable? Hold = null);

    private sealed record Attempt(string[] Observed, HashSet<string> Events, bool Clean, bool Committed, string Failure);

    [CommandMethod("AMCADAPPLYREQUEST", CommandFlags.Modal)]
    public static void ApplyRequest()
    {
        try
        {
            DrawingTrial.Execute(ApplySelected);
        }
        finally
        {
            DrawingTrial.Receipt?.Dispose();
            DrawingTrial.Receipt = null;
        }
    }

    private static void ApplySelected(Document document)
    {
        var request = EditRequestInspection.SelectRequest(document, out var path);
        if (request is null)
            return;

        // A new receipt beside the request. When it cannot be written, no edit starts.
        DrawingTrial.Receipt = new StreamWriter(new FileStream(path + "." + DateTime.Now.ToString("yyyyMMdd-HHmmss-fff")
            + ".receipt.jsonl", FileMode.CreateNew, FileAccess.Write, FileShare.Read));
        EditRequestInspection.CheckBaselines(document, request);
        var steps = new List<Step>();
        try
        {
            foreach (var row in request.Edits)
                steps.Add(CreateStep(document, row));
            Apply(document, request, steps);
        }
        finally
        {
            foreach (var step in steps)
                step.Hold?.Dispose();
        }
    }

    private static void Apply(Document document, EditRequest request, List<Step> steps)
    {
        var editor = document.Editor;
        var targets = Inspect(steps);
        for (var index = 0; index < steps.Count; index++)
            DrawingTrial.Write(editor, new { status = "preview", row = index + 1, of = steps.Count,
                kind = steps[index].Row.Kind, handle = targets[index].Handle, before = targets[index].Before,
                after = targets[index].After, context = targets[index].Context });

        if (!Confirm(editor, "\nTest these changes and roll them back?", "Trial", "Cancel"))
        {
            DrawingTrial.Write(editor, new { status = "cancelled", changed = false });
            return;
        }

        if (!IsUnchanged(document, request, steps, targets, afterTrial: false, out var difference))
            throw new InvalidOperationException("The drawing changed after the preview. " + difference);
        var trial = Run(document, steps, targets, _ => false);
        // From here, an event is the sign of a change by something else: DBMOD stays set after the rollback.
        using var watch = new ChangeWatch(document.Database);
        var restored = IsUnchanged(document, request, steps, targets, afterTrial: true, out difference);
        var measured = restored && Matches(trial, targets);
        DrawingTrial.Write(editor, new { status = !restored || !trial.Clean ? "unresolved" : measured ? "measured" : "unqualified",
            baseline_restored = restored, difference, observed = trial.Observed, clean = trial.Clean,
            events = trial.Events.Order().ToArray(), failure = trial.Failure });
        if (!measured)
            throw new InvalidOperationException("The rollback trial did not pass. Nothing was kept. "
                + "Close this drawing without a save.");

        if (!Confirm(editor, "\nKeep these changes in the open drawing? The file is not saved.", "Keep", "Discard"))
        {
            DrawingTrial.Write(editor, new { status = "discarded", changed = false });
            return;
        }

        // The user can take a long time to answer. Check everything again before the real edit.
        if (watch.First.Length > 0 || !IsUnchanged(document, request, steps, targets, afterTrial: true, out difference))
            throw new InvalidOperationException("The drawing changed after the trial. Nothing was kept. "
                + watch.First + difference);
        var kept = Run(document, steps, targets, attempt => Matches(attempt, targets) && attempt.Events.SetEquals(trial.Events));
        if (!kept.Committed)
        {
            restored = IsUnchanged(document, request, steps, targets, afterTrial: true, out difference);
            DrawingTrial.Write(editor, new { status = restored ? "stopped" : "unresolved", changed = !restored,
                reason = "The real edit did not match the trial. It was rolled back.", difference,
                failure = kept.Failure });
            return;
        }

        var wrong = VerifyKept(document, steps, targets);
        var complete = wrong.Length == 0 && kept.Clean && kept.Failure.Length == 0;
        DrawingTrial.Write(editor, new { status = complete ? "kept" : "kept_unverified", changed = true, saved = false,
            request_sha256 = request.RequestSha256, row_count = steps.Count, wrong_rows = wrong, failure = kept.Failure,
            next = complete ? "Check the drawing, then save it yourself. Type U to undo."
                : "Type U to undo now. Do not save this drawing." });
    }

    private static Step CreateStep(Document document, EditRow row)
    {
        var database = document.Database;
        var id = EditRequestInspection.Resolve(database, row.Handle);
        var step = row.Kind switch
        {
            "rename_layer" => new Step(row, () => LayerRenameTrial.Inspect(document, row.Before, row.After!), LayerRenameTrial.Edit),
            "purge_layer" => Purge("Layer"),
            "purge_block" => Purge("Block"),
            "purge_dim_style" => Purge("DimStyle"),
            "erase_empty_text" => new Step(row, () => PurgeTrial.InspectEmptyText(document, id), PurgeTrial.EraseTarget),
            "map_entity" => new Step(row, () => EntityEditTrials.InspectMap(document, id,
                LayerName(database, row.After!)), EntityEditTrials.EditMap),
            "fill_attribute" => new Step(row, () => EntityEditTrials.InspectAttribute(document,
                EditRequestInspection.Resolve(database, row.OwnerHandle!.Value), row.Tag!, row.After!), EntityEditTrials.EditAttribute),
            "repath_xref" => Repath(),
            _ => throw new InvalidOperationException("The request contains an unsupported edit kind."),
        };

        // The shared checks find a target by name. Require the exact reviewed object.
        return step with
        {
            Inspect = () =>
            {
                var target = step.Inspect();
                if (target.Id != id || (row.Kind == "purge_block"
                    && (Value(target.OwnedBegin) != row.OwnedHandles[0] || Value(target.OwnedEnd) != row.OwnedHandles[1])))
                    throw new InvalidOperationException("The reviewed object changed for handle " + row.Handle.ToString("X") + ".");
                return target;
            },
        };

        Step Purge(string kind) => new(row, () => PurgeTrial.InspectSymbol(document, kind, row.Before), PurgeTrial.EraseTarget);

        Step Repath()
        {
            var repath = new XrefRepathTrial.Repath(document, FindInsert(database, id), row.ApprovedRoot!, row.After!);
            return new Step(row, repath.Inspect, repath.Edit, repath);
        }
    }

    private static ulong Value(ObjectId id) => unchecked((ulong)id.Handle.Value);

    private static string LayerName(Database database, string handle)
    {
        using var transaction = database.TransactionManager.StartOpenCloseTransaction();
        return transaction.GetObject(EditRequestInspection.Resolve(database, EditRequest.Handle(handle)), OpenMode.ForRead)
            is LayerTableRecord layer ? layer.Name : throw new InvalidOperationException("The destination layer is missing.");
    }

    private static ObjectId FindInsert(Database database, ObjectId recordId)
    {
        using var transaction = database.TransactionManager.StartOpenCloseTransaction();
        if (transaction.GetObject(recordId, OpenMode.ForRead) is BlockTableRecord record)
            foreach (ObjectId id in record.GetBlockReferenceIds(true, false))
                if (transaction.GetObject(id, OpenMode.ForRead) is BlockReference insert
                    && transaction.GetObject(insert.OwnerId, OpenMode.ForRead) is BlockTableRecord { IsLayout: true })
                    return id;
        throw new InvalidOperationException("The Xref has no insert in a layout.");
    }

    private static DrawingTrial.Target[] Inspect(List<Step> steps) => steps.Select(step => step.Inspect()).ToArray();

    // Notes any change of the drawing database between the trial and the answer of the user.
    private sealed class ChangeWatch : IDisposable
    {
        private readonly Database database;

        internal string First { get; private set; } = "";

        internal ChangeWatch(Database database)
        {
            this.database = database;
            database.ObjectModified += OnChange;
            database.ObjectAppended += OnChange;
            database.ObjectReappended += OnChange;
            database.ObjectUnappended += OnChange;
            database.ObjectErased += OnErased;
        }

        private void OnChange(object sender, ObjectEventArgs args) => Note("change", args.DBObject.ObjectId);

        private void OnErased(object sender, ObjectErasedEventArgs args) => Note("erase", args.DBObject.ObjectId);

        private void Note(string operation, ObjectId id)
        {
            if (First.Length == 0)
                First = "First event: " + EventText(operation, id) + ". ";
        }

        public void Dispose()
        {
            database.ObjectModified -= OnChange;
            database.ObjectAppended -= OnChange;
            database.ObjectReappended -= OnChange;
            database.ObjectUnappended -= OnChange;
            database.ObjectErased -= OnErased;
        }
    }

    private static bool IsUnchanged(Document document, EditRequest request, List<Step> steps,
        DrawingTrial.Target[] targets, bool afterTrial, out string difference)
    {
        try
        {
            // Compares the drawing identity, the saved file, every old value and, before the trial, DBMOD.
            EditRequestInspection.CheckBaselines(document, request, afterTrial);
            difference = Inspect(steps).SequenceEqual(targets) ? "" : "A reviewed target has a different state.";
        }
        catch (System.Exception error) when (error is AcadException or InvalidOperationException or IOException or UnauthorizedAccessException)
        {
            difference = error.Message;
        }
        return difference.Length == 0;
    }

    private static bool Matches(Attempt attempt, DrawingTrial.Target[] targets) =>
        attempt.Clean && attempt.Failure.Length == 0
        && attempt.Observed.SequenceEqual(targets.Select(target => target.After))
        // AutoCAD sends no erase event for the two boundary objects of a block. PurgeTrial.EraseTarget
        // checks directly that they are erased, before it reports the block as erased.
        && targets.All(target => attempt.Events.Contains(EventText(target.ErasesTarget ? "erased" : "modified", target.Id)));

    private static string EventText(string operation, ObjectId id) =>
        operation + ":" + (id.IsNull ? "unavailable" : id.Handle.ToString());

    // Runs every edit in one transaction. Commits only when commitWhen accepts the result.
    private static Attempt Run(Document document, List<Step> steps, DrawingTrial.Target[] targets, Func<Attempt, bool> commitWhen)
    {
        var database = document.Database;
        var events = new HashSet<string>();
        var observed = new List<string>();
        var clean = true;
        var rollback = false;
        var committed = false;
        var failure = "";

        void Record(string operation, ObjectId id)
        {
            var target = targets.FirstOrDefault(item => item.Includes(id));
            if (target is null || !(operation == "modified"
                || (target.ErasesTarget && operation == (rollback ? "unerased" : "erased"))))
                clean = false;
            if (events.Count >= MaxEvents)
                clean = false;
            else if (!rollback)
                events.Add(EventText(operation, id));
            if (!clean && failure.Length == 0)
                failure = "Unexpected event " + EventText(operation, id);
        }

        void OnModified(object sender, ObjectEventArgs args) => Record("modified", args.DBObject.ObjectId);
        void OnAppended(object sender, ObjectEventArgs args) => Record("appended", args.DBObject.ObjectId);
        void OnReappended(object sender, ObjectEventArgs args) => Record("reappended", args.DBObject.ObjectId);
        void OnUnappended(object sender, ObjectEventArgs args) => Record("unappended", args.DBObject.ObjectId);
        void OnErased(object sender, ObjectErasedEventArgs args) => Record(args.Erased ? "erased" : "unerased", args.DBObject.ObjectId);
        void OnSave(object sender, DatabaseIOEventArgs args)
        {
            clean = false;
            failure = "A save started during the edit.";
        }

        Attempt Result() => new(observed.ToArray(), events.ToHashSet(), clean, committed, failure);

        database.ObjectModified += OnModified;
        database.ObjectAppended += OnAppended;
        database.ObjectReappended += OnReappended;
        database.ObjectUnappended += OnUnappended;
        database.ObjectErased += OnErased;
        database.BeginSave += OnSave;
        database.SaveComplete += OnSave;
        try
        {
            using var transaction = database.TransactionManager.StartTransaction();
            try
            {
                for (var index = 0; index < steps.Count; index++)
                    observed.Add(DrawingTrial.RunEdit(database, targets[index], steps[index].Edit));
                if (commitWhen(Result()))
                {
                    transaction.Commit();
                    committed = true;
                }
            }
            finally
            {
                if (!committed)
                {
                    rollback = true;
                    transaction.Abort();
                }
            }
        }
        catch (System.Exception error)
        {
            failure = error is AcadException native ? native.ErrorStatus.ToString() : error.GetType().Name + ": " + error.Message;
        }
        finally
        {
            database.ObjectModified -= OnModified;
            database.ObjectAppended -= OnAppended;
            database.ObjectReappended -= OnReappended;
            database.ObjectUnappended -= OnUnappended;
            database.ObjectErased -= OnErased;
            database.BeginSave -= OnSave;
            database.SaveComplete -= OnSave;
        }

        return Result();
    }

    // Reads every target again in a new transaction. Returns the handles that do not hold the new value.
    private static string[] VerifyKept(Document document, List<Step> steps, DrawingTrial.Target[] targets)
    {
        var wrong = new List<string>();
        using var transaction = document.Database.TransactionManager.StartOpenCloseTransaction();
        for (var index = 0; index < steps.Count; index++)
        {
            var target = targets[index];
            string? actual;
            try
            {
                actual = target.ErasesTarget ? (target.Id.IsErased ? target.After : null)
                    : steps[index].Row.Kind switch
                    {
                        "rename_layer" => ((LayerTableRecord)transaction.GetObject(target.Id, OpenMode.ForRead)).Name,
                        "map_entity" => EntityEditTrials.DescribeLayer((LayerTableRecord)transaction.GetObject(
                            ((Entity)transaction.GetObject(target.Id, OpenMode.ForRead)).LayerId, OpenMode.ForRead)),
                        "fill_attribute" => ((AttributeReference)transaction.GetObject(target.Id, OpenMode.ForRead)).TextString,
                        "repath_xref" => ((BlockTableRecord)transaction.GetObject(target.Id, OpenMode.ForRead)).PathName,
                        _ => null,
                    };
            }
            catch (AcadException)
            {
                actual = null;
            }
            if (actual != target.After)
                wrong.Add(target.Handle);
        }
        return wrong.ToArray();
    }

    private static bool Confirm(Editor editor, string question, string yes, string no)
    {
        var prompt = new PromptKeywordOptions(question) { AllowNone = true };
        prompt.Keywords.Add(yes);
        prompt.Keywords.Add(no);
        prompt.Keywords.Default = no;
        var answer = editor.GetKeywords(prompt);
        return answer.Status == PromptStatus.OK && answer.StringResult == yes;
    }
}
