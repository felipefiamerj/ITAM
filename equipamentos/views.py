import re
from datetime import timedelta
from hashlib import sha256
from urllib.parse import unquote, urlparse

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.forms import SensitiveActionConfirmationForm
from accounts.permissions import pode_acessar_operacao
from chamados.models import Chamado, StatusChamado, StatusTermoAceite

from .compliance import (
    COMPLIANCE_CATEGORIES,
    compliance_finding_for,
    compliance_findings_page,
    compliance_summary,
)
from .data_quality import (
    ACTIVE_OPERATION_STATUSES,
    batch_file_integrity,
    batch_impact,
    batch_samples,
    operation_payload,
)
from .endpoint_inventory import (
    ENDPOINT_TYPES,
    classificar_software,
    sincronizar_achados_endpoint,
)
from .forms import (
    ESPECIFICACOES_POR_TIPO,
    AgenteMonitoramentoForm,
    AtribuicaoLicencaSoftwareForm,
    CampanhaInventarioFisicoForm,
    ClassificarLoteForm,
    ConfiguracaoConformidadeEndpointForm,
    ConfirmarLimpezaLoteForm,
    DireitoLicencaSoftwareForm,
    DocumentoEquipamentoForm,
    DocumentoLicencaSoftwareForm,
    EquipamentoForm,
    ImportacaoEquipamentosCSVForm,
    LeituraInventarioFisicoForm,
    MovimentacaoEquipamentoForm,
    PlanoAcaoConformidadeForm,
    PoliticaSoftwareForm,
    ProdutoLicencaSoftwareForm,
    RelacionamentoEquipamentoForm,
)
from .health import build_telemetry_health
from .license_compliance import (
    registrar_evento_licenca,
    resumo_central_licencas,
    sincronizar_achados_licenca,
)
from .lifecycle import lifecycle_assets_queryset, sync_lifecycle_alerts, sync_lifecycle_for_equipment
from .models import (
    AchadoConformidadeEndpoint,
    AchadoLicencaSoftware,
    AgenteMonitoramento,
    AlertaCicloVida,
    AtribuicaoLicencaSoftware,
    CampanhaInventarioFisico,
    ClassificacaoLote,
    ConfiguracaoConformidadeEndpoint,
    DireitoLicencaSoftware,
    DivergenciaInventario,
    DocumentoLicencaSoftware,
    EntradaLote,
    Equipamento,
    EventoSoftwareEndpoint,
    LeituraInventarioFisico,
    MotivoVersaoPassaporte,
    MovimentacaoEquipamento,
    OperacaoHigieneDados,
    PlanoAcaoConformidade,
    PoliticaSoftware,
    PosturaEndpoint,
    ProdutoLicencaSoftware,
    RelacionamentoEquipamento,
    ResultadoLeituraInventarioFisico,
    SoftwareInstalado,
    StatusCampanhaInventarioFisico,
    StatusDireitoLicencaSoftware,
    StatusEquipamento,
    StatusOperacaoHigiene,
    StatusPlanoConformidade,
    TipoAlertaCicloVida,
    TipoDocumentoEquipamento,
    TipoEventoLicencaSoftware,
    TipoEquipamento,
)
from .passport import (
    build_asset_passport_payload,
    build_passport_timeline,
    issue_passport_version,
    passport_completeness,
    verify_passport_chain,
)
from .services import aplicar_movimentacao_equipamento, importar_equipamentos_csv
from .software_licensing import classificar_software_licenciamento, resumo_licenciamento_endpoint


def _exigir_operacional(request):
    if not pode_acessar_operacao(request.user):
        messages.error(request, 'Acesso negado.')
        return redirect('chamados')
    return None


def _exigir_admin(request):
    if not getattr(request.user, 'is_admin', False):
        messages.error(request, 'Acesso negado.')
        return redirect('dashboard')
    return None


def _extrair_patrimonio_lido(valor):
    valor = (valor or '').strip()
    if not valor:
        return ''

    parsed = urlparse(valor)
    if parsed.path:
        partes = [unquote(parte.strip()) for parte in parsed.path.split('/') if parte.strip()]
        for marcador in ('q', 'qr', 'equipamentos'):
            if marcador in partes and partes.index(marcador) + 1 < len(partes):
                return partes[partes.index(marcador) + 1].strip()

    match = re.search(r'(?:patrimonio|patrimônio)\s*[:=]\s*([A-Za-z0-9._/-]+)', valor, re.IGNORECASE)
    if match:
        return match.group(1).strip()

    return valor.strip().strip('/')


def _resultado_leitura(campanha, equipamento):
    if equipamento is None:
        return ResultadoLeituraInventarioFisico.DESCONHECIDO
    if campanha.equipamento_pertence_ao_escopo(equipamento):
        return ResultadoLeituraInventarioFisico.ENCONTRADO
    return ResultadoLeituraInventarioFisico.LOCAL_DIVERGENTE


def _metadata_arquivo_documento(uploaded_file):
    digest = sha256()
    tamanho = 0
    for chunk in uploaded_file.chunks():
        digest.update(chunk)
        tamanho += len(chunk)
    try:
        uploaded_file.seek(0)
    except (AttributeError, OSError):
        pass
    return {
        'nome_original': uploaded_file.name,
        'hash_sha256': digest.hexdigest(),
        'tamanho_bytes': tamanho,
        'content_type': getattr(uploaded_file, 'content_type', '') or '',
    }


def _tem_certificado_limpeza_dados(equipamento):
    return equipamento.documentos.filter(tipo=TipoDocumentoEquipamento.CERTIFICADO_LIMPEZA_DADOS).exists()


def _asset_type_icon(tipo):
    icons = {
        TipoEquipamento.NOTEBOOK_PADRAO: 'fa-laptop',
        TipoEquipamento.NOTEBOOK_AVANCADO: 'fa-laptop-code',
        TipoEquipamento.DESKTOP_PADRAO: 'fa-computer',
        TipoEquipamento.DESKTOP_PLUS: 'fa-computer',
        TipoEquipamento.DESKTOP_AVANCADO: 'fa-microchip',
        TipoEquipamento.MONITOR: 'fa-display',
        TipoEquipamento.MOUSE: 'fa-computer-mouse',
        TipoEquipamento.TECLADO: 'fa-keyboard',
        TipoEquipamento.DOCKSTATION: 'fa-plug-circle-bolt',
        TipoEquipamento.HEADSET: 'fa-headphones',
        TipoEquipamento.IMPRESSORA: 'fa-print',
        TipoEquipamento.SWITCH: 'fa-network-wired',
        TipoEquipamento.ACCESSPOINT: 'fa-wifi',
        TipoEquipamento.SFP: 'fa-network-wired',
        TipoEquipamento.QSF: 'fa-network-wired',
        TipoEquipamento.NOBREAK: 'fa-car-battery',
        TipoEquipamento.SERVIDOR_FISICO: 'fa-server',
        TipoEquipamento.SERVIDOR_VIRTUAL: 'fa-cloud',
        TipoEquipamento.TABLET_ANDROID: 'fa-tablet-screen-button',
    }
    return icons.get(tipo, 'fa-cube')


