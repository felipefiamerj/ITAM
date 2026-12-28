(function () {
  const formatter = new Intl.NumberFormat('pt-BR');
  const defaultFilters = {
    period: '180',
    site: '',
    sector: '',
    asset_type: '',
    asset_status: '',
    ticket_status: '',
    ticket_priority: '',
    sla: '',
    month: '',
  };
  const dimensionLabels = {
    asset_status: 'Status do ativo',
    ticket_priority: 'Prioridade',
    asset_type: 'Tipo de equipamento',
    site: 'Site',
    sla: 'SLA',
    sector: 'Setor',
    month: 'Mes',
  };

  function readJsonScript(id) {
    const element = document.getElementById(id);
    if (!element) {
      return null;
    }
    try {
      return JSON.parse(element.textContent);
    } catch (error) {
      console.warn(`Falha ao ler ${id}.`, error);
      return null;
    }
  }

  function formatNumber(value) {
    return formatter.format(Number(value || 0));
  }

  function initDashboardIntelligence() {
    const form = document.getElementById('dashboard-filter-form');
    const initialPayload = readJsonScript('dashboard-initial-data');
    if (!form || !initialPayload) {
      return;
    }

    const dataUrl = form.dataset.dataUrl;
    const saveUrl = form.dataset.saveUrl;
    const csrfToken = form.querySelector('[name="csrfmiddlewaretoken"]')?.value || '';
    const resetButton = document.getElementById('dashboard-filter-reset');
    const saveButton = document.getElementById('dashboard-save-view');
    const filterState = document.getElementById('dashboard-filter-state');
    const updatedState = document.getElementById('dashboard-filter-updated');
    const selectionBar = document.getElementById('dashboard-selection-bar');
    const selectionTitle = document.getElementById('dashboard-selection-title');
    const selectionText = document.getElementById('dashboard-selection-text');
    const selectionAssets = document.getElementById('dashboard-selection-assets');
    const selectionTickets = document.getElementById('dashboard-selection-tickets');
    const selectionClear = document.getElementById('dashboard-selection-clear');
    const insightView = document.querySelector('.dashboard-insight-view');
    const insightIcon = document.getElementById('dashboard-insight-icon');
    const insightTitle = document.getElementById('dashboard-insight-title');
    const insightText = document.getElementById('dashboard-insight-text');
    const insightMetric = document.getElementById('dashboard-insight-metric');
    const insightPosition = document.getElementById('dashboard-insight-position');
    const insightLink = document.getElementById('dashboard-insight-link');
    const insightPrevious = document.getElementById('dashboard-insight-prev');
    const insightNext = document.getElementById('dashboard-insight-next');

    const state = {
      payload: initialPayload,
      filters: { ...defaultFilters, ...(initialPayload.filters || {}) },
      selection: null,
      insights: initialPayload.insights || [],
      insightIndex: 0,
      requestController: null,
      filterTimer: null,
    };

    function setFilterStatus(message, icon = 'fa-chart-simple', loading = false) {
      if (!filterState) {
        return;
      }
      filterState.classList.toggle('is-loading', loading);
      filterState.innerHTML = `<i class="fa-solid ${icon}" aria-hidden="true"></i>${message}`;
    }

    function filtersFromForm() {
      const filters = { ...state.filters };
      new FormData(form).forEach((value, key) => {
        if (key !== 'csrfmiddlewaretoken') {
          filters[key] = String(value || '');
        }
      });
      return filters;
    }

    function syncForm(filters) {
      form.querySelectorAll('select[name]').forEach((select) => {
        const value = filters[select.name] || '';
        if ([...select.options].some((option) => option.value === value)) {
          select.value = value;
        }
      });
    }

    function filterQuery(filters) {
      const params = new URLSearchParams();
      Object.entries(filters).forEach(([key, value]) => {
        if (value || key === 'period') {
          params.set(key, value);
        }
      });
      return params;
    }

    function activeFilterCount(filters) {
      return Object.entries(filters).filter(([key, value]) => value && !(key === 'period' && value === '180')).length;
    }

    function updateBrowserUrl(filters) {
      const query = filterQuery(filters);
      window.history.replaceState({}, '', `${window.location.pathname}?${query.toString()}`);
    }

    function updateMetrics(metrics) {
      Object.entries(metrics || {}).forEach(([key, metric]) => {
        document.querySelectorAll(`[data-dashboard-metric="${key}"]`).forEach((element) => {
          element.textContent = formatNumber(metric.value);
        });
        document.querySelectorAll(`[data-dashboard-card-total="${key}"]`).forEach((element) => {
          element.textContent = key === 'sla_risk' ? `${formatNumber(metric.value)} em risco` : formatNumber(metric.value);
        });
        document.querySelectorAll(`[data-dashboard-metric-change="${key}"]`).forEach((element) => {
          element.classList.remove('is-up', 'is-down');
          element.title = metric.detail || '';
          if (metric.change === null || typeof metric.change === 'undefined') {
            element.textContent = 'Base';
          } else if (metric.change > 0) {
            element.classList.add('is-up');
            element.textContent = `+${metric.change}%`;
          } else if (metric.change < 0) {
            element.classList.add('is-down');
            element.textContent = `${metric.change}%`;
          } else {
            element.textContent = '0%';
          }
        });
      });
    }

    function updateForecasts(forecasts) {
      document.querySelectorAll('[data-dashboard-forecast]').forEach((element) => {
        element.textContent = formatNumber(forecasts?.[element.dataset.dashboardForecast] || 0);
      });
    }

    function renderInsight() {
      const insight = state.insights[state.insightIndex];
      if (!insight || !insightView) {
        return;
      }
      insightView.dataset.insightTone = insight.tone || 'info';
      if (insightIcon) {
        insightIcon.innerHTML = `<i class="fa-solid ${insight.icon || 'fa-chart-line'}" aria-hidden="true"></i>`;
      }
      insightTitle.textContent = insight.title || 'Leitura inteligente';
      insightText.textContent = insight.text || '';
      insightMetric.textContent = insight.metric || '';
      insightPosition.textContent = `${state.insightIndex + 1} de ${state.insights.length}`;
      insightPrevious.disabled = state.insights.length <= 1;
      insightNext.disabled = state.insights.length <= 1;
      if (insight.url) {
        insightLink.href = insight.url;
        insightLink.hidden = false;
      } else {
        insightLink.hidden = true;
      }
    }

    function updateInsights(insights) {
      state.insights = Array.isArray(insights) ? insights : [];
      state.insightIndex = 0;
      renderInsight();
    }

    function updateSelectionLinks(payload) {
      if (!state.selection || !selectionBar) {
        selectionBar.hidden = true;
        return;
      }
      const { entity, label, value, datasetLabel, dimension } = state.selection;
      selectionBar.hidden = false;
      selectionTitle.textContent = `${dimensionLabels[dimension] || 'Recorte'}: ${label}`;
      selectionText.textContent = `${datasetLabel ? `${datasetLabel} - ` : ''}${formatNumber(value)} registro(s) no ponto selecionado.`;
      selectionAssets.href = payload.links?.assets || selectionAssets.href;
      selectionTickets.href = payload.links?.tickets || selectionTickets.href;
      selectionAssets.hidden = entity === 'tickets';
      selectionTickets.hidden = entity === 'assets';
    }

    function applyPayload(payload, renderCharts = true) {
      state.payload = payload;
      state.filters = { ...defaultFilters, ...(payload.filters || {}) };
      syncForm(state.filters);
      updateMetrics(payload.metrics);
      updateForecasts(payload.forecasts || {});
      updateInsights(payload.insights || []);
      updateSelectionLinks(payload);
      if (renderCharts && window.ITAMDashboardCharts) {
        window.ITAMDashboardCharts.render(payload.charts);
      }
      const generatedAt = payload.generated_at ? new Date(payload.generated_at) : new Date();
      if (updatedState) {
        updatedState.textContent = `Atualizado ${generatedAt.toLocaleTimeString('pt-BR', {
          hour: '2-digit',
          minute: '2-digit',
        })}`;
      }
      const filterCount = activeFilterCount(state.filters);
      setFilterStatus(
        filterCount ? `${filterCount} filtro(s) ativo(s)` : 'Visao geral',
        filterCount ? 'fa-filter' : 'fa-chart-simple'
      );
    }

    async function requestDashboard(filters, options = {}) {
      if (state.requestController) {
        state.requestController.abort();
      }
      state.requestController = new AbortController();
      setFilterStatus('Atualizando analise', 'fa-spinner', true);
      form.setAttribute('aria-busy', 'true');
      try {
        const response = await fetch(`${dataUrl}?${filterQuery(filters).toString()}`, {
          headers: { Accept: 'application/json' },
          signal: state.requestController.signal,
        });
        if (!response.ok) {
          throw new Error('Nao foi possivel atualizar o dashboard.');
        }
        const payload = await response.json();
        applyPayload(payload);
        if (!options.silent) {
          updateBrowserUrl(payload.filters);
        }
      } catch (error) {
        if (error.name !== 'AbortError') {
          setFilterStatus(error.message, 'fa-triangle-exclamation');
        }
      } finally {
        form.removeAttribute('aria-busy');
      }
    }

    function scheduleFilterUpdate() {
      window.clearTimeout(state.filterTimer);
      state.filterTimer = window.setTimeout(() => {
        requestDashboard(filtersFromForm());
      }, 180);
    }

    async function savePreference() {
      const originalHtml = saveButton.innerHTML;
      saveButton.disabled = true;
      saveButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i><span>Salvando</span>';
      try {
        const response = await fetch(saveUrl, {
          method: 'POST',
          headers: {
            Accept: 'application/json',
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken,
          },
          body: JSON.stringify({ filters: state.filters }),
        });
        if (!response.ok) {
          throw new Error('Nao foi possivel salvar a visao.');
        }
        setFilterStatus('Visao preferida salva', 'fa-bookmark');
      } catch (error) {
        setFilterStatus(error.message, 'fa-triangle-exclamation');
      } finally {
        saveButton.disabled = false;
        saveButton.innerHTML = originalHtml;
      }
    }

    form.addEventListener('submit', (event) => {
      event.preventDefault();
      scheduleFilterUpdate();
    });
    form.querySelectorAll('select[name]').forEach((select) => {
      select.addEventListener('change', scheduleFilterUpdate);
    });
    resetButton.addEventListener('click', () => {
      state.selection = null;
      selectionBar.hidden = true;
      state.filters = { ...defaultFilters };
      syncForm(state.filters);
      requestDashboard(state.filters);
    });
    saveButton.addEventListener('click', savePreference);
    selectionClear.addEventListener('click', () => {
      if (state.selection?.dimension) {
        state.filters[state.selection.dimension] = '';
      }
      state.selection = null;
      selectionBar.hidden = true;
      requestDashboard(state.filters);
    });
    insightPrevious.addEventListener('click', () => {
      state.insightIndex = (state.insightIndex - 1 + state.insights.length) % state.insights.length;
      renderInsight();
    });
    insightNext.addEventListener('click', () => {
      state.insightIndex = (state.insightIndex + 1) % state.insights.length;
      renderInsight();
    });
    window.addEventListener('itam:dashboard-point-select', (event) => {
      const detail = event.detail || {};
      if (!detail.dimension || typeof detail.key === 'undefined') {
        return;
      }
      const selectedAgain = state.filters[detail.dimension] === String(detail.key);
      state.filters[detail.dimension] = selectedAgain ? '' : String(detail.key);
      state.selection = selectedAgain ? null : detail;
      requestDashboard(state.filters);
    });

    applyPayload(initialPayload, false);
    window.setInterval(() => {
      if (!document.hidden) {
        requestDashboard(state.filters, { silent: true });
      }
    }, 300000);
  }

  document.addEventListener('DOMContentLoaded', initDashboardIntelligence);
})();
