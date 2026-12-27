from django import forms
from django.core.validators import RegexValidator


def options(values):
    return [(item, item) for item in values.split("|")]


def institution_name(value):
    return "Beihang University, Kaduna, Nigeria" if value.strip().casefold() == "behimhang" else value


class ApplicationStep(forms.Form):
    """Resolve a write-in to its actual value before storing a step."""
    custom_marker = "__write_in__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.write_ins = {}
        for name, field in list(self.fields.items()):
            if not isinstance(field, forms.ChoiceField) or name == "updates":
                continue
            choices = [(key, label) for key, label in field.choices if key != "Other"]
            known = {key for key, _ in choices}
            initial = self.initial.get(name, [])
            values = initial if isinstance(initial, list) else [initial]
            for value in values:
                if value and value not in known and value != self.custom_marker:
                    choices.append((value, value))
                    known.add(value)
            if not isinstance(field, forms.MultipleChoiceField):
                choices.insert(0, ("", "Select an option"))
            field.choices = choices + [(self.custom_marker, "Other (enter your answer)")]
            extra = name + "_other"
            self.fields[extra] = forms.CharField(label=f"Other answer for {field.label.lower()}",
                                                required=False, max_length=150)
            self.write_ins[name] = extra
        self.order_fields([key for name in type(self).base_fields
                           for key in ([name, self.write_ins[name]] if name in self.write_ins else [name])])

    def clean(self):
        data = super().clean()
        for name, extra in self.write_ins.items():
            custom = " ".join(data.pop(extra, "").split())
            value = data.get(name)
            selected = self.custom_marker in value if isinstance(value, list) else value == self.custom_marker
            if selected:
                if not custom or custom == self.custom_marker:
                    self.add_error(extra, "Enter the missing option.")
                    continue
                canonical = {str(k).casefold(): k for k, _ in self.fields[name].choices}
                custom = canonical.get(custom.casefold(), custom)
                data[name] = (list(dict.fromkeys(custom if v == self.custom_marker else v for v in value))
                              if isinstance(value, list) else custom)
        return data


class PersonalForm(ApplicationStep):
    def clean_institution(self):
        return institution_name(self.cleaned_data["institution"])

    def clean_phone(self):
        digits = "".join(c for c in self.cleaned_data["phone"] if c.isdigit())
        if not 7 <= len(digits) <= 15:
            raise forms.ValidationError("Enter a phone number with 7 to 15 digits.")
        return digits

    full_name = forms.CharField(label="Full name", max_length=150)
    email = forms.EmailField(label="Email address")
    phone = forms.CharField(label="Phone number", max_length=32, validators=[RegexValidator(r"^\+?[0-9 ()-]{6,31}$", "Enter a phone number.")])
    whatsapp = forms.CharField(label="WhatsApp number (if different)", max_length=32, validators=[RegexValidator(r"^\+?[0-9 ()-]{6,31}$", "Enter a phone number.")], required=False)
    institution = forms.CharField(label="Institution or organisation", max_length=150,
                                  widget=forms.TextInput(attrs={"list": "institution-options"}))
    field = forms.CharField(label="Course or professional field", max_length=150)
    current_status = forms.ChoiceField(label="Current status", choices=options("Undergraduate|Graduate|Employed|Entrepreneur|Other"))


class InterestsForm(ApplicationStep):
    interests = forms.MultipleChoiceField(label="Select your interests", choices=options("Idea development|Skills development|Professional experience|Practical projects|Pilot projects|Research|Collaboration|Mentorship|Mentor others|Technology opportunities|Contribute existing skills"), widget=forms.CheckboxSelectMultiple)


