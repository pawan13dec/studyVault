class BootstrapFormMixin:
    """Form fields par Bootstrap 5 CSS classes lagata hai.

    Class list mein isse Django form class se PEHLE rakho:
        class MyForm(BootstrapFormMixin, forms.Form)
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            input_type = getattr(widget, "input_type", "")
            if input_type == "checkbox":
                css_class = "form-check-input"
            elif input_type in {"select"}:
                css_class = "form-select"
            else:
                css_class = "form-control"
            widget.attrs["class"] = f'{widget.attrs.get("class", "")} {css_class}'.strip()

    def full_clean(self):
        super().full_clean()
        # Jin fields mein error hai unko red border (is-invalid) do.
        for name in self.errors:
            field = self.fields.get(name)
            if field is not None:
                existing = field.widget.attrs.get("class", "")
                field.widget.attrs["class"] = f"{existing} is-invalid".strip()