(function () {
  const operation = document.querySelector('[data-cleanup-operation]');
  if (!operation) {
    return;
  }

  const statusUrl = operation.dataset.statusUrl;
  const title = operation.querySelector('[data-cleanup-title]');
  const message = operation.querySelector('[data-cleanup-message]');
  const progress = operation.querySelector('[data-cleanup-progress]');
  let attempts = 0;

  function setProgress(value) {
    const normalized = Math.max(0, Math.min(100, Number(value) || 0));
    progress.style.width = `${normalized}%`;
    progress.setAttribute('aria-valuenow', String(normalized));
  }

  async function poll() {
    attempts += 1;
    try {
      const response = await fetch(statusUrl, {
        headers: { Accept: 'application/json' },
        cache: 'no-store',
        credentials: 'same-origin',
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.detail || 'Nao foi possivel consultar a operacao.');
      }

      title.textContent = payload.status_label;
      message.textContent = `Lote em processamento: ${payload.removed} de ${payload.total} equipamentos.`;
      setProgress(payload.progress);

      if (payload.complete) {
        operation.classList.remove('alert-info');
        operation.classList.add('alert-success');
        message.textContent = `Limpeza concluida. ${payload.removed} equipamentos removidos com backup verificado.`;
        window.setTimeout(() => window.location.reload(), 1200);
        return;
      }
      if (payload.failed) {
        operation.classList.remove('alert-info');
        operation.classList.add('alert-danger');
        message.textContent = payload.error || 'A operacao nao foi concluida.';
        return;
      }
    } catch (error) {
      message.textContent = error.message;
    }

    if (attempts < 1800) {
      window.setTimeout(poll, 2000);
    }
  }

  setProgress(progress.dataset.progressValue);
  window.setTimeout(poll, 1000);
})();
