import logging

import pytest

from promptlab.core.errors import ValidationFailure
from promptlab.core.redaction import configure_logging, redact
from promptlab.core.secrets import MemorySecretStore, UnavailableSecretStore, SecretStoreError

KEY = "sk-ant-api03-SECRETSECRET12345"


def test_redact_patterns():
    text = f"Authorization: Bearer abcdefghij1234 api_key={KEY} x-api-key: {KEY} https://h/v?key=AIzaSyA12345678901234567890123"
    out = redact(text)
    for leaked in ("abcdefghij1234", "SECRETSECRET", "AIzaSyA"):
        assert leaked not in out


def test_log_file_never_contains_secret(tmp_path):
    logger = configure_logging(tmp_path, "DEBUG")
    logger.info("calling with api_key=%s", KEY)
    try:
        raise RuntimeError(f"failed with token {KEY}")
    except RuntimeError:
        logger.exception("boom Bearer abcdefghijklmnop")
    for h in logger.handlers:
        h.flush()
    content = (tmp_path / "promptlab.log").read_text()
    assert "SECRETSECRET" not in content and "abcdefghijklmnop" not in content and "[REDACTED]" in content
    logging.getLogger("promptlab").handlers.clear()


def test_api_key_goes_to_secret_store_not_database(ctx):
    model = ctx.models.create(api_key=KEY, provider="openai", model_identifier="gpt-x", display_name="G")
    assert model.has_key
    with ctx.db.session_scope() as s:
        from promptlab.core.database.models import ModelConfiguration
        row = s.get(ModelConfiguration, model.id)
        assert KEY not in str(row.__dict__) and row.api_key_ref.startswith("model-")
    raw = open(ctx.db.path, "rb").read() + (open(str(ctx.db.path) + "-wal", "rb").read() if __import__("os").path.exists(str(ctx.db.path) + "-wal") else b"")
    assert KEY.encode() not in raw
    assert ctx.secrets.get(row.api_key_ref) == KEY
    ctx.models.clear_api_key(model.id)
    assert not ctx.models.get(model.id).has_key
    ctx.models.delete(model.id)


def test_deleting_model_deletes_its_secret(ctx):
    model = ctx.models.create(api_key=KEY, provider="openai", model_identifier="g", display_name="G2")
    with ctx.db.session_scope() as s:
        from promptlab.core.database.models import ModelConfiguration
        ref = s.get(ModelConfiguration, model.id).api_key_ref
    ctx.models.delete(model.id)
    assert ctx.secrets.get(ref) is None


def test_unavailable_store_refuses_to_save_keys(ctx):
    from promptlab.core.services.models import ModelService
    service = ModelService(ctx.db, UnavailableSecretStore())
    with pytest.raises(SecretStoreError):
        service.create(api_key=KEY, provider="openai", model_identifier="g", display_name="NoStore")
    assert all(m.display_name != "NoStore" for m in service.list_models())


def test_model_settings_validation(ctx):
    with pytest.raises(ValidationFailure):
        ctx.models.create(provider="nope", model_identifier="x", display_name="X")
    with pytest.raises(ValidationFailure):
        ctx.models.create(provider="openai_compatible", model_identifier="x", display_name="X", endpoint="ftp://h")
    with pytest.raises(ValidationFailure):
        ctx.models.create(provider="mock", model_identifier="x", display_name="X", temperature=5)
    ctx.models.create(provider="mock", model_identifier="x", display_name="Dup")
    with pytest.raises(ValidationFailure):
        ctx.models.create(provider="mock", model_identifier="y", display_name="Dup")


def test_missing_key_surfaces_as_run_error_not_crash(ctx, prompt):
    from promptlab.core.experiments.runner import ExperimentSpec, ManualCase
    m = ctx.models.create(provider="openai", model_identifier="gpt-x", display_name="NoKey")
    eid = ctx.runner.create(ExperimentSpec(name="e", prompt_id=prompt.id, version_ids=[prompt.latest_version_id],
                                           model_ids=[m.id], manual_cases=[ManualCase(variables={"topic": "x"})]))
    ctx.runner.execute(eid)
    run = ctx.runner.list_runs(eid)[0]
    assert run.status == "error" and "API key" in run.error_message
