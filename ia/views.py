from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .monitoring import recalcular_scores
from .recommendations import build_operational_copilot


def _exigir_operacional(request):
    if not request.user.is_operacional:
        return redirect('chamados')
    return None


def _processar_recalculo(request):
    if request.GET.get('recalcular'):
        atualizados = recalcular_scores()
        messages.success(request, f'{atualizados} equipamentos recalculados.')


@login_required
def copilot_view(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    _processar_recalculo(request)
    contexto = build_operational_copilot(request.user)
    return render(request, 'ia/index.html', contexto)


@login_required
def monitoring_view(request):
    redirecionamento = _exigir_operacional(request)
    if redirecionamento:
        return redirecionamento

    _processar_recalculo(request)
    return redirect('asset_health')
