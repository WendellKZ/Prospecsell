from django import forms


class Estilo:
    """Dá a classe visual do Prospecsell aos campos de um formulário."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            widget = campo.widget
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect)):
                continue  # caixas de marcar (inclusive as de várias opções) têm estilo próprio
            if isinstance(widget, forms.Select):
                classe = "ps-selecao"
            elif isinstance(widget, forms.Textarea):
                classe = "ps-entrada ps-texto"
                widget.attrs.setdefault("rows", 4)
            else:
                classe = "ps-entrada"
            atual = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{atual} {classe}".strip()
