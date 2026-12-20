import pytest

from promptlab.core.config import AppPaths
from promptlab.core.context import build_context
from promptlab.core.domain.template import PromptSections
from promptlab.core.secrets import MemorySecretStore


@pytest.fixture
def ctx(tmp_path):
    context = build_context(AppPaths(tmp_path, tmp_path / "test.db"), MemorySecretStore())
    yield context
    context.close()


@pytest.fixture
def project(ctx):
    return ctx.projects.create("Test project")


@pytest.fixture
def prompt(ctx, project):
    return ctx.prompts.create_prompt(
        project.id, "Greeter",
        PromptSections(system="Be brief.", user_template="Answer about {{topic}}."))


@pytest.fixture
def mock_model(ctx):
    return ctx.models.create(provider="mock", model_identifier="mock-a", display_name="Mock A",
                             input_price_per_mtok=1.0, output_price_per_mtok=2.0)
