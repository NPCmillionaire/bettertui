"""Wizard modals for the recipe catalog.

Two screens, pushed in sequence by the app:

- `RecipeCatalog` lists the catalog and dismisses with the chosen `Recipe`.
- `RecipeForm` collects that recipe's parameters, shows the exact commands it
  will run, and dismisses with a filled values dict (or None if cancelled).

Both are pure UI: they never talk to bettercap. The app takes the values dict
and fires the resolved command chain through its existing `_fire`.
"""

from __future__ import annotations

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

from .recipes import CATALOG, Recipe, by_id


class RecipeCatalog(ModalScreen[Recipe | None]):
    """Pick a recipe. Dismisses with the chosen Recipe, or None if cancelled."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(id="wizard-box"):
            yield Static(
                "Recipe catalog  [dim](↑/↓ to browse · Enter to pick · Esc to cancel)[/]",
                classes="wizard-title",
            )
            yield OptionList(id="recipe-list")
            yield Static("", id="recipe-desc", classes="wizard-desc")

    def on_mount(self) -> None:
        ol = self.query_one("#recipe-list", OptionList)
        for r in CATALOG:
            tag = "[red]intrusive[/]" if r.intrusive else "[green]safe[/]"
            ol.add_option(Option(f"{r.name}  [dim]· {r.category} ·[/] {tag}", id=r.id))
        ol.focus()
        self._describe(CATALOG[0])

    def _describe(self, recipe: Recipe | None) -> None:
        desc = self.query_one("#recipe-desc", Static)
        desc.update(recipe.description if recipe else "")

    @on(OptionList.OptionHighlighted)
    def _on_highlight(self, event: OptionList.OptionHighlighted) -> None:
        self._describe(by_id(event.option_id) if event.option_id else None)

    @on(OptionList.OptionSelected)
    def _on_select(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(by_id(event.option_id) if event.option_id else None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class RecipeForm(ModalScreen[dict | None]):
    """Collect a recipe's params and confirm. Dismisses with values or None."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, recipe: Recipe, host_ip: str | None = None) -> None:
        super().__init__()
        self.recipe = recipe
        self.host_ip = host_ip

    def compose(self) -> ComposeResult:
        with Vertical(id="wizard-box"):
            tag = "[red]intrusive[/]" if self.recipe.intrusive else "[green]safe[/]"
            yield Static(f"[b]{self.recipe.name}[/]  {tag}", classes="wizard-title")
            yield Static(self.recipe.description, classes="wizard-desc")

            if self.recipe.needs_host:
                target = f"[cyan]{self.host_ip}[/]" if self.host_ip else "[yellow]none selected[/]"
                yield Static(f"Target host: {target}", classes="wizard-field-label")
                if not self.host_ip:
                    yield Static(
                        "[yellow]Close this, pick a host with ↑/↓ in the Hosts panel, "
                        "then reopen the wizard.[/]",
                        classes="wizard-desc",
                    )

            for p in self.recipe.params:
                yield Static(p.label, classes="wizard-field-label")
                prefill = self.host_ip if (p.from_host == "ip" and self.host_ip) else p.default
                yield Input(value=prefill, id=f"param-{p.key}")

            yield Static("Commands to run:", classes="wizard-field-label")
            yield Static("", id="wizard-preview", classes="wizard-preview")
            with Horizontal(id="wizard-buttons"):
                yield Button("Run", variant="primary", id="run")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self._update_preview()
        if self.recipe.params:
            self.query_one(f"#param-{self.recipe.params[0].key}", Input).focus()

    def _runnable(self) -> bool:
        return self._values() is not None

    def _values(self) -> dict[str, str] | None:
        """Gather current field values, or None if the host requirement is unmet."""
        values: dict[str, str] = {}
        if self.recipe.needs_host:
            if not self.host_ip:
                return None
            values["ip"] = self.host_ip
        for p in self.recipe.params:
            values[p.key] = self.query_one(f"#param-{p.key}", Input).value.strip()
        return values

    def _update_preview(self) -> None:
        preview = self.query_one("#wizard-preview", Static)
        values = self._values()
        if values is None:
            preview.update("[yellow]Select a host first, then reopen the wizard.[/]")
            return
        try:
            lines = self.recipe.resolve(values)
        except KeyError:
            lines = []
        preview.update("\n".join(f"[green]›[/] {c}" for c in lines))
        try:
            self.query_one("#run", Button).disabled = not self._runnable()
        except Exception:
            pass

    @on(Input.Changed)
    def _on_change(self, event: Input.Changed) -> None:
        self._update_preview()

    @on(Button.Pressed, "#run")
    def _run(self) -> None:
        values = self._values()
        if values is None:
            return
        self.dismiss(values)

    @on(Button.Pressed, "#cancel")
    def _cancel(self) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)
