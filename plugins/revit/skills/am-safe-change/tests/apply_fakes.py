"""Fake Revit transaction objects for the apply-script tests (not a test file).

The fake document keeps its model in `document.state` (a dict). A group start saves a copy, a group
rollback restores it, a commit sends one DocumentChanged event with the ids in `document.pending`.
"""
from copy import deepcopy
from types import ModuleType, SimpleNamespace as NS


class ElementId(object):
    def __init__(self, value):
        self.Value = int(value)

    def __eq__(self, other):
        return isinstance(other, ElementId) and other.Value == self.Value

    def __hash__(self):
        return hash(self.Value)


class Hook(object):
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def __isub__(self, handler):
        self.handlers.remove(handler)
        return self

    def emit(self, event):
        for handler in list(self.handlers):
            handler(None, event)


STATUS = NS(Uninitialized="Uninitialized", Started="Started", Committed="Committed", RolledBack="RolledBack")


class FakeDocument(object):
    def __init__(self):
        self.IsFamilyDocument = False
        self.IsReadOnly = False
        self.IsWorkshared = False
        self.IsModelInCloud = False
        self.IsModifiable = False
        self.Application = NS(DocumentChanged=Hook())
        self.state = {}
        self.pending = {"added": [], "modified": [], "deleted": []}
        self.log = []
        self.elements = {}
        self.rollback_failure = False

    def Equals(self, other):
        return other is self

    def GetElement(self, element_id):
        return self.elements.get(element_id.Value)

    def Regenerate(self):
        pass

    def send(self, operation, effects):
        ids = lambda values: [ElementId(v) for v in values]  # noqa: E731
        event = NS(Operation=operation, GetDocument=lambda: self,
                   GetAddedElementIds=lambda: ids(effects["added"]),
                   GetModifiedElementIds=lambda: ids(effects["modified"]),
                   GetDeletedElementIds=lambda: ids(effects["deleted"]))
        self.Application.DocumentChanged.emit(event)


def make_db(document):
    class Group(object):
        def __init__(self, doc, name):
            self.doc, self.name = doc, name
            self.state = STATUS.Uninitialized

        def GetStatus(self):
            return self.state

        def Start(self):
            self.baseline = deepcopy(self.doc.state)
            self.state = STATUS.Started
            return self.state

        def RollBack(self):
            if self.doc.rollback_failure:
                raise RuntimeError("fixture rollback failure")
            self.doc.state = deepcopy(self.baseline)
            self.state = STATUS.RolledBack
            self.doc.log.append("group rolled back")
            self.doc.send("TransactionGroupRolledBack", {"added": [], "modified": [], "deleted": []})
            return self.state

        def Assimilate(self):
            self.state = STATUS.Committed
            self.doc.log.append("group assimilated")
            return self.state

    class Transaction(Group):
        def Start(self):
            self.state = STATUS.Started
            self.doc.log.append("transaction started")
            return self.state

        def Commit(self):
            self.state = STATUS.Committed
            self.doc.log.append("commit")
            self.doc.send("TransactionCommitted", self.doc.pending)
            return self.state

        def RollBack(self):
            self.state = STATUS.RolledBack
            self.doc.log.append("transaction rolled back")
            return self.state

    db = ModuleType("pyrevit.api")
    db.DB = NS(TransactionGroup=Group, Transaction=Transaction, TransactionStatus=STATUS, ElementId=ElementId)
    return db
