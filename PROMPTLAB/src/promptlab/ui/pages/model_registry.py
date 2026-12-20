"""Model Registry: provider configurations, secure key entry, connection tests."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
    QSplitter, QVBoxLayout, QWidget,
)

from ...core.domain.schemas import PROVIDER_LABELS, PROVIDERS
from ...core.errors import PromptLabError, ValidationFailure
from ...core.providers.registry import default_endpoint, provider_needs_key
from ...core.secrets import SecretStoreError
from ..common import Page, heading, hint, role_label
from ..dialogs import confirm
from ..models import Column, build_table
from ..widgets import Card, PasswordField, SearchField


class ModelRegistryPage(Page):
    KEY = "models"
    WATCH = ("models", "settings")

    def __init__(self, ctx, state, parent=None) -> None:  # noqa: ANN001
        super().__init__(ctx, state, parent)
        self._selected: int | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)
        self.store_warning = role_label("No operating system credential store was found. Models that need an API key cannot be saved; "
                                        "Ollama, local OpenAI-compatible servers and the mock provider still work.", "warning")
        root.addWidget(self.store_warning)

        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split, 1)

        left = QWidget()
        lcol = QVBoxLayout(left)
        lcol.setContentsMargins(0, 0, 8, 0)
        top = QHBoxLayout()
        self.search = SearchField("Filter models")
        add = QPushButton("New model")
        add.setObjectName("primary")
        add.clicked.connect(self.new_model)
        top.addWidget(self.search, 1)
        top.addWidget(add)
        lcol.addLayout(top)
        self.view, self.model, self.proxy = build_table([
            Column("name", "Name", 190), Column("provider", "Provider", 110), Column("ident", "Identifier", 150, mono=True),
            Column("enabled", "Enabled", 66), Column("key", "API key", 86)])
        self.search.textChanged.connect(self.proxy.set_query)
        self.view.setSelectionMode(self.view.SelectionMode.SingleSelection)
        self.view.selectionModel().selectionChanged.connect(self._on_select)
        lcol.addWidget(self.view, 1)
        split.addWidget(left)

        card = Card()
        form_col = card.layout()
        self.form_title = heading("New model")
        form_col.addWidget(self.form_title)
        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self.provider = QComboBox()
        for key in PROVIDERS:
            self.provider.addItem(PROVIDER_LABELS[key], key)
        self.display_name = QLineEdit()
        self.identifier = QLineEdit()
        self.identifier.setPlaceholderText("Model identifier exactly as the provider names it")
        self.endpoint = QLineEdit()
        self.key_field = PasswordField("Enter a new key to store or replace it")
        self.key_status = QLabel("")
        self.key_status.setObjectName("tertiary")
        self.clear_key_btn = QPushButton("Remove stored key")
        self.clear_key_btn.clicked.connect(self.clear_key)
        key_row = QHBoxLayout()
        key_row.addWidget(self.key_status, 1)
        key_row.addWidget(self.clear_key_btn)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.1)
        self.temperature.setValue(0.7)
        self.max_tokens = QSpinBox()
        self.max_tokens.setRange(1, 200_000)
        self.max_tokens.setValue(1024)
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 900)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(60)
        self.price_in = QLineEdit()
        self.price_in.setPlaceholderText("USD per 1M input tokens (optional)")
        self.price_out = QLineEdit()
        self.price_out.setPlaceholderText("USD per 1M output tokens (optional)")
        self.enabled = QCheckBox("Enabled")
        self.enabled.setChecked(True)
        form.addRow("Provider", self.provider)
        form.addRow("Display name", self.display_name)
        form.addRow("Model identifier", self.identifier)
        form.addRow("API endpoint", self.endpoint)
        form.addRow("API key", self.key_field)
        form.addRow("", key_row)
        form.addRow("Default temperature", self.temperature)
        form.addRow("Max output tokens", self.max_tokens)
        form.addRow("Request timeout", self.timeout)
        form.addRow("Input price", self.price_in)
        form.addRow("Output price", self.price_out)
        form.addRow("", self.enabled)
        form_col.addLayout(form)
        form_col.addWidget(hint("Keys are written to the operating system credential store and never to the database, logs or exports. "
                                "Prices are only used to estimate cost; leave them empty to show cost as unavailable."))
        self.result = QLabel("")
        self.result.setWordWrap(True)
        form_col.addWidget(self.result)
        buttons = QHBoxLayout()
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("primary")
        self.test_btn = QPushButton("Test connection")
        self.default_btn = QPushButton("Use as default")
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setObjectName("danger")
        for b in (self.save_btn, self.test_btn, self.default_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(self.delete_btn)
        form_col.addLayout(buttons)
        form_col.addStretch(1)
        split.addWidget(card)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([640, 520])

        self.provider.currentIndexChanged.connect(self._on_provider)
        self.save_btn.clicked.connect(self.save)
        self.test_btn.clicked.connect(self.test_connection)
        self.default_btn.clicked.connect(self.make_default)
        self.delete_btn.clicked.connect(self.delete)
        self._on_provider()
        self._set_form(None)

    # ---- list ----

    def refresh(self) -> None:
        self.store_warning.setVisible(not self.ctx.models.secrets_available)
        models = self.ctx.models.list_models()
        default_id = self.ctx.settings.get("default_model_id")
        self.model.set_rows([{
            "id": m.id, "name": m.display_name + (" (default)" if m.id == default_id else "") + (" [demo]" if m.is_demo else ""),
            "provider": PROVIDER_LABELS.get(m.provider, m.provider).split(" (")[0], "ident": m.model_identifier,
            "enabled": "yes" if m.enabled else "no",
            "key": "stored" if m.has_key else ("not needed" if not provider_needs_key(m.provider) else "missing")} for m in models])
        if self._selected is not None and not any(m.id == self._selected for m in models):
            self._set_form(None)

    def _on_select(self) -> None:
        rows = self.view.selectionModel().selectedRows()
        if not rows:
            return
        row = self.model.row_at(self.proxy.mapToSource(rows[0]).row())
        self._set_form(row["id"])

    # ---- form ----

    def new_model(self) -> None:
        self.view.clearSelection()
        self._set_form(None)
        self.display_name.setFocus()

    def _on_provider(self) -> None:
        key = self.provider.currentData()
        self.endpoint.setPlaceholderText(default_endpoint(key) or "Required, for example http://localhost:1234/v1")
        needs = provider_needs_key(key)
        self.key_field.setEnabled(needs or key == "openai_compatible")
        self.key_field.setPlaceholderText("Enter a new key to store or replace it" if self.key_field.isEnabled() else "No key required")

    def _set_form(self, model_id: int | None) -> None:
        self._selected = model_id
        self.key_field.clear()
        self.result.setText("")
        editing = model_id is not None
        for b in (self.test_btn, self.default_btn, self.delete_btn):
            b.setEnabled(editing)
        self.clear_key_btn.setVisible(False)
        if not editing:
            self.form_title.setText("New model")
            self.provider.setEnabled(True)
            for w in (self.display_name, self.identifier, self.endpoint, self.price_in, self.price_out):
                w.clear()
            defaults = self.ctx.settings.all()
            self.temperature.setValue(float(defaults["default_temperature"]))
            self.max_tokens.setValue(int(defaults["default_max_output_tokens"]))
            self.timeout.setValue(int(defaults["default_timeout_s"]))
            self.enabled.setChecked(True)
            self.key_status.setText("")
            return
        info = self.ctx.models.get(model_id)
        self.form_title.setText(f"Edit: {info.display_name}")
        self.provider.setCurrentIndex(self.provider.findData(info.provider))
        self.display_name.setText(info.display_name)
        self.identifier.setText(info.model_identifier)
        self.endpoint.setText(info.endpoint or "")
        self.temperature.setValue(info.temperature)
        self.max_tokens.setValue(info.max_output_tokens)
        self.timeout.setValue(info.timeout_s)
        self.enabled.setChecked(info.enabled)
        self.price_in.setText("" if info.input_price_per_mtok is None else f"{info.input_price_per_mtok:g}")
        self.price_out.setText("" if info.output_price_per_mtok is None else f"{info.output_price_per_mtok:g}")
        self.key_status.setText("A key is stored." if info.has_key else "No key stored.")
        self.clear_key_btn.setVisible(info.has_key)

    def _price(self, text: str) -> float | None:
        text = text.strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            raise ValidationFailure("Prices must be numbers.") from None

    def _fields(self) -> dict:
        return dict(provider=self.provider.currentData(), model_identifier=self.identifier.text(),
                    display_name=self.display_name.text(), endpoint=self.endpoint.text() or None,
                    temperature=self.temperature.value(), max_output_tokens=self.max_tokens.value(),
                    timeout_s=self.timeout.value(), enabled=self.enabled.isChecked(),
                    input_price_per_mtok=self._price(self.price_in.text()), output_price_per_mtok=self._price(self.price_out.text()))

    def save(self) -> None:
        try:
            fields = self._fields()
            key = self.key_field.text().strip() or None
            if self._selected is None:
                info = self.ctx.models.create(api_key=key, **fields)
            else:
                info = self.ctx.models.update(self._selected, **fields)
                if key:
                    self.ctx.models.set_api_key(info.id, key)
        except ValidationFailure as exc:
            self._show_result("; ".join(exc.issues), "danger")
            return
        except (SecretStoreError, PromptLabError) as exc:
            self._show_result(str(exc), "danger")
            return
        self.key_field.clear()
        self._selected = info.id
        self.notify("models")
        self._set_form(info.id)
        self._show_result("Saved.", "accent")

    def _show_result(self, text: str, role: str) -> None:
        self.result.setText(text)
        self.result.setObjectName(role)
        self.result.style().unpolish(self.result)
        self.result.style().polish(self.result)

    def clear_key(self) -> None:
        if self._selected is None:
            return
        if confirm(self, "Remove API key", "Delete the stored key for this model from the credential store?", ok="Remove", danger=True):
            try:
                self.ctx.models.clear_api_key(self._selected)
            except PromptLabError as exc:
                self._show_result(str(exc), "danger")
                return
            self.notify("models")
            self._set_form(self._selected)

    def test_connection(self) -> None:
        if self._selected is None:
            return
        model_id = self._selected
        self._show_result("Testing connection...", "secondary")
        self.test_btn.setEnabled(False)

        def done(status) -> None:  # noqa: ANN001
            self.test_btn.setEnabled(True)
            self._show_result(status.message, "accent" if status.ok else "danger")
            self.state.connection_checked.emit(model_id, status.ok, status.message)

        self.run_bg(lambda _c: self.ctx.models.test_connection(model_id), on_result=done,
                    on_error=lambda e: (self.test_btn.setEnabled(True), self._show_result(str(e), "danger")), label="Testing connection")

    def make_default(self) -> None:
        if self._selected is not None:
            self.ctx.settings.set("default_model_id", self._selected)
            self.notify("settings")
            self.toast("Default model updated", "success")

    def delete(self) -> None:
        if self._selected is None:
            return
        if confirm(self, "Delete model", "Delete this model configuration and its stored key? Past experiment runs keep the model name "
                   "they were recorded with.", ok="Delete", danger=True):
            try:
                self.ctx.models.delete(self._selected)
            except PromptLabError as exc:
                self.fail(exc)
                return
            if self.ctx.settings.get("default_model_id") == self._selected:
                self.ctx.settings.set("default_model_id", None)
            self._selected = None
            self.notify("models")
            self.notify("settings")
