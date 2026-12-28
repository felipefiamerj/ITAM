from django import forms
from django.forms import inlineformset_factory
from django.utils import timezone

from accounts.models import NivelAcesso, Usuario

from .models import (
    JornadaColaborador,
    JornadaTarefa,
    KitEquipamento,
    KitEquipamentoItem,
    StatusTarefaJornada,
    TipoJornada,
)


def _apply_bootstrap(form):
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.CheckboxInput):
            widget.attrs.setdefault("class", "form-check-input")
        elif isinstance(widget, forms.Select):
            widget.attrs.setdefault("class", "form-select")
        else:
            widget.attrs.setdefault("class", "form-control")


class KitEquipamentoForm(forms.ModelForm):
    class Meta:
        model = KitEquipamento
        fields = ["nome", "descricao", "perfil", "site", "setor", "ativo"]
        widgets = {
            "descricao": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap(self)


class KitEquipamentoItemForm(forms.ModelForm):
    class Meta:
        model = KitEquipamentoItem
        fields = ["tipo_equipamento", "tipo_outro", "quantidade", "obrigatorio", "observacao", "ordem"]
        widgets = {
            "quantidade": forms.NumberInput(attrs={"min": 1, "max": 20}),
            "ordem": forms.NumberInput(attrs={"min": 0, "max": 100}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap(self)


KitEquipamentoItemFormSet = inlineformset_factory(
    KitEquipamento,
    KitEquipamentoItem,
    form=KitEquipamentoItemForm,
    extra=1,
    can_delete=True,
    min_num=1,
    validate_min=True,
)


class JornadaColaboradorForm(forms.ModelForm):
    class Meta:
        model = JornadaColaborador
        fields = [
            "tipo",
            "colaborador",
            "gestor",
            "responsavel",
            "data_efetiva",
            "kit",
            "site_destino",
            "setor_destino",
            "andar_sala_destino",
            "motivo",
            "observacoes",
        ]
        widgets = {
            "data_efetiva": forms.DateInput(attrs={"type": "date"}),
            "observacoes": forms.Textarea(attrs={"rows": 4}),
        }
        labels = {
            "data_efetiva": "Data efetiva",
            "site_destino": "Site de destino",
            "setor_destino": "Setor de destino",
            "andar_sala_destino": "Andar/Sala de destino",
            "observacoes": "Observações",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ativos = Usuario.objects.filter(ativo=True, solicitacao_pendente=False).order_by(
            "first_name", "last_name", "matricula"
        )
        operacionais = ativos.filter(nivel_acesso__in=[NivelAcesso.ADMIN, NivelAcesso.ANALISTA, NivelAcesso.TECNICO])
        self.fields["colaborador"].queryset = ativos
        self.fields["gestor"].queryset = ativos
        self.fields["responsavel"].queryset = operacionais
        self.fields["kit"].queryset = KitEquipamento.objects.filter(ativo=True).prefetch_related("itens")
        self.fields["tipo"].choices = [
            (TipoJornada.ADMISSAO, "Admissão"),
            (TipoJornada.TRANSFERENCIA, "Transferência"),
            (TipoJornada.DESLIGAMENTO, "Desligamento"),
        ]
        self.fields["gestor"].required = False
        self.fields["kit"].required = False
        self.fields["site_destino"].required = False
        self.fields["setor_destino"].required = False
        self.fields["andar_sala_destino"].required = False
        self.fields["data_efetiva"].widget.attrs["min"] = timezone.localdate().isoformat()
        _apply_bootstrap(self)

    def clean(self):
        cleaned_data = super().clean()
        tipo = cleaned_data.get("tipo")
        colaborador = cleaned_data.get("colaborador")
        data_efetiva = cleaned_data.get("data_efetiva")
        if data_efetiva and data_efetiva < timezone.localdate():
            self.add_error("data_efetiva", "A data efetiva não pode estar no passado.")
        if (
            colaborador
            and colaborador.jornadas.filter(status__in=["planejamento", "em_andamento", "bloqueada"])
            .exclude(pk=self.instance.pk)
            .exists()
        ):
            self.add_error("colaborador", "Este colaborador ja possui uma jornada ativa.")
        if tipo == TipoJornada.DESLIGAMENTO:
            cleaned_data["kit"] = None
        elif tipo == TipoJornada.ADMISSAO and not cleaned_data.get("kit"):
            self.add_error("kit", "Selecione o kit aprovado para a admissao.")
        elif tipo == TipoJornada.TRANSFERENCIA:
            if not any(
                cleaned_data.get(campo) for campo in ("site_destino", "setor_destino", "andar_sala_destino", "kit")
            ):
                self.add_error(None, "Informe um destino ou um kit para a transferencia.")
        return cleaned_data


class JornadaTarefaForm(forms.ModelForm):
    class Meta:
        model = JornadaTarefa
        fields = ["status", "evidencia"]
        widgets = {"evidencia": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [
            (StatusTarefaJornada.PENDENTE, "Pendente"),
            (StatusTarefaJornada.EM_ANDAMENTO, "Em andamento"),
            (StatusTarefaJornada.BLOQUEADA, "Bloqueada"),
            (StatusTarefaJornada.CONCLUIDA, "Concluída"),
            (StatusTarefaJornada.DISPENSADA, "Dispensada com justificativa"),
        ]
        _apply_bootstrap(self)

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get("status")
        evidencia = (cleaned_data.get("evidencia") or "").strip()
        if status in {StatusTarefaJornada.BLOQUEADA, StatusTarefaJornada.DISPENSADA} and not evidencia:
            self.add_error("evidencia", "Informe o motivo para este status.")
        return cleaned_data


class JornadaAtivoAcaoForm(forms.Form):
    ACAO_CHOICES = (
        ("devolver", "Registrar devolucao"),
        ("revisar", "Confirmar revisao"),
        ("excecao", "Registrar excecao"),
    )
    acao = forms.ChoiceField(choices=ACAO_CHOICES)
    observacao = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap(self)


class ConcluirJornadaForm(forms.Form):
    confirmacao = forms.CharField(
        label="Confirmacao",
        max_length=20,
        widget=forms.TextInput(attrs={"autocomplete": "off", "placeholder": "CONCLUIR"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap(self)

    def clean_confirmacao(self):
        valor = self.cleaned_data["confirmacao"].strip().upper()
        if valor != "CONCLUIR":
            raise forms.ValidationError("Digite CONCLUIR para confirmar.")
        return valor


class CancelarJornadaForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo do cancelamento",
        min_length=10,
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": "Explique por que a jornada será cancelada."}),
    )
    confirmacao = forms.CharField(
        label="Confirmação",
        max_length=20,
        widget=forms.TextInput(attrs={"autocomplete": "off", "placeholder": "CANCELAR"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap(self)

    def clean_confirmacao(self):
        valor = self.cleaned_data["confirmacao"].strip().upper()
        if valor != "CANCELAR":
            raise forms.ValidationError("Digite CANCELAR para confirmar.")
        return valor
