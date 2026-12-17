from django import forms


class Estilo:
    """Dá a classe visual do Prospecsell aos campos de um formulário."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            widget = campo.widget
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect)):
                continue
            classe = "ps-selecao" if isinstance(widget, forms.Select) else "ps-entrada"
            atual = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{atual} {classe}".strip()
