import pytest

from promptlab.core.config import AppPaths
from promptlab.core.context import build_context
from promptlab.core.domain.template import PromptSections
from promptlab.core.secrets import MemorySecretStore
from promptlab.ui import theme
from promptlab.ui.main_window import MainWindow
from promptlab.ui.settings import Settings
from promptlab.ui import workers


@pytest.fixture
def ctx(tmp_path):
    context = build_context(AppPaths(tmp_path, tmp_path / "ui.db"), MemorySecretStore())
    yield context
    context.close()


@pytest.fixture
def window(qtbot, ctx, tmp_path):
    from PyQt6.QtWidgets import QApplication
    theme.apply_theme(QApplication.instance())
    win = MainWindow(ctx, Settings("PROMPTLAB-TEST", path=tmp_path / "ui.ini"))
    qtbot.addWidget(win)
    win.show()
    yield win
    workers.cancel_all()


@pytest.fixture
def seeded(ctx):
    project = ctx.projects.create("UI project")
    prompt = ctx.prompts.create_prompt(project.id, "Summarizer",
                                       PromptSections(system="Be brief.", user_template="Summarize: {{text}}"))
    model = ctx.models.create(provider="mock", model_identifier="mock-a", display_name="Mock A",
                              input_price_per_mtok=1.0, output_price_per_mtok=2.0)
    return project, prompt, model
