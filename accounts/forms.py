from django.contrib.auth.forms import PasswordChangeForm


class StyledPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            existing = field.widget.attrs.get("class", "")
            classes = f"{existing} form-control".strip()
            field.widget.attrs["class"] = classes