def _asset_map_context(equipamento, diagnostico_telemetria, divergencias_inventario):
    chamados_qs = (
        Chamado.objects.filter(
            Q(equipamento=equipamento) | Q(itens_solicitados__equipamento_entregue=equipamento)
        )
        .select_related('solicitante', 'destinatario', 'responsavel', 'aceite_digital')
        .distinct()
        .order_by('-created_at')
    )
    chamados_recentes = list(chamados_qs[:5])
    chamados_abertos = chamados_qs.exclude(status=StatusChamado.ENCERRADO).count()
    termos_assinados = sum(
        1
        for chamado in chamados_recentes
        if getattr(chamado, 'aceite_digital', None)
        and chamado.aceite_digital.status == StatusTermoAceite.ASSINADO
    )

    explicit_relationships = list(
        RelacionamentoEquipamento.objects.filter(
            Q(origem=equipamento) | Q(destino=equipamento),
            ativo=True,
        )
        .select_related('origem', 'destino', 'criado_por')
        .order_by('tipo', 'destino__id_patrimonio')[:12]
    )
    relationship_items = []
    explicit_asset_ids = {equipamento.pk}
    for relationship in explicit_relationships:
        related_asset = relationship.destino if relationship.origem_id == equipamento.pk else relationship.origem
        explicit_asset_ids.add(related_asset.pk)
        relationship_items.append(
            {
                'relationship': relationship,
                'asset': related_asset,
                'icon': _asset_type_icon(related_asset.tipo),
                'direction': 'saida' if relationship.origem_id == equipamento.pk else 'entrada',
                'label': relationship.get_tipo_display(),
                'is_endpoint': related_asset.tipo in ENDPOINT_TYPES,
            }
        )

    kit_qs = Equipamento.objects.none()
    if equipamento.responsavel_id:
        kit_qs = Equipamento.objects.filter(
            responsavel=equipamento.responsavel,
            status=StatusEquipamento.EM_USO,
        ).exclude(pk__in=explicit_asset_ids)
    elif equipamento.site or equipamento.setor:
        kit_qs = Equipamento.objects.filter(status=StatusEquipamento.EM_USO).exclude(pk=equipamento.pk)
        if equipamento.site:
            kit_qs = kit_qs.filter(site__iexact=equipamento.site)
        if equipamento.setor:
            kit_qs = kit_qs.filter(setor__iexact=equipamento.setor)
        kit_qs = kit_qs.exclude(pk__in=explicit_asset_ids)

    kit_items = [
        {
            'asset': item,
            'icon': _asset_type_icon(item.tipo),
            'is_endpoint': item.tipo in ENDPOINT_TYPES,
        }
        for item in kit_qs.select_related('responsavel').order_by('tipo', 'id_patrimonio')[:8]
    ]

    missing_lifecycle = []
    if not equipamento.data_aquisicao:
        missing_lifecycle.append('data de compra')
    if not equipamento.valor_aquisicao:
        missing_lifecycle.append('valor')
    if not equipamento.fornecedor:
        missing_lifecycle.append('fornecedor')
    if not equipamento.garantia_ate:
        missing_lifecycle.append('garantia')

    risks = []
    if equipamento.status == StatusEquipamento.EM_USO and not equipamento.responsavel_id:
        risks.append({'tone': 'critical', 'label': 'Em uso sem responsavel'})
    if not equipamento.site or not equipamento.setor:
        risks.append({'tone': 'warning', 'label': 'Localizacao incompleta'})
    if missing_lifecycle:
        risks.append({'tone': 'warning', 'label': 'Ciclo de vida incompleto'})
    if equipamento.garantia_ate and equipamento.garantia_ate < timezone.localdate():
        risks.append({'tone': 'warning', 'label': 'Garantia vencida'})
    if equipamento.monitoramento_ativo and diagnostico_telemetria.get('status') in {'critical', 'unknown'}:
        risks.append({'tone': 'critical', 'label': 'Telemetria exige atencao'})
    if divergencias_inventario:
        risks.append({'tone': 'warning', 'label': f'{len(divergencias_inventario)} divergencia(s)'})
    if equipamento.status == StatusEquipamento.EM_USO and chamados_qs.filter(aceite_digital__status=StatusTermoAceite.ASSINADO).count() == 0:
        risks.append({'tone': 'warning', 'label': 'Sem termo assinado vinculado'})
    if not _tem_certificado_limpeza_dados(equipamento) and equipamento.status in {
        StatusEquipamento.DESCARTADO,
        StatusEquipamento.EM_MANUTENCAO,
    }:
        risks.append({'tone': 'warning', 'label': 'Sem certificado de limpeza'})

    nodes = [
        {
            'title': 'Colaborador',
            'value': equipamento.responsavel.nome_completo if equipamento.responsavel else '-',
            'caption': equipamento.responsavel.matricula if equipamento.responsavel else 'Sem responsavel',
            'icon': 'fa-user',
            'tone': 'good' if equipamento.responsavel else 'warn',
        },
        {
            'title': 'Local',
            'value': equipamento.site or '-',
            'caption': ' / '.join(part for part in [equipamento.setor, equipamento.andar_sala] if part) or 'Localizacao incompleta',
            'icon': 'fa-location-dot',
            'tone': 'good' if equipamento.site and equipamento.setor else 'warn',
        },
        {
            'title': 'Agente',
            'value': diagnostico_telemetria.get('agent_name') or '-',
            'caption': diagnostico_telemetria.get('connection_label') or 'Sem monitoramento',
            'icon': 'fa-satellite-dish',
            'tone': 'good' if diagnostico_telemetria.get('status') == 'healthy' else 'warn',
        },
        {
            'title': 'Chamados',
            'value': chamados_qs.count(),
            'caption': f'{chamados_abertos} aberto(s)',
            'icon': 'fa-ticket',
            'tone': 'warn' if chamados_abertos else 'good',
        },
        {
            'title': 'Termos',
            'value': termos_assinados,
            'caption': 'assinatura(s) nos chamados recentes',
            'icon': 'fa-file-signature',
            'tone': 'good' if termos_assinados else 'warn',
        },
        {
            'title': 'Documentos',
            'value': equipamento.documentos.count(),
            'caption': 'evidencia(s) imutavel(is)',
            'icon': 'fa-folder-open',
            'tone': 'good' if equipamento.documentos.exists() else 'warn',
        },
        {
            'title': 'CMDB',
            'value': len(relationship_items),
            'caption': 'vinculo(s) real(is)',
            'icon': 'fa-diagram-project',
            'tone': 'good' if relationship_items else 'warn',
        },
    ]

    return {
        'center_icon': _asset_type_icon(equipamento.tipo),
        'nodes': nodes,
        'relationships': relationship_items,
        'kit_items': kit_items,
        'chamados_recentes': chamados_recentes,
        'risks': risks[:6],
        'missing_lifecycle': missing_lifecycle,
        'has_risks': bool(risks),
    }


def _resumo_campanha(campanha):
    esperados = list(campanha.equipamentos_esperados())
    leituras = list(
        campanha.leituras.select_related('equipamento', 'equipamento__responsavel', 'lido_por').order_by('-lido_em')
    )
    leituras_por_equipamento = {leitura.equipamento_id: leitura for leitura in leituras if leitura.equipamento_id}
    encontrados = [
        {
            'equipamento': equipamento,
            'leitura': leituras_por_equipamento.get(equipamento.pk),
        }
        for equipamento in esperados
        if equipamento.pk in leituras_por_equipamento
    ]
    ausentes = [equipamento for equipamento in esperados if equipamento.pk not in leituras_por_equipamento]
    divergentes = [leitura for leitura in leituras if leitura.resultado == ResultadoLeituraInventarioFisico.LOCAL_DIVERGENTE]
    desconhecidos = [leitura for leitura in leituras if leitura.resultado == ResultadoLeituraInventarioFisico.DESCONHECIDO]
    return {
        'esperados': esperados,
        'encontrados': encontrados,
        'ausentes': ausentes,
        'divergentes': divergentes,
        'desconhecidos': desconhecidos,
        'leituras': leituras,
        'metricas': {
            'esperados': len(esperados),
            'encontrados': len(encontrados),
            'ausentes': len(ausentes),
            'divergentes': len(divergentes),
            'desconhecidos': len(desconhecidos),
            'leituras': len(leituras),
        },
    }


@require_GET
def qr_equipamento_publico(request, id_patrimonio):
    equipamento = get_object_or_404(
        Equipamento.objects.select_related('responsavel'),
        id_patrimonio=id_patrimonio,
    )
    return render(
        request,
        'equipamentos/qr_publico.html',
        {
            'equipamento': equipamento,
        },
    )


