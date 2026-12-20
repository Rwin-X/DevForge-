import pytest

from promptlab.core.domain.template import PromptSections
from promptlab.core.errors import InUseError, ValidationFailure


def test_initial_version_and_listing(ctx, prompt):
    assert prompt.latest_version == 1
    assert [p.title for p in ctx.prompts.list_prompts()] == ["Greeter"]


def test_whitespace_change_is_not_a_new_version(ctx, prompt):
    sections, _ = ctx.prompts.get_editable_sections(prompt.id)
    sections.system = sections.system + "   \n"
    assert ctx.prompts.save_version(prompt.id, sections).created is False
    assert len(ctx.prompts.list_versions(prompt.id)) == 1


def test_save_creates_new_version_and_never_modifies_old(ctx, prompt):
    old = ctx.prompts.get_version(prompt.latest_version_id)
    result = ctx.prompts.save_version(prompt.id, PromptSections(system="Changed", user_template="U"), "edit")
    assert result.created and result.version.version_number == 2
    assert ctx.prompts.get_version(old.id).sections == old.sections


def test_draft_does_not_create_version_and_is_loaded_first(ctx, prompt):
    draft = PromptSections(system="work in progress")
    ctx.prompts.save_draft(prompt.id, draft)
    sections, source = ctx.prompts.get_editable_sections(prompt.id)
    assert source == "draft" and sections.system == "work in progress"
    assert len(ctx.prompts.list_versions(prompt.id)) == 1
    ctx.prompts.save_version(prompt.id, draft)
    assert ctx.prompts.get_editable_sections(prompt.id)[1] == "v2"


def test_restore_creates_new_version(ctx, prompt):
    ctx.prompts.save_version(prompt.id, PromptSections(system="two"))
    result = ctx.prompts.restore_version(prompt.id, prompt.latest_version_id)
    assert result.created and result.version.version_number == 3 and result.version.source == "restore"


def test_diff_marks_changed_sections(ctx, prompt):
    v2 = ctx.prompts.save_version(prompt.id, PromptSections(system="Be brief.", user_template="Different {{topic}}")).version
    diffs = {d.section: d for d in ctx.prompts.diff_versions(prompt.latest_version_id, v2.id)}
    assert diffs["user_template"].changed and not diffs["system"].changed


def test_duplicate_tags_folders_search(ctx, project):
    p = ctx.prompts.create_prompt(project.id, "Alpha", PromptSections(user_template="find the needle"),
                                  folder="a//b/", tags=["X", "x", " y "])
    assert p.folder == "a/b" and p.tags == ["x", "y"]
    assert ctx.prompts.list_folders() == ["a", "a/b"]
    assert [x.id for x in ctx.prompts.list_prompts(query="needle")] == [p.id]
    assert [x.id for x in ctx.prompts.list_prompts(tag="y")] == [p.id]
    copy = ctx.prompts.duplicate_prompt(p.id)
    assert copy.title == "Alpha (copy)" and copy.tags == ["x", "y"]


def test_validation(ctx, project):
    with pytest.raises(ValidationFailure):
        ctx.prompts.create_prompt(project.id, "   ")
    with pytest.raises(ValidationFailure):
        ctx.prompts.create_prompt(project.id, "x", folder="a/b/c/d/e/f")


def test_delete_requires_force_when_runs_exist(ctx, prompt, mock_model):
    from promptlab.core.experiments.runner import ExperimentSpec, ManualCase
    eid = ctx.runner.create(ExperimentSpec(name="e", prompt_id=prompt.id, version_ids=[prompt.latest_version_id],
                                           model_ids=[mock_model.id], manual_cases=[ManualCase(variables={"topic": "x"})]))
    ctx.runner.execute(eid)
    with pytest.raises(InUseError) as info:
        ctx.prompts.delete_prompt(prompt.id)
    assert info.value.dependents == 1
    ctx.prompts.delete_prompt(prompt.id, force=True)
    assert ctx.prompts.list_prompts() == []
