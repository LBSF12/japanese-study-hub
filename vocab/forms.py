from django import forms
from django.conf import settings

from core.models import LEVEL_CHOICES

from . import importer
from .models import Tag

LEVEL_FILTER_CHOICES = [("", "All levels")] + LEVEL_CHOICES


class StyledMixin:
    """Add Bootstrap classes to widgets so templates can render fields directly."""

    def style_fields(self):
        for f in self.fields.values():
            w = f.widget
            if isinstance(w, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(w, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            w.attrs["class"] = (w.attrs.get("class", "") + " " + css).strip()


class UploadForm(StyledMixin, forms.Form):
    file = forms.FileField(help_text="UTF-8 .csv, .tsv or .txt")
    has_header = forms.BooleanField(required=False, initial=True, label="First row contains column names")
    default_level = forms.ChoiceField(
        choices=[("", "— use the file's level column —")] + LEVEL_CHOICES, required=False,
        label="Default level", help_text="Used for rows whose level cell is blank.",
    )
    source_note = forms.CharField(
        max_length=255, required=False, label="Source / licensing note",
        help_text="Optional, e.g. 'My own list, private use only'.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_fields()

    def clean_file(self):
        upload = self.cleaned_data["file"]
        limit = settings.JSH_MAX_UPLOAD_BYTES
        if upload.size > limit:
            raise forms.ValidationError(
                f"File is {upload.size / 1048576:.1f} MB; the limit is {limit / 1048576:.0f} MB."
            )
        try:
            importer.check_extension(upload.name)
            data = upload.read()
            self.cleaned_text = importer.decode_upload(data)
        except importer.ImportFileError as exc:
            raise forms.ValidationError(str(exc)) from None
        return upload


class MappingForm(StyledMixin, forms.Form):
    """One select per target field, offering the file's columns."""

    def __init__(self, *args, headers=(), sample_count=0, has_default_level=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_default_level = has_default_level
        if headers:
            columns = [(str(i), f"{h or '(blank header)'}  ·  column {i + 1}") for i, h in enumerate(headers)]
        else:
            columns = [(str(i), f"Column {i + 1}") for i in range(sample_count)]
        for name in importer.TARGET_FIELDS:
            required = name in importer.REQUIRED_FIELDS
            self.fields[name] = forms.ChoiceField(
                label=importer.FIELD_LABELS[name] + (" *" if required else ""),
                choices=[("", "— not in file —")] + columns,
                required=False,
            )
        self.style_fields()

    def clean(self):
        data = super().clean()
        for name in importer.REQUIRED_FIELDS:
            if not data.get(name):
                self.add_error(name, "This field is required; choose the column that contains it.")
        if not data.get("level") and not self.has_default_level:
            self.add_error("level", "Choose a level column, or go back and set a default level.")
        used = {}
        for name in importer.TARGET_FIELDS:
            value = data.get(name)
            if value:
                if value in used:
                    self.add_error(name, f"This column is already mapped to {importer.FIELD_LABELS[used[value]]}.")
                used[value] = name
        return data

    def mapping(self):
        return {name: (int(self.cleaned_data[name]) if self.cleaned_data.get(name) else None)
                for name in importer.TARGET_FIELDS}


class VocabFilterForm(StyledMixin, forms.Form):
    q = forms.CharField(required=False, label="Search",
                        widget=forms.TextInput(attrs={"placeholder": "Word, reading or English meaning",
                                                      "type": "search"}))
    level = forms.ChoiceField(choices=LEVEL_FILTER_CHOICES, required=False)
    tag = forms.ModelChoiceField(queryset=Tag.objects.all(), required=False, to_field_name="name",
                                 empty_label="Any tag")
    saved = forms.BooleanField(required=False, label="Saved only")
    status = forms.ChoiceField(
        required=False,
        choices=[("", "Any status"), ("new", "Not studied yet"), ("due", "Due now"), ("learning", "Studied")],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_fields()


MARK_CHOICES = [("", "Any"), ("todo", "Not marked “Know it”"), ("unknown", "Marked “Don't know”"),
                ("known", "Marked “Know it”"), ("unmarked", "Not checked yet")]


class ExportForm(VocabFilterForm):
    mark = forms.ChoiceField(choices=MARK_CHOICES, required=False, label="Your mark")
    spreadsheet_safe = forms.BooleanField(
        required=False, initial=True, label="Spreadsheet-safe",
        help_text="Prefix ' to fields starting with = + - @ so spreadsheet apps don't run them as formulas.",
    )


class QuickAddForm(StyledMixin, forms.Form):
    """Add a word met in a passage. Reading and meaning come from the learner, never guessed."""

    word = forms.CharField(max_length=100)
    reading = forms.CharField(max_length=100, required=False)
    meaning_en = forms.CharField(max_length=500, label="Meaning (English)")
    level = forms.ChoiceField(choices=LEVEL_CHOICES)
    source_note = forms.CharField(max_length=255, required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_fields()
