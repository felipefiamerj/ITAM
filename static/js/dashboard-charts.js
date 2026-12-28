(function () {
  const numberFormatter = new Intl.NumberFormat('pt-BR');
  const defaultPalette = [
    '#134a8b',
    '#2563eb',
    '#0d7ba7',
    '#0f8b8d',
    '#21a179',
    '#f5b700',
    '#d97706',
    '#f97316',
    '#ef4444',
    '#8b5cf6',
    '#64748b',
    '#38bdf8',
  ];
  const chartInstances = new Map();

  function escapeHtml(value) {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatNumber(value) {
    return numberFormatter.format(Number(value || 0));
  }

  function readJsonScript(scriptId) {
    const element = document.getElementById(scriptId);
    if (!element) {
      return null;
    }

    try {
      return JSON.parse(element.textContent);
    } catch (error) {
      console.warn(`Falha ao ler ${scriptId}.`, error);
      return null;
    }
  }

  function toSeries(payload) {
    if (!payload || !Array.isArray(payload.labels) || !Array.isArray(payload.values)) {
      return [];
    }

    return payload.labels.map((label, index) => ({
      label,
      value: Number(payload.values[index] || 0),
      key: Array.isArray(payload.keys) ? payload.keys[index] : label,
    }));
  }

  function cycleColors(count, palette = defaultPalette) {
    return Array.from({ length: count }, (_, index) => palette[index % palette.length]);
  }

  function destroyChart(canvasId) {
    const chart = chartInstances.get(canvasId);
    if (chart) {
      chart.destroy();
      chartInstances.delete(canvasId);
    }
  }

  function prepareCanvas(canvasId, wrapId) {
    const wrap = document.getElementById(wrapId);
    if (!wrap) {
      return { canvas: null, wrap: null };
    }
    let canvas = document.getElementById(canvasId);
    if (!canvas) {
      wrap.innerHTML = `<canvas id="${escapeHtml(canvasId)}" role="img"></canvas>`;
      canvas = document.getElementById(canvasId);
    }
    return { canvas, wrap };
  }

  function installChart(canvasId, context, config) {
    destroyChart(canvasId);
    const chart = new Chart(context, config);
    chartInstances.set(canvasId, chart);
    return chart;
  }

  function emitPointSelection(interaction, item, datasetLabel = '') {
    if (!interaction || !item) {
      return;
    }
    window.dispatchEvent(
      new CustomEvent('itam:dashboard-point-select', {
        detail: {
          dimension: interaction.dimension,
          entity: interaction.entity,
          key: item.key,
          label: item.label,
          value: item.value,
          datasetLabel,
        },
      })
    );
  }

  function chartClickHandler(interaction, series) {
    if (!interaction) {
      return undefined;
    }
    return (_event, elements) => {
      if (!elements.length) {
        return;
      }
      emitPointSelection(interaction, series[elements[0].index]);
    };
  }

  function percentageLabel(value, values) {
    const total = values.reduce((sum, item) => sum + Number(item || 0), 0);
    const percentage = total ? (Number(value || 0) / total) * 100 : 0;
    return `${formatNumber(value)} (${percentage.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%)`;
  }

  function tooltipChange(current, previous) {
    if (!previous) {
      return current ? 'novo no periodo' : '';
    }
    const change = Math.round(((current - previous) / previous) * 100);
    if (!change) {
      return 'estavel';
    }
    return `${change > 0 ? '+' : ''}${change}% vs mes anterior`;
  }

  function renderEmptyState(wrap, icon, title, body, canvasId = '') {
    if (!wrap) {
      return;
    }

    if (canvasId) {
      destroyChart(canvasId);
    }

    wrap.innerHTML = `
      <div class="dashboard-chart-empty">
        <i class="fa-solid ${escapeHtml(icon)}" aria-hidden="true"></i>
        <strong>${escapeHtml(title)}</strong>
        <span>${escapeHtml(body)}</span>
      </div>
    `;
  }

  function renderDoughnutChart(
    canvasId,
    wrapId,
    series,
    colors,
    emptyTitle,
    emptyBody,
    centerLabel = '',
    interaction = null
  ) {
    const { canvas, wrap } = prepareCanvas(canvasId, wrapId);
    if (!canvas || !wrap) {
      return;
    }

    if (!series.length || series.every((item) => item.value === 0)) {
      renderEmptyState(wrap, 'fa-chart-pie', emptyTitle, emptyBody, canvasId);
      return;
    }

    const centerPlugins = [];
    if (centerLabel) {
      const total = series.reduce((sum, item) => sum + item.value, 0);
      centerPlugins.push({
        id: `center-label-${canvasId}`,
        afterDraw(chart) {
          const firstArc = chart.getDatasetMeta(0).data[0];
          if (!firstArc) {
            return;
          }

          const { ctx } = chart;
          ctx.save();
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillStyle = '#102033';
          ctx.font = '800 20px "Sora", "Inter", sans-serif';
          ctx.fillText(formatNumber(total), firstArc.x, firstArc.y - 5);
          ctx.fillStyle = '#607084';
          ctx.font = '700 9px "Inter", sans-serif';
          ctx.fillText(centerLabel, firstArc.x, firstArc.y + 13);
          ctx.restore();
        },
      });
    }

    installChart(canvasId, canvas.getContext('2d'), {
      type: 'doughnut',
      data: {
        labels: series.map((item) => item.label),
        datasets: [
          {
            data: series.map((item) => item.value),
            backgroundColor: cycleColors(series.length, colors),
            borderColor: '#ffffff',
            borderWidth: 2,
            hoverOffset: 8,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '68%',
        animation: {
          duration: 900,
          easing: 'easeOutQuart',
        },
        onClick: chartClickHandler(interaction, series),
        onHover(event, elements) {
          if (event.native && event.native.target) {
            event.native.target.style.cursor = elements.length && interaction ? 'pointer' : 'default';
          }
        },
        plugins: {
          legend: {
            position: 'bottom',
            labels: {
              usePointStyle: true,
              pointStyle: 'circle',
              padding: 9,
              boxWidth: 7,
              boxHeight: 7,
              font: {
                size: 10,
              },
            },
          },
          tooltip: {
            callbacks: {
              label(context) {
                return `${context.label}: ${percentageLabel(context.raw, series.map((item) => item.value))}`;
              },
            },
          },
        },
      },
      plugins: centerPlugins,
    });
  }

  function renderHorizontalBarChart(canvasId, wrapId, series, colors, emptyTitle, emptyBody, interaction = null) {
    const { canvas, wrap } = prepareCanvas(canvasId, wrapId);
    if (!canvas || !wrap) {
      return;
    }

    if (!series.length || series.every((item) => item.value === 0)) {
      renderEmptyState(wrap, 'fa-chart-column', emptyTitle, emptyBody, canvasId);
      return;
    }

    installChart(canvasId, canvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels: series.map((item) => item.label),
        datasets: [
          {
            data: series.map((item) => item.value),
            backgroundColor: cycleColors(series.length, colors),
            borderRadius: 12,
            borderSkipped: false,
            maxBarThickness: 24,
          },
        ],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        animation: {
          duration: 900,
          easing: 'easeOutQuart',
        },
        onClick: chartClickHandler(interaction, series),
        onHover(event, elements) {
          if (event.native && event.native.target) {
            event.native.target.style.cursor = elements.length && interaction ? 'pointer' : 'default';
          }
        },
        plugins: {
          legend: {
            display: false,
          },
          tooltip: {
            callbacks: {
              label(context) {
                return ` ${percentageLabel(context.raw, series.map((item) => item.value))}`;
              },
            },
          },
        },
        scales: {
          x: {
            beginAtZero: true,
            grid: {
              color: 'rgba(16, 32, 51, 0.08)',
            },
            ticks: {
              precision: 0,
              callback(value) {
                return formatNumber(value);
              },
            },
          },
          y: {
            grid: {
              display: false,
            },
            ticks: {
              font: {
                size: 10,
              },
            },
          },
        },
      },
    });
  }

  function renderVerticalBarChart(canvasId, wrapId, series, colors, emptyTitle, emptyBody, interaction = null) {
    const { canvas, wrap } = prepareCanvas(canvasId, wrapId);
    if (!canvas || !wrap) {
      return;
    }

    if (!series.length || series.every((item) => item.value === 0)) {
      renderEmptyState(wrap, 'fa-chart-column', emptyTitle, emptyBody, canvasId);
      return;
    }

    installChart(canvasId, canvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels: series.map((item) => item.label),
        datasets: [
          {
            data: series.map((item) => item.value),
            backgroundColor: cycleColors(series.length, colors),
            borderRadius: 10,
            borderSkipped: false,
            maxBarThickness: 34,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        onClick: chartClickHandler(interaction, series),
        onHover(event, elements) {
          if (event.native && event.native.target) {
            event.native.target.style.cursor = elements.length && interaction ? 'pointer' : 'default';
          }
        },
        plugins: {
          legend: {
            display: false,
          },
          tooltip: {
            callbacks: {
              label(context) {
                return ` ${percentageLabel(context.raw, series.map((item) => item.value))}`;
              },
            },
          },
        },
        scales: {
          x: {
            grid: {
              display: false,
            },
            ticks: {
              font: {
                size: 10,
              },
            },
          },
          y: {
            beginAtZero: true,
            grid: {
              color: 'rgba(16, 32, 51, 0.08)',
            },
            ticks: {
              precision: 0,
              callback(value) {
                return formatNumber(value);
              },
            },
          },
        },
      },
    });
  }

  function renderAreaChart(canvasId, wrapId, series, color, emptyTitle, emptyBody) {
    const { canvas, wrap } = prepareCanvas(canvasId, wrapId);
    if (!canvas || !wrap) {
      return;
    }

    if (!series.length || series.every((item) => item.value === 0)) {
      renderEmptyState(wrap, 'fa-chart-area', emptyTitle, emptyBody, canvasId);
      return;
    }

    const gradient = canvas.getContext('2d').createLinearGradient(0, 0, 0, 260);
    gradient.addColorStop(0, `${color}55`);
    gradient.addColorStop(1, `${color}08`);

    installChart(canvasId, canvas.getContext('2d'), {
      type: 'line',
      data: {
        labels: series.map((item) => item.label),
        datasets: [
          {
            data: series.map((item) => item.value),
            borderColor: color,
            backgroundColor: gradient,
            borderWidth: 3,
            fill: true,
            pointRadius: 4,
            pointHoverRadius: 6,
            pointBackgroundColor: '#ffffff',
            pointBorderColor: color,
            pointBorderWidth: 2,
            tension: 0.35,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            display: false,
          },
          tooltip: {
            callbacks: {
              label(context) {
                return ` ${formatNumber(context.raw)}`;
              },
            },
          },
        },
        scales: {
          x: {
            grid: {
              display: false,
            },
          },
          y: {
            beginAtZero: true,
            grid: {
              color: 'rgba(16, 32, 51, 0.08)',
            },
            ticks: {
              precision: 0,
              callback(value) {
                return formatNumber(value);
              },
            },
          },
        },
      },
    });
  }

  function renderComparisonAreaChart(canvasId, wrapId, seriesGroups, emptyTitle, emptyBody, interaction = null) {
    const { canvas, wrap } = prepareCanvas(canvasId, wrapId);
    if (!canvas || !wrap) {
      return;
    }

    const groups = seriesGroups.filter((group) => Array.isArray(group.series) && group.series.length);
    if (!groups.length || groups.every((group) => group.series.every((item) => item.value === 0))) {
      renderEmptyState(wrap, 'fa-chart-area', emptyTitle, emptyBody, canvasId);
      return;
    }

    const context = canvas.getContext('2d');
    const labels = groups[0].series.map((item) => item.label);
    const datasets = groups.map((group) => {
      const gradient = context.createLinearGradient(0, 0, 0, 190);
      gradient.addColorStop(0, `${group.color}38`);
      gradient.addColorStop(1, `${group.color}05`);
      return {
        label: group.label,
        data: group.series.map((item) => item.value),
        borderColor: group.color,
        backgroundColor: gradient,
        borderWidth: 2.5,
        fill: true,
        pointRadius: 3,
        pointHoverRadius: 5,
        pointBackgroundColor: '#ffffff',
        pointBorderColor: group.color,
        pointBorderWidth: 2,
        tension: 0.35,
      };
    });

    installChart(canvasId, context, {
      type: 'line',
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: {
          mode: 'index',
          intersect: false,
        },
        onClick(_event, elements) {
          if (!interaction || !elements.length) {
            return;
          }
          const element = elements[0];
          const item = groups[element.datasetIndex].series[element.index];
          emitPointSelection(interaction, item, groups[element.datasetIndex].label);
        },
        onHover(event, elements) {
          if (event.native && event.native.target) {
            event.native.target.style.cursor = elements.length && interaction ? 'pointer' : 'default';
          }
        },
        plugins: {
          legend: {
            display: false,
          },
          tooltip: {
            callbacks: {
              label(context) {
                const previous = context.dataIndex > 0 ? Number(context.dataset.data[context.dataIndex - 1] || 0) : null;
                const change = previous === null ? null : tooltipChange(Number(context.raw || 0), previous);
                return ` ${context.dataset.label}: ${formatNumber(context.raw)}${change ? ` (${change})` : ''}`;
              },
            },
          },
        },
        scales: {
          x: {
            grid: {
              display: false,
            },
            ticks: {
              font: {
                size: 10,
              },
            },
          },
          y: {
            beginAtZero: true,
            grid: {
              color: 'rgba(16, 32, 51, 0.07)',
            },
            ticks: {
              precision: 0,
              font: {
                size: 10,
              },
              callback(value) {
                return formatNumber(value);
              },
            },
          },
        },
      },
    });
  }

  function renderDashboardCharts(dashboardData) {
    if (!dashboardData) {
      return;
    }

    const assetsByStatus = dashboardData.assets_by_status || dashboardData.equipamentos_por_status;
    const ticketsByPriority = dashboardData.tickets_by_priority || dashboardData.chamados_abertos_por_prioridade;
    const assetsByType = dashboardData.assets_by_type || dashboardData.equipamentos_por_tipo;
    const assetsBySite = dashboardData.assets_by_site || dashboardData.equipamentos_por_site;
    const ticketsBySla = dashboardData.tickets_by_sla || dashboardData.chamados_por_sla;
    const ticketsBySector = dashboardData.tickets_by_sector || dashboardData.chamados_por_setor;
    const ticketsByMonth = dashboardData.tickets_by_month || dashboardData.chamados_por_mes;
    const assetsByMonth = dashboardData.assets_by_month || dashboardData.equipamentos_por_mes;

    renderDoughnutChart(
      'dashboard-status-chart',
      'dashboard-status-chart-wrap',
      toSeries(assetsByStatus),
      ['#134a8b', '#21a179', '#f5b700', '#64748b', '#8b5cf6'],
      'Sem dados de inventario',
      'Ainda nao ha informacoes suficientes para este grafico.',
      'ativos',
      { dimension: 'asset_status', entity: 'assets' }
    );
    renderHorizontalBarChart(
      'dashboard-priority-chart',
      'dashboard-priority-chart-wrap',
      toSeries(ticketsByPriority),
      ['#21a179', '#f5b700', '#f97316', '#ef4444'],
      'Sem chamados abertos',
      'Nenhum chamado aberto esta disponivel para analise agora.',
      { dimension: 'ticket_priority', entity: 'tickets' }
    );
    renderHorizontalBarChart(
      'dashboard-type-chart',
      'dashboard-type-chart-wrap',
      toSeries(assetsByType),
      ['#0f8b8d', '#21a179', '#38bdf8', '#f5b700', '#d97706', '#ef4444', '#8b5cf6', '#64748b'],
      'Sem tipos de equipamento',
      'Cadastre equipamentos para exibir a distribuicao por tipo.',
      { dimension: 'asset_type', entity: 'both' }
    );
    renderVerticalBarChart(
      'dashboard-site-chart',
      'dashboard-site-chart-wrap',
      toSeries(assetsBySite),
      ['#134a8b', '#0d7ba7', '#0f8b8d', '#21a179', '#64748b'],
      'Sem sites cadastrados',
      'Preencha o campo site nos equipamentos para comparar localidades.',
      { dimension: 'site', entity: 'both' }
    );
    renderDoughnutChart(
      'dashboard-sla-chart',
      'dashboard-sla-chart-wrap',
      toSeries(ticketsBySla),
      ['#21a179', '#f5b700', '#ef4444', '#64748b'],
      'Sem chamados em SLA',
      'Nenhum chamado aberto foi encontrado para esta leitura.',
      'chamados',
      { dimension: 'sla', entity: 'tickets' }
    );
    renderHorizontalBarChart(
      'dashboard-sector-chart',
      'dashboard-sector-chart-wrap',
      toSeries(ticketsBySector),
      ['#2563eb', '#0f8b8d', '#21a179', '#f5b700', '#d97706', '#ef4444', '#8b5cf6', '#64748b'],
      'Sem setores informados',
      'Preencha o setor dos colaboradores para comparar a demanda.',
      { dimension: 'sector', entity: 'tickets' }
    );
    renderComparisonAreaChart(
      'dashboard-movement-chart',
      'dashboard-movement-chart-wrap',
      [
        { label: 'Chamados', series: toSeries(ticketsByMonth), color: '#2563eb' },
        { label: 'Ativos', series: toSeries(assetsByMonth), color: '#0f8b8d' },
      ],
      'Sem movimento no periodo',
      'Ainda nao ha chamados ou ativos cadastrados nos ultimos meses.',
      { dimension: 'month', entity: 'both' }
    );

    if (dashboardData.fluxo_chamados) {
      renderDoughnutChart(
        'dashboard-flow-chart',
        'dashboard-flow-chart-wrap',
        toSeries(dashboardData.fluxo_chamados),
        ['#134a8b', '#0f8b8d', '#64748b'],
        'Sem fluxo operacional',
        'Ainda nao ha chamados suficientes para exibir o fluxo.'
      );
    }
  }

  function initCharts() {
    if (!window.Chart) {
      return;
    }

    Chart.defaults.font.family = '"Inter", "Segoe UI", sans-serif';
    Chart.defaults.color = '#607084';
    if (Chart.defaults.plugins && Chart.defaults.plugins.legend && Chart.defaults.plugins.legend.labels) {
      Chart.defaults.plugins.legend.labels.usePointStyle = true;
      Chart.defaults.plugins.legend.labels.padding = 16;
    }

    const dashboardData = readJsonScript('dashboard-charts-data');
    renderDashboardCharts(dashboardData);
    const estoqueData = readJsonScript('estoque-charts-data');
    if (estoqueData) {
      renderDoughnutChart(
        'estoque-status-chart',
        'estoque-status-chart-wrap',
        toSeries(estoqueData.equipamentos_por_status),
        ['#2563eb', '#21a179', '#f5b700', '#64748b', '#8b5cf6'],
        'Sem dados de status',
        'Ainda não há equipamentos suficientes para este gráfico.'
      );
      renderHorizontalBarChart(
        'estoque-types-chart',
        'estoque-types-chart-wrap',
        toSeries(estoqueData.equipamentos_por_tipo),
        ['#0f8b8d', '#21a179', '#38bdf8', '#f5b700', '#d97706', '#ef4444', '#8b5cf6', '#64748b'],
        'Sem tipos em estoque',
        'Ainda não há tipos suficientes em estoque para exibir o gráfico.'
      );
    }

    const copilotData = readJsonScript('ia-copilot-data');
    if (copilotData) {
      renderDoughnutChart(
        'ia-copilot-risk-chart',
        'ia-copilot-risk-chart-wrap',
        toSeries(copilotData.recomendacoes_por_origem),
        ['#134a8b', '#f97316', '#0f8b8d', '#8b5cf6'],
        'Sem recomendações',
        'Nenhum sinal relevante foi encontrado para o copiloto operacional.'
      );
      renderHorizontalBarChart(
        'ia-copilot-horizon-chart',
        'ia-copilot-horizon-chart-wrap',
        toSeries(copilotData.recomendacoes_por_horizonte),
        ['#ef4444', '#f5b700', '#2563eb'],
        'Sem horizonte definido',
        'Ainda não há recomendações suficientes para classificar o horizonte.'
      );
    }
  }

  window.ITAMDashboardCharts = {
    render: renderDashboardCharts,
    destroyAll() {
      [...chartInstances.keys()].forEach(destroyChart);
    },
  };

  document.addEventListener('DOMContentLoaded', initCharts);
})();

