import json
from datetime import datetime

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils import timezone

from .models import BackupConfiguration, FrequenciaRelatorioAgendado, RelatorioAgendado, RestoreValidation

DIAS_SEMANA_CHOICES = [
    (0, 'Segunda-feira'),
    (1, 'Terca-feira'),
    (2, 'Quarta-feira'),
    (3, 'Quinta-feira'),
    (4, 'Sexta-feira'),
    (5, 'Sabado'),
    (6, 'Domingo'),
]


class BackupConfigurationForm(forms.ModelForm):
    schedule_times_json = forms.CharField(widget=forms.HiddenInput())

    class Meta:
        model = BackupConfiguration
        fields = ['retention_days']
        widgets = {
            'retention_days': forms.NumberInput(
                attrs={
                    'class': 'form-control',
                    'min': 1,
                    'max': 30,
                    'inputmode': 'numeric',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['retention_days'].min_value = 1
        self.fields['retention_days'].max_value = 30
        self.fields['retention_days'].widget.attrs.update({'min': 1, 'max': 30})
        initial_times = self.instance.schedule_times if self.instance and self.instance.pk else ['19:00']
        if self.is_bound:
            initial_times = self._parse_display_times(self.data.get('schedule_times_json')) or initial_times
        self.schedule_times_for_display = initial_times
        self.fields['schedule_times_json'].initial = json.dumps(initial_times)

    @staticmethod
    def _parse_display_times(raw_value):
        try:
            values = json.loads(raw_value or '[]')
        except (TypeError, json.JSONDecodeError):
            return []
        return values if isinstance(values, list) else []

    def clean_schedule_times_json(self):
        raw_value = self.cleaned_data['schedule_times_json']
        try:
            values = json.loads(raw_value)
        except (TypeError, json.JSONDecodeError) as exc:
            raise forms.ValidationError('Os horarios informados sao invalidos.') from exc

        if not isinstance(values, list) or not values:
            raise forms.ValidationError('Informe pelo menos um horario para o backup.')

        normalized = []
        for value in values:
            try:
                parsed = datetime.strptime(str(value), '%H:%M')
            except ValueError as exc:
                raise forms.ValidationError(f'Horario invalido: {value}.') from exc
            normalized.append(parsed.strftime('%H:%M'))

        if len(normalized) != len(set(normalized)):
            raise forms.ValidationError('Nao repita o mesmo horario.')

        normalized.sort()
        self.cleaned_data['schedule_times'] = normalized
        self.schedule_times_for_display = normalized
        return json.dumps(normalized)

    def save(self, commit=True):
        configuration = super().save(commit=False)
        configuration.schedule_times = self.cleaned_data['schedule_times']
        if commit:
            configuration.save()
        return configuration


class RestoreValidationForm(forms.ModelForm):
    class Meta:
        model = RestoreValidation
        fields = ['tested_at', 'result', 'backup_manifest', 'notes']
        widgets = {
            'tested_at': forms.DateTimeInput(
                attrs={'class': 'form-control', 'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M',
            ),
            'result': forms.Select(attrs={'class': 'form-select'}),
            'backup_manifest': forms.Select(attrs={'class': 'form-select'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, backup_sets=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tested_at'].input_formats = ['%Y-%m-%dT%H:%M']
        choices = [
            (backup.manifest_file, backup.created_at.strftime('%d/%m/%Y %H:%M')) for backup in backup_sets
        ]
        self.fields['backup_manifest'].widget.choices = choices
        self._allowed_manifests = {value for value, _label in choices}

    def clean_backup_manifest(self):
        manifest = self.cleaned_data['backup_manifest']
        if manifest not in self._allowed_manifests:
            raise forms.ValidationError('Selecione um ponto de restauracao disponivel.')
        return manifest

    def clean_tested_at(self):
        tested_at = self.cleaned_data['tested_at']
        if tested_at > timezone.now():
            raise forms.ValidationError('A data da validacao nao pode estar no futuro.')
        return tested_at


class RelatorioAgendadoForm(forms.ModelForm):
    class Meta:
        model = RelatorioAgendado
        fields = [
            'nome',
            'frequencia',
            'horario',
            'dia_semana',
            'dia_mes',
            'destinatarios',
            'incluir_estoque',
            'incluir_sla',
            'incluir_garantias',
            'incluir_substituicoes',
            'incluir_ativos_offline',
            'ativo',
        ]
        widgets = {
            'horario': forms.TimeInput(attrs={'type': 'time', 'class': 'form-control'}),
            'destinatarios': forms.Textarea(
                attrs={
                    'rows': 2,
                    'class': 'form-control',
                    'placeholder': 'email1@empresa.com, email2@empresa.com',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['dia_semana'].widget = forms.Select(
            choices=DIAS_SEMANA_CHOICES,
            attrs={'class': 'form-select'},
        )
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.Select):
                widget.attrs.setdefault('class', 'form-select')
            elif isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault('class', 'form-check-input')
            else:
                widget.attrs.setdefault('class', 'form-control')
        self.fields['dia_mes'].widget.attrs.update({'min': 1, 'max': 28})

    def clean(self):
        cleaned_data = super().clean()
        destinatarios = cleaned_data.get('destinatarios') or ''
        parsed = [
            item.strip() for item in destinatarios.replace(';', ',').replace('\n', ',').split(',') if item.strip()
        ]
        if not parsed:
            self.add_error('destinatarios', 'Informe pelo menos um destinatario.')
        invalidos = []
        for email in parsed:
            try:
                validate_email(email)
            except ValidationError:
                invalidos.append(email)
        if invalidos:
            self.add_error('destinatarios', f'E-mail invalido: {", ".join(invalidos)}')
        elif parsed:
            cleaned_data['destinatarios'] = ', '.join(parsed)
        if cleaned_data.get('frequencia') == FrequenciaRelatorioAgendado.SEMANAL:
            cleaned_data['dia_mes'] = cleaned_data.get('dia_mes') or 1
        secoes = [
            cleaned_data.get('incluir_estoque'),
            cleaned_data.get('incluir_sla'),
            cleaned_data.get('incluir_garantias'),
            cleaned_data.get('incluir_substituicoes'),
            cleaned_data.get('incluir_ativos_offline'),
        ]
        if not any(secoes):
            self.add_error(None, 'Selecione pelo menos uma secao do relatorio.')
        return cleaned_data
