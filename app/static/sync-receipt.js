(() => {
  const receipt = document.querySelector('[data-receipt-poll]');
  if (!receipt) return;
  const url = location.pathname.replace(/\/receipt$/, '');
  const active = new Set(['received', 'processing', 'retry']);
  const status = receipt.querySelector('[role="status"]');
  const cancel = receipt.querySelector('[data-receipt-cancel]');
  function request(options = {}) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 6000);
    return fetch(url, {cache: 'no-store', credentials: 'same-origin', signal: controller.signal, ...options})
      .finally(() => window.clearTimeout(timer));
  }
  if (cancel) {
    cancel.hidden = false;
    cancel.addEventListener('click', async () => {
      cancel.disabled = true;
      try {
        const response = await request({method: 'DELETE', headers: {'X-CSRF-Token': receipt.dataset.receiptCsrf}});
        if (response.ok || response.status === 409) location.reload();
        else status.textContent = 'Accedi con lo stesso account per annullare la richiesta.';
      } catch (_) {
        status.textContent = 'Connessione non disponibile. Controlla lo stato prima di riprovare.';
      } finally {
        cancel.disabled = false;
      }
    });
  }
  async function check() {
    try {
      const response = await request();
      if (response.status === 401 || response.status === 403) {
        status.textContent = 'Accedi con lo stesso account per verificare la ricevuta.';
        return;
      }
      if (response.ok) {
        const current = (await response.json()).status;
        if (!active.has(current)) {
          location.reload();
          return;
        }
        if (cancel) cancel.hidden = current === 'processing';
      }
    } catch (_) {
      status.textContent = 'Connessione non disponibile. La ricevuta resta registrata sul server.';
    }
    window.setTimeout(check, 2000);
  }
  window.setTimeout(check, 700);
})();