@login_required
def lista_equipamentos(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    qs = Equipamento.objects.select_related('responsavel', 'criado_por').order_by('-created_at')
    q = request.GET.get('q', '')
    status = request.GET.get('status', '')
    tipo = request.GET.get('tipo', '')
    site = request.GET.get('site', '').strip()
    setor = request.GET.get('setor', '').strip()
    data_inicio = parse_date(request.GET.get('data_inicio', ''))
    data_fim = parse_date(request.GET.get('data_fim', ''))

    if q:
        qs = qs.filter(
            Q(id_patrimonio__icontains=q)
            | Q(marca__icontains=q)
            | Q(modelo__icontains=q)
            | Q(service_tag__icontains=q)
        )
    if status:
        qs = qs.filter(status=status)
    if tipo:
        qs = qs.filter(tipo=tipo)
    if site == '__blank__':
        qs = qs.filter(Q(site='') | Q(site__isnull=True))
    elif site:
        qs = qs.filter(site=site)
    if setor == '__blank__':
        qs = qs.filter(Q(setor='') | Q(setor__isnull=True))
    elif setor:
        qs = qs.filter(setor=setor)
    if data_inicio:
        qs = qs.filter(created_at__date__gte=data_inicio)
    if data_fim:
        qs = qs.filter(created_at__date__lte=data_fim)

    params = request.GET.copy()
    params.pop('page', None)
    query_string = params.urlencode()

    paginator = Paginator(qs, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'equipamentos/lista.html',
        {
            'page_obj': page,
            'q': q,
            'status': status,
            'tipo': tipo,
            'site': site,
            'setor': setor,
            'data_inicio': data_inicio,
            'data_fim': data_fim,
            'query_string': query_string,
        },
    )


@login_required
def importar_equipamentos_csv_view(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    form = ImportacaoEquipamentosCSVForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        try:
            resultado = importar_equipamentos_csv(
                form.cleaned_data['arquivo'],
                criado_por=request.user,
                descricao=form.cleaned_data.get('descricao', ''),
            )
        except ValidationError as exc:
            form.add_error('arquivo', exc.messages[0] if exc.messages else 'Não foi possível importar o CSV.')
        except Exception:
            form.add_error('arquivo', 'O arquivo não pôde ser processado. Verifique o formato e tente novamente.')
        else:
            mensagens = [
                f"{resultado['criados']} criados",
                f"{resultado['atualizados']} atualizados",
                f"{resultado['erros']} linhas com erro",
            ]
            if resultado['erros']:
                messages.warning(request, f"Importação concluída com avisos: {', '.join(mensagens)}.")
            else:
                messages.success(request, f"Importação concluída: {', '.join(mensagens)}.")
            return redirect('estoque')

    return render(
        request,
        'equipamentos/importar_csv.html',
        {
            'form': form,
            'titulo': 'Importar equipamentos por CSV',
        },
    )


@login_required
def campanhas_inventario_fisico(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    campanhas = CampanhaInventarioFisico.objects.select_related('criado_por').prefetch_related(
        Prefetch('leituras', queryset=LeituraInventarioFisico.objects.select_related('equipamento'))
    )
    cards = []
    for campanha in campanhas:
        resumo = _resumo_campanha(campanha)
        cards.append({'campanha': campanha, 'metricas': resumo['metricas']})

    return render(
        request,
        'equipamentos/campanhas_inventario.html',
        {
            'cards': cards,
        },
    )


@login_required
def higiene_dados(request):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    lotes = list(
        EntradaLote.objects.select_related('criado_por', 'classificado_por')
        .annotate(total_rastreado=Count('equipamentos_criados'))
        .order_by('-created_at')
    )
    lote_id = request.GET.get('lote', '').strip()
    lote = next((item for item in lotes if str(item.pk) == lote_id), None)
    if lote is None and lotes:
        lote = lotes[0]

    impacto = batch_impact(lote) if lote else None
    integridade = batch_file_integrity(lote) if lote else None
    operacao_ativa = (
        OperacaoHigieneDados.objects.filter(status__in=ACTIVE_OPERATION_STATUSES)
        .select_related('lote', 'solicitado_por')
        .first()
    )
    return render(
        request,
        'equipamentos/higiene_dados.html',
        {
            'lotes': lotes,
            'lote': lote,
            'impacto': impacto,
            'integridade': integridade,
            'amostras': batch_samples(lote) if lote else [],
            'classificacao_form': ClassificarLoteForm(instance=lote) if lote else None,
            'operacao_ativa': operacao_ativa,
            'operacoes': OperacaoHigieneDados.objects.select_related('lote', 'solicitado_por')[:10],
            'total_equipamentos': Equipamento.objects.count(),
            'total_rastreado': Equipamento.objects.filter(lote_origem__isnull=False).count(),
            'total_sem_origem': Equipamento.objects.filter(lote_origem__isnull=True).count(),
            'lotes_pendentes': sum(
                item.classificacao == ClassificacaoLote.NAO_CLASSIFICADO for item in lotes
            ),
        },
    )


@login_required
@require_POST
def classificar_lote_dados(request, pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    lote = get_object_or_404(EntradaLote, pk=pk)
    if lote.operacoes_higiene.filter(status__in=ACTIVE_OPERATION_STATUSES).exists():
        messages.error(request, 'A classificacao nao pode mudar durante uma operacao de limpeza.')
        return redirect(f"{reverse('higiene_dados')}?lote={lote.pk}")

    form = ClassificarLoteForm(request.POST, instance=lote)
    if form.is_valid():
        lote = form.save(commit=False)
        lote.classificado_por = request.user
        lote.classificado_em = timezone.now()
        lote.save()
        messages.success(request, 'Classificacao do lote registrada com rastreabilidade.')
    else:
        messages.error(request, 'Revise a classificacao e informe uma justificativa valida.')
    return redirect(f"{reverse('higiene_dados')}?lote={lote.pk}")


@login_required
@require_http_methods(['GET', 'POST'])
def confirmar_limpeza_lote(request, pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    lote = get_object_or_404(EntradaLote.objects.select_related('classificado_por'), pk=pk)
    if lote.classificacao != ClassificacaoLote.ARTIFICIAL:
        messages.error(request, 'Classifique o lote como artificial antes de preparar a limpeza.')
        return redirect(f"{reverse('higiene_dados')}?lote={lote.pk}")

    impacto = batch_impact(lote)
    integridade = batch_file_integrity(lote)
    form = ConfirmarLimpezaLoteForm(request.POST or None, lote=lote, user=request.user)
    bloqueio = ''
    if not integridade['valid']:
        bloqueio = integridade['message']
    elif not impacto['equipamentos']:
        bloqueio = 'Este lote nao possui equipamentos pendentes de limpeza.'
    elif impacto['bloqueios']:
        bloqueio = 'Existem agentes, telemetria ou evidencias imutaveis vinculadas a este lote.'
    elif OperacaoHigieneDados.objects.filter(status__in=ACTIVE_OPERATION_STATUSES).exists():
        bloqueio = 'Ja existe uma operacao de higiene em andamento.'

    if request.method == 'POST':
        operacao = None
        if not bloqueio and form.is_valid():
            with transaction.atomic():
                lote_bloqueado = EntradaLote.objects.select_for_update().get(pk=lote.pk)
                if lote_bloqueado.classificacao != ClassificacaoLote.ARTIFICIAL:
                    form.add_error(None, 'A classificacao do lote foi alterada. Atualize a pagina.')
                elif OperacaoHigieneDados.objects.filter(status__in=ACTIVE_OPERATION_STATUSES).exists():
                    form.add_error(None, 'Ja existe uma operacao de higiene em andamento.')
                else:
                    operacao = OperacaoHigieneDados.objects.create(
                        lote=lote_bloqueado,
                        total_previsto=impacto['equipamentos'],
                        impacto=impacto,
                        arquivo_sha256=integridade['current_hash'],
                        solicitado_por=request.user,
                    )
            if operacao is not None:
                from .tasks import executar_limpeza_lote_task

                try:
                    executar_limpeza_lote_task.delay(str(operacao.pk))
                except Exception as exc:
                    operacao.status = StatusOperacaoHigiene.FALHOU
                    operacao.erro = f'Nao foi possivel enviar a operacao para o worker: {exc}'[:4000]
                    operacao.concluido_em = timezone.now()
                    operacao.save(update_fields=['status', 'erro', 'concluido_em', 'updated_at'])
                    messages.error(request, operacao.erro)
                else:
                    messages.success(request, 'Limpeza preparada. O backup de seguranca sera criado primeiro.')
                return redirect(f"{reverse('higiene_dados')}?lote={lote.pk}")

    return render(
        request,
        'equipamentos/limpeza_lote_confirmar.html',
        {
            'lote': lote,
            'impacto': impacto,
            'integridade': integridade,
            'form': form,
            'bloqueio': bloqueio,
            'frase_esperada': form.frase_esperada,
        },
    )


@login_required
@require_GET
def status_limpeza_dados(request, operation_id):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return JsonResponse({'detail': 'Acesso negado.'}, status=403)
    operacao = get_object_or_404(OperacaoHigieneDados, pk=operation_id)
    response = JsonResponse(operation_payload(operacao))
    response['Cache-Control'] = 'no-store'
    return response


@login_required
def criar_campanha_inventario_fisico(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    form = CampanhaInventarioFisicoForm(request.POST or None)
    if form.is_valid():
        campanha = form.save(commit=False)
        campanha.criado_por = request.user
        campanha.save()
        messages.success(request, 'Campanha de inventario fisico criada.')
        return redirect('detalhe_campanha_inventario_fisico', pk=campanha.pk)

    return render(
        request,
        'equipamentos/campanha_inventario_form.html',
        {
            'form': form,
            'title': 'Nova campanha de inventario fisico',
        },
    )


@login_required
def agentes_monitoramento(request):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    agentes = (
        AgenteMonitoramento.objects.select_related('equipamento_vinculado', 'criado_por')
        .order_by('-ativo', 'nome')
    )
    return render(
        request,
        'equipamentos/agentes_monitoramento.html',
        {
            'agentes': agentes,
        },
    )


@login_required
def criar_agente_monitoramento(request):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    form = AgenteMonitoramentoForm(request.POST or None)
    agente = None
    token_gerado = ''
    if form.is_valid():
        agente = form.save(commit=False)
        agente.criado_por = request.user
        agente.save()
        token_gerado = agente.token_emitido
        messages.success(request, 'Agente criado. Copie o token agora e configure a instalacao Windows.')

    return render(
        request,
        'equipamentos/agente_monitoramento_form.html',
        {
            'form': form if agente is None else AgenteMonitoramentoForm(),
            'agente': agente,
            'token_gerado': token_gerado,
            'title': 'Novo agente Windows',
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def rotacionar_agente_monitoramento(request, pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    agente = get_object_or_404(AgenteMonitoramento.objects.select_related('equipamento_vinculado'), pk=pk)
    form = SensitiveActionConfirmationForm(request.POST or None, user=request.user)
    novo_token = None
    if request.method == 'POST' and form.is_valid():
        novo_token = agente.rotacionar_token()
        messages.success(request, 'Token rotacionado. Atualize a configuracao do agente Windows com o novo token.')

    return render(
        request,
        'equipamentos/agente_confirmar_acao.html',
        {
            'agente': agente,
            'form': form,
            'novo_token': novo_token,
            'action_title': 'Rotacionar token do agente',
            'action_button': 'Rotacionar token',
            'action_icon': 'fa-rotate',
            'action_variant': 'warning',
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def revogar_agente_monitoramento(request, pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    agente = get_object_or_404(AgenteMonitoramento.objects.select_related('equipamento_vinculado'), pk=pk)
    form = SensitiveActionConfirmationForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        agente.revogar_token()
        messages.success(request, 'Token revogado. O agente nao podera mais enviar telemetria.')
        return redirect('agentes_monitoramento')

    return render(
        request,
        'equipamentos/agente_confirmar_acao.html',
        {
            'agente': agente,
            'form': form,
            'action_title': 'Revogar token do agente',
            'action_button': 'Revogar token',
            'action_icon': 'fa-ban',
            'action_variant': 'danger',
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def detalhe_campanha_inventario_fisico(request, pk):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    campanha = get_object_or_404(CampanhaInventarioFisico.objects.select_related('criado_por'), pk=pk)
    form = LeituraInventarioFisicoForm()

    if request.method == 'POST':
        action = request.POST.get('action', 'scan')
        if action == 'concluir':
            campanha.status = StatusCampanhaInventarioFisico.CONCLUIDA
            campanha.encerrada_em = timezone.now()
            campanha.save(update_fields=['status', 'encerrada_em', 'updated_at'])
            messages.success(request, 'Campanha concluida.')
            return redirect('detalhe_campanha_inventario_fisico', pk=campanha.pk)
        if action == 'reabrir':
            campanha.status = StatusCampanhaInventarioFisico.EM_ANDAMENTO
            campanha.encerrada_em = None
            campanha.save(update_fields=['status', 'encerrada_em', 'updated_at'])
            messages.success(request, 'Campanha reaberta para novas leituras.')
            return redirect('detalhe_campanha_inventario_fisico', pk=campanha.pk)

        form = LeituraInventarioFisicoForm(request.POST)
        if not campanha.ativa:
            messages.error(request, 'Reabra a campanha antes de registrar novas leituras.')
            return redirect('detalhe_campanha_inventario_fisico', pk=campanha.pk)
        if form.is_valid():
            patrimonio = _extrair_patrimonio_lido(form.cleaned_data['codigo'])
            equipamento = Equipamento.objects.filter(id_patrimonio__iexact=patrimonio).select_related('responsavel').first()
            resultado = _resultado_leitura(campanha, equipamento)
            leitura, created = LeituraInventarioFisico.objects.update_or_create(
                campanha=campanha,
                id_patrimonio_lido=patrimonio,
                defaults={
                    'equipamento': equipamento,
                    'resultado': resultado,
                    'site_campanha': campanha.site,
                    'setor_campanha': campanha.setor,
                    'andar_sala_campanha': campanha.andar_sala,
                    'observacao': form.cleaned_data.get('observacao', ''),
                    'lido_por': request.user,
                    'lido_em': timezone.now(),
                },
            )
            if equipamento:
                issue_passport_version(
                    equipamento,
                    user=request.user,
                    reason=MotivoVersaoPassaporte.INVENTARIO,
                    summary=f'Leitura na campanha {campanha.titulo}.',
                )
            if resultado == ResultadoLeituraInventarioFisico.ENCONTRADO:
                messages.success(request, f'{leitura.id_patrimonio_lido} encontrado no escopo da campanha.')
            elif resultado == ResultadoLeituraInventarioFisico.LOCAL_DIVERGENTE:
                messages.warning(request, f'{leitura.id_patrimonio_lido} pertence a outro local no cadastro.')
            else:
                messages.warning(request, f'{leitura.id_patrimonio_lido} nao existe no cadastro.')
            if not created:
                messages.info(request, 'Leitura existente atualizada com o horario mais recente.')
            return redirect('detalhe_campanha_inventario_fisico', pk=campanha.pk)

    resumo = _resumo_campanha(campanha)
    return render(
        request,
        'equipamentos/campanha_inventario_detalhe.html',
        {
            'campanha': campanha,
            'form': form,
            **resumo,
        },
    )


def _endpoint_status(findings, posture):
    if any(item.severidade == 'critical' for item in findings):
        return {'key': 'critical', 'label': 'Ação imediata', 'icon': 'fa-circle-exclamation'}
    if any(item.severidade == 'warning' for item in findings):
        return {'key': 'warning', 'label': 'Atenção', 'icon': 'fa-triangle-exclamation'}
    if posture:
        return {'key': 'healthy', 'label': 'Protegido', 'icon': 'fa-circle-check'}
    return {'key': 'unknown', 'label': 'Não verificado', 'icon': 'fa-circle-question'}


def _postura_endpoint(equipment):
    try:
        return equipment.postura_endpoint
    except PosturaEndpoint.DoesNotExist:
        return None


@login_required
def central_seguranca_endpoints(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()
    active_findings = AchadoConformidadeEndpoint.objects.filter(ativo=True).order_by('severidade', '-verificado_em')
    assets_qs = (
        Equipamento.objects.filter(tipo__in=ENDPOINT_TYPES)
        .select_related('responsavel', 'last_telemetria_agente', 'postura_endpoint')
        .prefetch_related(Prefetch('achados_endpoint', queryset=active_findings, to_attr='achados_endpoint_ativos'))
        .annotate(
            software_count=Count(
                'softwares_instalados',
                filter=Q(softwares_instalados__presente=True),
                distinct=True,
            )
        )
        .order_by('id_patrimonio')
    )
    if query:
        assets_qs = assets_qs.filter(
            Q(id_patrimonio__icontains=query)
            | Q(marca__icontains=query)
            | Q(modelo__icontains=query)
            | Q(responsavel__first_name__icontains=query)
            | Q(responsavel__last_name__icontains=query)
            | Q(last_telemetria_agente__host_name__icontains=query)
        )

    critical_qs = assets_qs.filter(achados_endpoint__ativo=True, achados_endpoint__severidade='critical').distinct()
    warning_qs = (
        assets_qs.exclude(achados_endpoint__ativo=True, achados_endpoint__severidade='critical')
        .filter(achados_endpoint__ativo=True, achados_endpoint__severidade='warning')
        .distinct()
    )
    healthy_qs = (
        assets_qs.filter(postura_endpoint__isnull=False)
        .exclude(achados_endpoint__ativo=True)
        .distinct()
    )
    unknown_qs = (
        assets_qs.filter(postura_endpoint__isnull=True)
        .exclude(achados_endpoint__ativo=True)
        .distinct()
    )
    status_querysets = {
        'critical': critical_qs,
        'warning': warning_qs,
        'healthy': healthy_qs,
        'unknown': unknown_qs,
    }
    status_counts = {key: queryset.count() for key, queryset in status_querysets.items()}
    if status_filter in status_querysets:
        assets_qs = status_querysets[status_filter]

    page = Paginator(assets_qs, 50).get_page(request.GET.get('page'))
    rows = []
    for equipment in page.object_list:
        posture = _postura_endpoint(equipment)
        findings = list(equipment.achados_endpoint_ativos)
        status = _endpoint_status(findings, posture)
        rows.append(
            {
                'equipment': equipment,
                'posture': posture,
                'findings': findings,
                'status': status,
                'top_finding': findings[0] if findings else None,
            }
        )

    all_findings = list(
        AchadoConformidadeEndpoint.objects.filter(ativo=True)
        .select_related('equipamento')
        .order_by('severidade', '-verificado_em')[:12]
    )
    context = {
        'rows': rows,
        'page': page,
        'query': query,
        'status_filter': status_filter,
        'status_counts': status_counts,
        'total_count': sum(status_counts.values()),
        'active_findings': all_findings,
        'policies_count': PoliticaSoftware.objects.filter(ativa=True).count(),
    }
    return render(request, 'equipamentos/endpoint_central.html', context)


@login_required
def detalhe_endpoint(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipment = get_object_or_404(
        Equipamento.objects.select_related('responsavel', 'last_telemetria_agente'),
        id_patrimonio=id_patrimonio,
        tipo__in=ENDPOINT_TYPES,
    )
    sincronizar_achados_endpoint(equipment, notify=False)
    posture = _postura_endpoint(equipment)
    findings = list(equipment.achados_endpoint.filter(ativo=True).order_by('severidade', '-verificado_em'))
    policies = list(PoliticaSoftware.objects.filter(ativa=True))
    software_query = request.GET.get('software', '').strip()
    software_qs = equipment.softwares_instalados.filter(presente=True).order_by('nome', 'versao')
    if software_query:
        software_qs = software_qs.filter(
            Q(nome__icontains=software_query)
            | Q(fornecedor__icontains=software_query)
            | Q(versao__icontains=software_query)
        )
    software_page = Paginator(software_qs, 50).get_page(request.GET.get('page'))
    active_license_products = list(ProdutoLicencaSoftware.objects.filter(ativo=True))
    software_page.object_list = [
        {
            'software': item,
            'classification': classificar_software(item, policies),
            'licensing': classificar_software_licenciamento(item, active_license_products),
        }
        for item in software_page.object_list
    ]
    licensing_summary = resumo_licenciamento_endpoint(
        equipment.softwares_instalados.filter(presente=True).order_by('nome', 'versao'),
        active_license_products,
    )
    collectors = []
    collector_meta = {
        'software': ('Softwares instalados', 'fa-boxes-stacked'),
        'windows_updates': ('Windows Update', 'fa-arrows-rotate'),
        'bitlocker': ('BitLocker', 'fa-lock'),
        'antivirus': ('Antivírus', 'fa-shield-halved'),
    }
    for key, (label, icon) in collector_meta.items():
        result = posture.coletores.get(key) if posture and isinstance(posture.coletores, dict) else None
        if isinstance(result, dict):
            collector_status = result.get('status', 'unknown')
            message = result.get('message', '')
        else:
            collector_status = result or 'unknown'
            message = ''
        collectors.append(
            {
                'key': key,
                'label': label,
                'icon': icon,
                'status': 'healthy' if collector_status == 'ok' else 'warning' if collector_status == 'error' else 'unknown',
                'status_label': 'Coletado' if collector_status == 'ok' else 'Falhou' if collector_status == 'error' else 'Não verificado',
                'message': message,
            }
        )
    context = {
        'equipamento': equipment,
        'posture': posture,
        'findings': findings,
        'status': _endpoint_status(findings, posture),
        'collectors': collectors,
        'software_page': software_page,
        'software_query': software_query,
        'software_total': equipment.softwares_instalados.filter(presente=True).count(),
        'license_inventory_counters': licensing_summary['counters'],
        'software_events': EventoSoftwareEndpoint.objects.filter(equipamento=equipment).order_by('-detectado_em')[:30],
    }
    return render(request, 'equipamentos/endpoint_detail.html', context)


@login_required
@require_POST
def criar_produto_licenca_por_software(request, software_pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    software = get_object_or_404(
        SoftwareInstalado.objects.select_related('equipamento'),
        pk=software_pk,
        presente=True,
    )
    licensing = classificar_software_licenciamento(software)
    if licensing['produto']:
        messages.info(request, f'{software.nome} ja esta controlado por {licensing["produto"].nome}.')
        return redirect('detalhe_produto_licenca', pk=licensing['produto'].pk)

    suggestion = licensing['suggestion']
    try:
        with transaction.atomic():
            produto = ProdutoLicencaSoftware.objects.create(
                nome=suggestion['nome'],
                fabricante=suggestion['fabricante'],
                metrica=suggestion['metrica'],
                campo=suggestion['campo'],
                modo=suggestion['modo'],
                valor_correspondencia=suggestion['valor_correspondencia'],
                aviso_renovacao_dias=suggestion['aviso_renovacao_dias'],
                percentual_alerta_ociosidade=suggestion['percentual_alerta_ociosidade'],
                observacoes=(
                    f'Criado a partir do inventario real do endpoint {software.equipamento.id_patrimonio}. '
                    f'Classificacao automatica: {licensing["label"]}. Motivo: {licensing["reason"]}'
                ),
                criado_por=request.user,
                atualizado_por=request.user,
            )
            registrar_evento_licenca(
                produto,
                TipoEventoLicencaSoftware.PRODUTO_CRIADO,
                f'Produto criado a partir do software detectado em {software.equipamento.id_patrimonio}.',
                user=request.user,
                detalhes={
                    'software_id': software.pk,
                    'equipamento_id': software.equipamento_id,
                    'classificacao': licensing['key'],
                    'nome_detectado': software.nome,
                    'fornecedor_detectado': software.fornecedor,
                    'versao_detectada': software.versao,
                },
            )
    except IntegrityError:
        produto = produto_controlado = classificar_software_licenciamento(software).get('produto')
        if produto_controlado:
            messages.info(request, f'{software.nome} ja esta controlado por {produto_controlado.nome}.')
            return redirect('detalhe_produto_licenca', pk=produto_controlado.pk)
        messages.error(request, 'Ja existe uma regra de licenca com essa correspondencia. Abra a Central de Licencas para revisar.')
        return redirect('detalhe_endpoint', id_patrimonio=software.equipamento.id_patrimonio)

    sincronizar_achados_licenca(produto, notify=False)
    messages.success(
        request,
        f'{produto.nome} entrou no catalogo licenciado. Agora informe quantidade, validade, custo e fornecedor.',
    )
    return redirect('detalhe_produto_licenca', pk=produto.pk)


@login_required
def politicas_seguranca_endpoints(request):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    configuration = ConfiguracaoConformidadeEndpoint.atual()
    policy = None
    edit_id = request.GET.get('editar') or request.POST.get('policy_id')
    if edit_id:
        policy = get_object_or_404(PoliticaSoftware, pk=edit_id)
    configuration_form = ConfiguracaoConformidadeEndpointForm(instance=configuration, prefix='config')
    policy_form = PoliticaSoftwareForm(instance=policy, prefix='policy')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'save_configuration':
            configuration_form = ConfiguracaoConformidadeEndpointForm(
                request.POST,
                instance=configuration,
                prefix='config',
            )
            if configuration_form.is_valid():
                saved = configuration_form.save(commit=False)
                saved.atualizado_por = request.user
                saved.save()
                from .tasks import verificar_conformidade_endpoints_task

                transaction.on_commit(verificar_conformidade_endpoints_task.delay)
                messages.success(request, 'Critérios atualizados. A reavaliação dos endpoints foi iniciada.')
                return redirect('politicas_seguranca_endpoints')
        elif action == 'save_policy':
            policy_form = PoliticaSoftwareForm(request.POST, instance=policy, prefix='policy')
            if policy_form.is_valid():
                saved = policy_form.save(commit=False)
                if not saved.pk:
                    saved.criado_por = request.user
                saved.atualizado_por = request.user
                saved.save()
                from .tasks import verificar_conformidade_endpoints_task

                transaction.on_commit(verificar_conformidade_endpoints_task.delay)
                messages.success(request, 'Política salva. A reavaliação dos endpoints foi iniciada.')
                return redirect('politicas_seguranca_endpoints')

    context = {
        'configuration': configuration,
        'configuration_form': configuration_form,
        'policy_form': policy_form,
        'editing_policy': policy,
        'policies': PoliticaSoftware.objects.select_related('atualizado_por').order_by('classificacao', 'titulo'),
    }
    return render(request, 'equipamentos/endpoint_policies.html', context)


@login_required
@require_POST
def alternar_politica_software(request, pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento
    policy = get_object_or_404(PoliticaSoftware, pk=pk)
    policy.ativa = not policy.ativa
    policy.atualizado_por = request.user
    policy.save(update_fields=['ativa', 'atualizado_por', 'updated_at'])
    from .tasks import verificar_conformidade_endpoints_task

    transaction.on_commit(verificar_conformidade_endpoints_task.delay)
    messages.success(request, f'Política {"ativada" if policy.ativa else "desativada"}. Reavaliação iniciada.')
    return redirect('politicas_seguranca_endpoints')


@login_required
def central_licencas_software(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()
    showing_inactive = status_filter == 'inactive'
    active_products = list(
        ProdutoLicencaSoftware.objects.filter(ativo=not showing_inactive)
        .select_related('atualizado_por')
        .prefetch_related('direitos', 'atribuicoes')
        .order_by('nome')
    )
    dashboard = resumo_central_licencas(active_products)
    rows = dashboard['rows']
    if query:
        normalized_query = query.casefold()
        rows = [
            row
            for row in rows
            if normalized_query in row['produto'].nome.casefold()
            or normalized_query in row['produto'].fabricante.casefold()
            or normalized_query in row['produto'].valor_correspondencia.casefold()
        ]
    if status_filter in {'critical', 'warning', 'healthy', 'empty'}:
        rows = [row for row in rows if row['status']['key'] == status_filter]

    page = Paginator(rows, 50).get_page(request.GET.get('page'))
    context = {
        **dashboard,
        'rows': page.object_list,
        'page': page,
        'query': query,
        'status_filter': status_filter,
        'showing_inactive': showing_inactive,
        'product_scope_label': 'Produtos inativos' if showing_inactive else 'Produtos ativos',
        'inactive_products': ProdutoLicencaSoftware.objects.filter(ativo=False).count(),
        'active_findings': AchadoLicencaSoftware.objects.filter(ativo=True, produto__ativo=True)
        .select_related('produto')
        .order_by('severidade', '-verificado_em')[:12],
    }
    return render(request, 'equipamentos/license_central.html', context)


@login_required
def detalhe_produto_licenca(request, pk):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    produto = get_object_or_404(ProdutoLicencaSoftware, pk=pk)
    summary = sincronizar_achados_licenca(produto, notify=False)
    installation_rows = {}
    for software in summary['softwares']:
        installation_rows.setdefault(
            software.equipamento_id,
            {'equipamento': software.equipamento, 'software': software},
        )
    installation_page = Paginator(list(installation_rows.values()), 50).get_page(request.GET.get('instalacoes'))
    assignments = produto.atribuicoes.select_related('usuario', 'equipamento', 'criado_por').order_by(
        '-ativa',
        '-atribuida_em',
    )
    assignment_page = Paginator(assignments, 30).get_page(request.GET.get('atribuicoes'))
    rights = produto.direitos.select_related('criado_por', 'atualizado_por').prefetch_related('documentos__enviado_por')
    context = {
        **summary,
        'produto': produto,
        'installation_page': installation_page,
        'assignment_page': assignment_page,
        'direitos_todos': rights.order_by('status', 'expira_em', 'identificador'),
        'eventos': produto.eventos.select_related('realizado_por').order_by('-registrado_em')[:50],
        'assignment_form': AtribuicaoLicencaSoftwareForm(produto=produto),
    }
    return render(request, 'equipamentos/license_detail.html', context)


@login_required
def salvar_produto_licenca(request, pk=None):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    produto = get_object_or_404(ProdutoLicencaSoftware, pk=pk) if pk else None
    form = ProdutoLicencaSoftwareForm(request.POST or None, instance=produto)
    if request.method == 'POST' and form.is_valid():
        is_new = produto is None
        saved = form.save(commit=False)
        if is_new:
            saved.criado_por = request.user
        saved.atualizado_por = request.user
        saved.save()
        registrar_evento_licenca(
            saved,
            TipoEventoLicencaSoftware.PRODUTO_CRIADO if is_new else TipoEventoLicencaSoftware.PRODUTO_ATUALIZADO,
            'Produto licenciado criado.' if is_new else 'Configuração do produto licenciado atualizada.',
            user=request.user,
            detalhes={
                'metric': saved.metrica,
                'match_field': saved.campo,
                'match_mode': saved.modo,
                'match_value': saved.valor_correspondencia,
                'active': saved.ativo,
            },
        )
        sincronizar_achados_licenca(saved, notify=False)
        messages.success(request, 'Produto licenciado criado e reconciliado.' if is_new else 'Produto atualizado e reconciliado.')
        return redirect('detalhe_produto_licenca', pk=saved.pk)
    return render(
        request,
        'equipamentos/license_product_form.html',
        {'form': form, 'produto': produto},
    )


@login_required
def salvar_direito_licenca(request, produto_pk, pk=None):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento

    produto = get_object_or_404(ProdutoLicencaSoftware, pk=produto_pk)
    direito = get_object_or_404(DireitoLicencaSoftware, pk=pk, produto=produto) if pk else None
    previous_status = direito.status if direito else None
    form = DireitoLicencaSoftwareForm(request.POST or None, instance=direito)
    if request.method == 'POST' and form.is_valid():
        is_new = direito is None
        saved = form.save(commit=False)
        saved.produto = produto
        if is_new:
            saved.criado_por = request.user
        saved.atualizado_por = request.user
        if saved.status == StatusDireitoLicencaSoftware.ENCERRADO and previous_status != saved.status:
            saved.encerrado_em = timezone.now()
        elif saved.status == StatusDireitoLicencaSoftware.ATIVO:
            saved.encerrado_em = None
            saved.motivo_encerramento = ''
        saved.save()
        event_type = TipoEventoLicencaSoftware.DIREITO_CRIADO if is_new else TipoEventoLicencaSoftware.DIREITO_ATUALIZADO
        if not is_new and previous_status != saved.status and saved.status == StatusDireitoLicencaSoftware.ENCERRADO:
            event_type = TipoEventoLicencaSoftware.DIREITO_ENCERRADO
        registrar_evento_licenca(
            produto,
            event_type,
            f'Direito {saved.identificador} registrado com {saved.quantidade} licença(s).',
            user=request.user,
            detalhes={
                'entitlement_id': saved.pk,
                'quantity': saved.quantidade,
                'expires_on': saved.expira_em.isoformat() if saved.expira_em else None,
                'status': saved.status,
            },
        )
        sincronizar_achados_licenca(produto, notify=False)
        messages.success(request, 'Direito de licença salvo. A posição foi recalculada.')
        return redirect('detalhe_produto_licenca', pk=produto.pk)
    return render(
        request,
        'equipamentos/license_entitlement_form.html',
        {'form': form, 'produto': produto, 'direito': direito},
    )


@login_required
@require_POST
def atribuir_licenca_software(request, produto_pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento
    produto = get_object_or_404(ProdutoLicencaSoftware, pk=produto_pk)
    form = AtribuicaoLicencaSoftwareForm(request.POST, produto=produto)
    if form.is_valid():
        try:
            atribuicao = form.save(user=request.user)
        except IntegrityError:
            messages.warning(request, 'Este usuário ou equipamento já possui uma atribuição ativa para o produto.')
        else:
            registrar_evento_licenca(
                produto,
                TipoEventoLicencaSoftware.ATRIBUICAO_CRIADA,
                f'Licença atribuída manualmente a {atribuicao.usuario or atribuicao.equipamento}.',
                user=request.user,
                detalhes={'assignment_id': atribuicao.pk},
            )
            sincronizar_achados_licenca(produto, notify=False)
            messages.success(request, 'Atribuição registrada e posição recalculada.')
    else:
        errors = ' '.join(str(error) for field_errors in form.errors.values() for error in field_errors)
        messages.error(request, 'Não foi possível atribuir: ' + errors)
    return redirect('detalhe_produto_licenca', pk=produto.pk)


@login_required
@require_POST
def revogar_atribuicao_licenca(request, pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento
    atribuicao = get_object_or_404(AtribuicaoLicencaSoftware.objects.select_related('produto'), pk=pk, ativa=True)
    motivo = (request.POST.get('motivo') or '').strip()
    if len(motivo) < 10:
        messages.error(request, 'Explique a revogação em pelo menos 10 caracteres.')
        return redirect('detalhe_produto_licenca', pk=atribuicao.produto_id)
    atribuicao.ativa = False
    atribuicao.revogada_em = timezone.now()
    atribuicao.motivo_revogacao = motivo
    atribuicao.save(update_fields=['ativa', 'revogada_em', 'motivo_revogacao'])
    registrar_evento_licenca(
        atribuicao.produto,
        TipoEventoLicencaSoftware.ATRIBUICAO_REVOGADA,
        f'Atribuição #{atribuicao.pk} revogada: {motivo}',
        user=request.user,
        detalhes={'assignment_id': atribuicao.pk},
    )
    sincronizar_achados_licenca(atribuicao.produto, notify=False)
    messages.success(request, 'Atribuição revogada e histórico preservado.')
    return redirect('detalhe_produto_licenca', pk=atribuicao.produto_id)


@login_required
def adicionar_documento_licenca(request, direito_pk):
    redirecionamento = _exigir_admin(request)
    if redirecionamento:
        return redirecionamento
    direito = get_object_or_404(DireitoLicencaSoftware.objects.select_related('produto'), pk=direito_pk)
    form = DocumentoLicencaSoftwareForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        document = form.save(commit=False)
        document.direito = direito
        document.enviado_por = request.user
        metadata = _metadata_arquivo_documento(form.cleaned_data['arquivo'])
        for field, value in metadata.items():
            setattr(document, field, value)
        document.save()
        registrar_evento_licenca(
            direito.produto,
            TipoEventoLicencaSoftware.DOCUMENTO_ANEXADO,
            f'Documento {document.nome_original} anexado ao direito {direito.identificador}.',
            user=request.user,
            detalhes={
                'document_id': document.pk,
                'entitlement_id': direito.pk,
                'sha256': document.hash_sha256,
            },
        )
        messages.success(request, 'Documento anexado ao histórico imutável da licença.')
        return redirect('detalhe_produto_licenca', pk=direito.produto_id)
    return render(
        request,
        'equipamentos/license_document_form.html',
        {'form': form, 'direito': direito, 'produto': direito.produto},
    )


@login_required
@require_GET
def baixar_documento_licenca(request, pk):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento
    document = get_object_or_404(DocumentoLicencaSoftware, pk=pk)
    try:
        file_handle = document.arquivo.open('rb')
    except (FileNotFoundError, OSError):
        raise Http404('Arquivo não encontrado no armazenamento.') from None
    return FileResponse(
        file_handle,
        as_attachment=True,
        filename=document.nome_original,
        content_type=document.content_type or 'application/octet-stream',
    )


@login_required
def detalhe_equipamento(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(
        Equipamento.objects.select_related('responsavel', 'criado_por', 'last_telemetria_agente'),
        id_patrimonio=id_patrimonio,
    )
    if not equipamento.qrcode_atualizado:
        equipamento._gerar_qrcode()
        equipamento.save(update_fields=['qr_code', 'updated_at'])
    movimentacoes = equipamento.movimentacoes.select_related(
        'usuario_anterior',
        'usuario_novo',
        'realizado_por',
        'chamado',
    ).order_by('-created_at')
    divergencias_inventario = list(equipamento.divergencias_inventario.filter(ativa=True))
    diagnostico_telemetria = build_telemetry_health(
        equipamento,
        divergence_count=len(divergencias_inventario),
    )
    telemetria_eventos = [
        {
            'event': event,
            'status': {
                'info': 'healthy',
                'warning': 'warning',
                'critical': 'critical',
            }.get(event.severidade, 'unknown'),
            'status_label': {
                'info': 'Normal',
                'warning': 'Atenção',
                'critical': 'Crítico',
            }.get(event.severidade, 'Sem dados'),
        }
        for event in equipamento.telemetria_eventos.select_related('agente').order_by('-created_at')[:10]
    ]

    return render(
        request,
        'equipamentos/detalhe.html',
        {
            'equipamento': equipamento,
            'movimentacoes': movimentacoes,
            'documentos': equipamento.documentos.select_related('enviado_por').order_by('-created_at'),
            'alertas_ciclo_vida': equipamento.alertas_ciclo_vida.filter(ativo=True),
            'divergencias_inventario': divergencias_inventario,
            'diagnostico_telemetria': diagnostico_telemetria,
            'asset_map': _asset_map_context(equipamento, diagnostico_telemetria, divergencias_inventario),
            'telemetria_eventos': telemetria_eventos,
            'planos_conformidade': equipamento.planos_conformidade.exclude(
                status__in=[StatusPlanoConformidade.CONCLUIDO, StatusPlanoConformidade.RISCO_ACEITO]
            ).select_related('responsavel'),
            'movimentacao_form': MovimentacaoEquipamentoForm(),
            'documento_form': DocumentoEquipamentoForm(),
            'relacionamento_form': RelacionamentoEquipamentoForm(origem=equipamento),
            'tem_certificado_limpeza_dados': _tem_certificado_limpeza_dados(equipamento),
            'pode_gerenciar': pode_acessar_operacao(request.user),
        },
    )


@login_required
def passaporte_equipamento(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(
        Equipamento.objects.select_related('responsavel', 'criado_por', 'last_telemetria_agente'),
        id_patrimonio=id_patrimonio,
    )
    if not equipamento.versoes_passaporte.exists():
        issue_passport_version(
            equipamento,
            user=request.user,
            reason=MotivoVersaoPassaporte.PRIMEIRA_EMISSAO,
            summary='Primeira emissão do passaporte digital.',
        )

    payload_atual = build_asset_passport_payload(equipamento)
    integridade = verify_passport_chain(equipamento, current_payload=payload_atual)
    evidencias = payload_atual['evidencias']
    return render(
        request,
        'equipamentos/passaporte.html',
        {
            'equipamento': equipamento,
            'integridade': integridade,
            'completude': passport_completeness(equipamento),
            'linha_do_tempo': build_passport_timeline(equipamento),
            'versoes': equipamento.versoes_passaporte.select_related('emitido_por').order_by('-versao'),
            'diagnostico_telemetria': build_telemetry_health(
                equipamento,
                divergence_count=equipamento.divergencias_inventario.filter(ativa=True).count(),
            ),
            'documentos_total': len(evidencias['documentos']),
            'movimentacoes_total': len(evidencias['movimentacoes']),
            'inventarios_total': len(evidencias['inventarios']),
            'termos_total': sum(1 for entrega in evidencias['entregas_e_termos'] if entrega['termo']),
            'pode_gerenciar': pode_acessar_operacao(request.user),
        },
    )


@login_required
@require_POST
def emitir_versao_passaporte(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(Equipamento, id_patrimonio=id_patrimonio)
    versao, criada = issue_passport_version(
        equipamento,
        user=request.user,
        reason=MotivoVersaoPassaporte.MANUAL,
        summary='Registro manual do estado atual.',
    )
    if criada:
        messages.success(request, f'Versão {versao.versao} registrada no passaporte digital.')
    else:
        messages.info(request, 'O passaporte ja representa o estado atual do equipamento.')
    return redirect('passaporte_equipamento', id_patrimonio=equipamento.id_patrimonio)


@login_required
@require_GET
def exportar_passaporte_json(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(
        Equipamento.objects.select_related('responsavel', 'criado_por', 'last_telemetria_agente'),
        id_patrimonio=id_patrimonio,
    )
    if not equipamento.versoes_passaporte.exists():
        issue_passport_version(
            equipamento,
            user=request.user,
            reason=MotivoVersaoPassaporte.PRIMEIRA_EMISSAO,
            summary='Primeira emissão do passaporte digital.',
        )
    payload_atual = build_asset_passport_payload(equipamento)
    integridade = verify_passport_chain(equipamento, current_payload=payload_atual)
    ultima_versao = integridade['ultima_versao']
    response = JsonResponse(
        {
            'passaporte': {
                'patrimonio': equipamento.id_patrimonio,
                'cadeia_valida': integridade['valida'],
                'dados_atualizados': integridade['dados_atualizados'],
                'total_versoes': integridade['total_versoes'],
                'ultima_versao': ultima_versao.versao if ultima_versao else None,
                'hash_registro': ultima_versao.hash_registro if ultima_versao else '',
                'hash_estado_atual': integridade['hash_atual'],
            },
            'dados': payload_atual,
        },
        json_dumps_params={'ensure_ascii': False, 'indent': 2},
    )
    response['Content-Disposition'] = f'attachment; filename="passaporte-{equipamento.id_patrimonio}.json"'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
def criar_equipamento(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    form = EquipamentoForm(request.POST or None, request.FILES or None)
    if form.is_valid():
        equipamento = form.save(commit=False)
        equipamento.criado_por = request.user
        equipamento.save()
        sync_lifecycle_for_equipment(equipamento)
        issue_passport_version(
            equipamento,
            user=request.user,
            reason=MotivoVersaoPassaporte.CADASTRO,
            summary='Cadastro inicial do equipamento.',
        )
        messages.success(request, 'Equipamento criado com sucesso.')
        return redirect('detalhe_equipamento', id_patrimonio=equipamento.id_patrimonio)
    return render(request, 'equipamentos/form.html', {'form': form, 'title': 'Novo equipamento'})


@login_required
def editar_equipamento(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(Equipamento, id_patrimonio=id_patrimonio)
    form = EquipamentoForm(request.POST or None, request.FILES or None, instance=equipamento)
    if form.is_valid():
        form.save()
        sync_lifecycle_for_equipment(equipamento)
        issue_passport_version(
            equipamento,
            user=request.user,
            reason=MotivoVersaoPassaporte.CADASTRO,
            summary='Dados cadastrais atualizados.',
        )
        messages.success(request, 'Equipamento atualizado.')
        return redirect('detalhe_equipamento', id_patrimonio=equipamento.id_patrimonio)
    return render(request, 'equipamentos/form.html', {'form': form, 'title': 'Editar equipamento', 'obj': equipamento})


@login_required
def adicionar_documento_equipamento(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(Equipamento, id_patrimonio=id_patrimonio)
    if request.method != 'POST':
        return redirect('detalhe_equipamento', id_patrimonio=equipamento.id_patrimonio)

    form = DocumentoEquipamentoForm(request.POST, request.FILES)
    if form.is_valid():
        documento = form.save(commit=False)
        documento.equipamento = equipamento
        documento.enviado_por = request.user
        metadata = _metadata_arquivo_documento(form.cleaned_data['arquivo'])
        for field, value in metadata.items():
            setattr(documento, field, value)
        documento.save()
        issue_passport_version(
            equipamento,
            user=request.user,
            reason=MotivoVersaoPassaporte.DOCUMENTO,
            summary=f'Documento anexado: {documento.get_tipo_display()}.',
        )
        messages.success(request, 'Documento anexado ao historico imutavel do equipamento.')
    else:
        messages.error(request, 'Nao foi possivel anexar o documento. Confira os campos.')
    return redirect('detalhe_equipamento', id_patrimonio=equipamento.id_patrimonio)


@login_required
@require_POST
def adicionar_relacionamento_equipamento(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(Equipamento, id_patrimonio=id_patrimonio)
    form = RelacionamentoEquipamentoForm(request.POST, origem=equipamento)
    if form.is_valid():
        relacionamento = form.save(commit=False)
        relacionamento.origem = equipamento
        relacionamento.criado_por = request.user
        relacionamento.save()
        messages.success(request, 'Relacionamento adicionado ao mapa do ativo.')
    else:
        erro = ' '.join(str(error) for field_errors in form.errors.values() for error in field_errors)
        messages.error(request, erro or 'Nao foi possivel adicionar o relacionamento.')
    return redirect('detalhe_equipamento', id_patrimonio=equipamento.id_patrimonio)


@login_required
@require_POST
def encerrar_relacionamento_equipamento(request, id_patrimonio, pk):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(Equipamento, id_patrimonio=id_patrimonio)
    relacionamento = get_object_or_404(
        RelacionamentoEquipamento,
        Q(origem=equipamento) | Q(destino=equipamento),
        pk=pk,
        ativo=True,
    )
    motivo = (request.POST.get('motivo') or 'Encerrado pelo mapa do ativo.').strip()
    relacionamento.encerrar(usuario=request.user, motivo=motivo)
    messages.success(request, 'Relacionamento encerrado e historico preservado.')
    return redirect('detalhe_equipamento', id_patrimonio=equipamento.id_patrimonio)


@login_required
@transaction.atomic
def registrar_movimentacao(request, id_patrimonio):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(Equipamento, id_patrimonio=id_patrimonio)
    form = MovimentacaoEquipamentoForm(request.POST or None)
    if form.is_valid() and form.cleaned_data.get('tipo') in {'descarte', 'transferencia'} and not _tem_certificado_limpeza_dados(equipamento):
        form.add_error(
            'tipo',
            'Anexe um certificado de limpeza dos dados antes de registrar descarte ou transferencia.',
        )
    if form.is_valid():
        movimentacao = form.save(commit=False)
        movimentacao.equipamento = equipamento
        movimentacao.usuario_anterior = equipamento.responsavel
        movimentacao.realizado_por = request.user
        movimentacao.save()
        aplicar_movimentacao_equipamento(equipamento, movimentacao)
        sync_lifecycle_for_equipment(equipamento)
        messages.success(request, 'Movimentação registrada.')
        return redirect('detalhe_equipamento', id_patrimonio=equipamento.id_patrimonio)

    divergencias_inventario = list(equipamento.divergencias_inventario.filter(ativa=True))
    diagnostico_telemetria = build_telemetry_health(
        equipamento,
        divergence_count=len(divergencias_inventario),
    )

    return render(
        request,
        'equipamentos/detalhe.html',
        {
            'equipamento': equipamento,
            'movimentacoes': equipamento.movimentacoes.select_related(
                'usuario_anterior',
                'usuario_novo',
                'realizado_por',
                'chamado',
            ).order_by('-created_at'),
            'movimentacao_form': form,
            'documento_form': DocumentoEquipamentoForm(),
            'relacionamento_form': RelacionamentoEquipamentoForm(origem=equipamento),
            'documentos': equipamento.documentos.select_related('enviado_por').order_by('-created_at'),
            'alertas_ciclo_vida': equipamento.alertas_ciclo_vida.filter(ativo=True),
            'divergencias_inventario': divergencias_inventario,
            'diagnostico_telemetria': diagnostico_telemetria,
            'asset_map': _asset_map_context(equipamento, diagnostico_telemetria, divergencias_inventario),
            'telemetria_eventos': [],
            'tem_certificado_limpeza_dados': _tem_certificado_limpeza_dados(equipamento),
            'pode_gerenciar': pode_acessar_operacao(request.user),
        },
    )


@login_required
def lifecycle_dashboard(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    if request.method == 'POST' and request.POST.get('action') == 'refresh_alerts':
        result = sync_lifecycle_alerts()
        messages.success(
            request,
            (
                f"Ciclo de vida atualizado: {result['processed']} ativo(s) analisado(s), "
                f"{result['activated']} alerta(s) aberto(s) e {result['resolved']} resolvido(s)."
            ),
        )
        return redirect('lifecycle_dashboard')

    active_alerts = AlertaCicloVida.objects.filter(ativo=True)
    alert_prefetch = Prefetch(
        'alertas_ciclo_vida',
        queryset=active_alerts.order_by('severidade', 'tipo'),
        to_attr='alertas_ciclo_vida_ativos',
    )
    assets = lifecycle_assets_queryset(
        Equipamento.objects.filter(alertas_ciclo_vida__ativo=True)
        .select_related('responsavel')
        .prefetch_related(alert_prefetch)
        .distinct()
    ).order_by('score_saude', 'id_patrimonio')
    query = request.GET.get('q', '').strip()
    if query:
        assets = assets.filter(
            Q(id_patrimonio__icontains=query)
            | Q(marca__icontains=query)
            | Q(modelo__icontains=query)
            | Q(responsavel__first_name__icontains=query)
            | Q(responsavel__last_name__icontains=query)
        )

    paginator = Paginator(assets, 15)
    page = paginator.get_page(request.GET.get('page'))
    total_maintenance_cost = (
        MovimentacaoEquipamento.objects.aggregate(total=Sum('custo_manutencao'))['total'] or 0
    )
    data_incomplete = Equipamento.objects.exclude(status='descartado').filter(
        Q(data_aquisicao__isnull=True)
        | Q(valor_aquisicao__isnull=True)
        | Q(fornecedor='')
        | Q(garantia_ate__isnull=True)
    ).count()
    context = {
        'page_obj': page,
        'q': query,
        'active_alert_count': active_alerts.count(),
        'critical_alert_count': active_alerts.filter(severidade='critical').count(),
        'warranty_alert_count': active_alerts.filter(tipo=TipoAlertaCicloVida.GARANTIA).count(),
        'replacement_alert_count': active_alerts.filter(tipo=TipoAlertaCicloVida.SUBSTITUICAO).count(),
        'inventory_divergence_count': DivergenciaInventario.objects.filter(ativa=True).count(),
        'data_incomplete_count': data_incomplete,
        'total_maintenance_cost': total_maintenance_cost,
        'recent_maintenance': MovimentacaoEquipamento.objects.filter(custo_manutencao__isnull=False)
        .select_related('equipamento', 'realizado_por')
        .order_by('-created_at')[:10],
    }
    return render(request, 'equipamentos/lifecycle.html', context)


@login_required
def central_conformidade(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    query = request.GET.get('q', '').strip()
    category = request.GET.get('categoria', 'critical').strip()
    status = request.GET.get('status', '').strip()
    page, category = compliance_findings_page(
        category=category,
        query=query,
        status=status,
        page_number=request.GET.get('page'),
    )
    query_params = request.GET.copy()
    query_params.pop('page', None)
    return render(
        request,
        'equipamentos/conformidade.html',
        {
            'page_obj': page,
            'resumo': compliance_summary(),
            'categorias': COMPLIANCE_CATEGORIES,
            'categoria_atual': category,
            'q': query,
            'status': status,
            'status_choices': StatusPlanoConformidade.choices,
            'query_string': query_params.urlencode(),
        },
    )


@login_required
def plano_acao_conformidade(request, id_patrimonio, origem, controle):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    equipamento = get_object_or_404(
        Equipamento.objects.select_related('responsavel'),
        id_patrimonio=id_patrimonio,
    )
    plano = (
        PlanoAcaoConformidade.objects.filter(
            equipamento=equipamento,
            origem=origem,
            controle=controle,
        )
        .select_related('responsavel', 'criado_por', 'atualizado_por')
        .first()
    )
    achado = compliance_finding_for(equipamento, origem, controle)
    if achado is None and plano is None:
        raise Http404('Achado de conformidade não encontrado.')
    if achado is None:
        achado = {
            'equipamento': equipamento,
            'origem': plano.origem,
            'origem_label': plano.get_origem_display(),
            'controle': plano.controle,
            'titulo': plano.titulo,
            'descricao': plano.acao,
            'severidade': plano.severidade,
            'detectado_em': plano.detectado_em,
            'ativo': False,
        }

    initial = {}
    if plano is None:
        initial = {
            'status': StatusPlanoConformidade.ABERTO,
            'responsavel': request.user,
            'prazo': timezone.localdate() + timedelta(days=14),
        }
    form = PlanoAcaoConformidadeForm(request.POST or None, instance=plano, initial=initial)
    if form.is_valid():
        novo_plano = plano is None
        plano = form.save(commit=False)
        plano.equipamento = equipamento
        plano.origem = origem
        plano.controle = controle
        plano.titulo = achado['titulo']
        plano.severidade = achado['severidade']
        plano.detectado_em = achado['detectado_em'] or timezone.now()
        if novo_plano:
            plano.criado_por = request.user
        plano.atualizado_por = request.user
        if plano.status in {StatusPlanoConformidade.CONCLUIDO, StatusPlanoConformidade.RISCO_ACEITO}:
            plano.concluido_em = plano.concluido_em or timezone.now()
        else:
            plano.concluido_em = None
        plano.save()
        issue_passport_version(
            equipamento,
            user=request.user,
            reason=MotivoVersaoPassaporte.CONFORMIDADE,
            summary=f'Plano de conformidade atualizado: {plano.titulo}.',
        )
        messages.success(request, 'Plano de ação de conformidade salvo.')
        return redirect(f"{reverse('central_conformidade')}?categoria=plans")

    return render(
        request,
        'equipamentos/plano_conformidade_form.html',
        {
            'equipamento': equipamento,
            'achado': achado,
            'plano': plano,
            'form': form,
        },
    )


@require_http_methods(['GET', 'POST'])
@login_required
def obter_campos_especificacoes(request):
    """Retorna os campos específicos para um tipo de equipamento"""
    tipo = request.GET.get('tipo') or request.POST.get('tipo')

    if not tipo:
        return JsonResponse({'erro': 'Tipo de equipamento não informado'}, status=400)

    especificacoes = ESPECIFICACOES_POR_TIPO.get(tipo, [])

    return JsonResponse({
        'tipo': tipo,
        'especificacoes': especificacoes,
    })
