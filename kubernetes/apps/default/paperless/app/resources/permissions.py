"""Rights of normal Paperless users, and the first tags, applied at every start (permissions.sh).

Git wins over the web UI for:

- the rights of the group paperless-users. Authentik puts people in it: at
  login Paperless copies the groups of the same name;
- the workflow that shares every new document with that group;
- the sharing default of superusers, so tags, correspondents and types they
  create in the web UI are visible to the group too.

It leaves the sharing of existing documents alone, so one can be made private.

The tags are only a start: they are created when there is no tag at all. After
that the web UI decides, so a renamed or deleted tag does not come back.
"""

from django.contrib.auth.models import Group, Permission
from django.db import transaction

from documents.models import Tag, UiSettings, Workflow, WorkflowAction, WorkflowTrigger

GROUP = "paperless-users"
WORKFLOW = "Delen met paperless-users"

# Everything on documents and what organizes them, including deleting. No
# users, workflows, mail accounts, share links or application settings.
MODELS = [
    "correspondent",
    "customfield",
    "customfieldinstance",
    "document",
    "documenttype",
    "note",
    "savedview",
    "savedviewfilterrule",
    "storagepath",
    "tag",
]
CODENAMES = [f"{a}_{m}" for m in MODELS for a in ("add", "change", "delete", "view")] + [
    # Their own settings and the status of their uploads
    "add_uisettings",
    "change_uisettings",
    "view_uisettings",
    "change_paperlesstask",
    "view_paperlesstask",
]

TAGS = [
    "Auto",
    "Bank",
    "Belasting",
    "Energie",
    "Garantie",
    "Verbouwing",
    "Verzekering",
    "Werk",
    "Wonen",
    "Zorg",
]


def create_first_tags():
    if Tag.objects.exists():
        return
    for name in TAGS:
        # No owner: everyone sees them. No matching: Paperless only sets a tag
        # when someone picks it or accepts a suggestion
        Tag.objects.create(name=name, matching_algorithm=Tag.MATCH_NONE)
    print(f"{len(TAGS)} tags created")


def apply_permissions():
    group, _ = Group.objects.get_or_create(name=GROUP)
    permissions = Permission.objects.filter(
        content_type__app_label="documents", codename__in=CODENAMES
    )
    missing = set(CODENAMES) - {p.codename for p in permissions}
    if missing:
        # Renamed in a new Paperless version: keep the rights as they are
        raise RuntimeError(f"unknown permissions: {sorted(missing)}")
    group.permissions.set(permissions)

    workflow, _ = Workflow.objects.get_or_create(name=WORKFLOW, defaults={"order": 0})
    if not workflow.enabled:
        workflow.enabled = True
        workflow.save()
    added = WorkflowTrigger.WorkflowTriggerType.DOCUMENT_ADDED
    if not workflow.triggers.filter(type=added).exists():
        workflow.triggers.add(WorkflowTrigger.objects.create(type=added))
    assign = WorkflowAction.WorkflowActionType.ASSIGNMENT
    action = workflow.actions.filter(type=assign).first()
    if action is None:
        action = WorkflowAction.objects.create(type=assign)
        workflow.actions.add(action)
    action.assign_view_groups.add(group)
    action.assign_change_groups.add(group)

    for ui in UiSettings.objects.filter(user__is_superuser=True):
        defaults = ui.settings.setdefault("permissions", {})
        changed = False
        for key in ("default_view_groups", "default_edit_groups"):
            groups = defaults.get(key) or []
            if group.id not in groups:
                defaults[key] = [*groups, group.id]
                changed = True
        if changed:
            ui.save()


with transaction.atomic():
    apply_permissions()
print(f"Rights of {GROUP} applied")
with transaction.atomic():
    create_first_tags()