class IdeaForm(ApplicationStep):
    title = forms.CharField(label="Idea title", max_length=150)
    category = forms.ChoiceField(label="Idea category", choices=options("Education|Healthcare|Agriculture|Finance|Transportation|Artificial Intelligence|Business and commerce|Security|Energy|Community development|Government and public services|Other"))
    problem = forms.CharField(label="What problem are you solving?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    solution = forms.CharField(label="What do you propose?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    audience = forms.CharField(label="Who would benefit?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    importance = forms.CharField(label="Why does this matter?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    difference = forms.CharField(label="What makes your approach different?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    stage = forms.ChoiceField(label="Development stage", choices=options("Idea|Research|Planning|Prototype|In development|Working product"))
    support = forms.MultipleChoiceField(label="Support requested", choices=options("Software development|UI/UX design|Hardware development|Technical mentorship|Business development|Product management|Market research|Team members|Partnership connections|Other"), widget=forms.CheckboxSelectMultiple)
    team = forms.IntegerField(label="Team size (including you)", min_value=0, max_value=9999)
    collaboration = forms.ChoiceField(label="Willing to collaborate?", choices=options("Yes|No|Unsure"))
    start = forms.CharField(label="When could you start?", max_length=150)


class SkillsForm(ApplicationStep):
    topics = forms.MultipleChoiceField(label="Skills of interest", choices=options("Web development|Software engineering|Mobile development|AI and machine learning|Data science and analytics|Cybersecurity|Cloud computing|DevOps|UI/UX design|Robotics and embedded systems|Electronics and hardware|Product management|Graphic design|Digital media|Other"), widget=forms.CheckboxSelectMultiple)
    level = forms.ChoiceField(label="Current level", choices=options("Complete beginner|Beginner with exposure|Intermediate|Advanced"))
    built = forms.CharField(label="Projects you have built", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    tools = forms.CharField(label="Technologies you have used", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    teamwork = forms.CharField(label="Team experience", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    portfolio = forms.CharField(label='Portfolio or GitHub URL (enter "None" if you do not have one)', max_length=200)
    def clean_portfolio(self):
        value = self.cleaned_data["portfolio"]
        if value.casefold() == "none":
            return "None"
        return forms.URLField(assume_scheme="https").clean(value)

    programme = forms.CharField(label="Previous technology programmes", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    motivation = forms.CharField(label="Why develop these skills?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    build = forms.CharField(label="What would you like to build?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    solve = forms.CharField(label="Problems you would like to solve", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    six_months = forms.CharField(label="Six-month goal", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    practice = forms.MultipleChoiceField(label="Practical experience interests", choices=options("Apply knowledge on real projects|Collaborate|Receive feedback|Contribute to existing projects|Build a portfolio"), widget=forms.CheckboxSelectMultiple)


class CommitmentForm(ApplicationStep):
    prompts = {
        "Research": "What research question or method would you like to explore?",
        "Pilot projects": "What would you like to test in the field, and what would you measure?",
        "Mentor others": "Who would you like to mentor, and in which discipline?",
        "Professional experience": "What responsibility would you like to practise on a project team?",
        "Contribute existing skills": "Which technical role, tools or specialist experience could you bring?",
        "Beginner support": "What support would help you get started?",
        "Experienced contributor": "Describe a technical contribution you could lead or review.",
    }

    def __init__(self, *args, interests=(), level="", **kwargs):
        super().__init__(*args, **kwargs)
        selected = set(interests)
        if level.startswith(("Complete beginner", "Beginner with")):
            selected.add("Beginner support")
        elif level in ("Intermediate", "Advanced"):
            selected.add("Experienced contributor")
        self.extra_questions = {}
        for topic, label in self.prompts.items():
            if topic in selected:
                key = topic.lower().replace(" ", "_")
                self.fields[key] = forms.CharField(label=label, max_length=1200,
                                                  widget=forms.Textarea(attrs={"rows": 2}))
                self.extra_questions[key] = topic
        self.order_fields([*self.extra_questions, *self.fields])

    def clean(self):
        data = super().clean()
        details = {}
        for key, topic in self.extra_questions.items():
            value = data.pop(key, "")
            if value:
                details[topic] = value
        data["participation"] = details
        return data

    motivation = forms.CharField(label="Why join DigiNorth?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    goals = forms.CharField(label="What do you hope to achieve?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    hours = forms.IntegerField(label="Hours available per week", min_value=0, max_value=168)
    availability = forms.ChoiceField(label="Availability", choices=options("Weekdays|Weekends|Both|Flexible"))
    mode = forms.ChoiceField(label="Participation mode", choices=options("Physical|Virtual|Hybrid"))
    activities = forms.MultipleChoiceField(label="Community participation preferences", choices=options("Community events|Collaborate with members|Physical meetings|Virtual meetings"), widget=forms.CheckboxSelectMultiple)
    contribution = forms.CharField(label="What could you contribute?", max_length=2000, widget=forms.Textarea(attrs={"rows": 3}))
    processing = forms.BooleanField(label="I agree to processing for application review and community administration.")
    guidelines = forms.BooleanField(label="I agree to the participation guidelines.")
    updates = forms.TypedChoiceField(label="Receive DigiNorth news and opportunities?",
                                    choices=[("", "Select yes or no"), ("yes", "Yes"), ("no", "No")],
                                    coerce=lambda value: value == "yes")
