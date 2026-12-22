(() => {
  const help = document.querySelector('[data-install-help]');
  const button = document.querySelector('[data-install-lmt]');
  if (!help || !button) return;
  const standalone = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  let promptEvent;
  help.hidden = standalone();
  window.addEventListener('beforeinstallprompt', event => {
    if (standalone()) return;
    event.preventDefault();
    promptEvent = event;
    button.hidden = false;
  });
  button.addEventListener('click', async () => {
    if (!promptEvent) return;
    const request = promptEvent;
    promptEvent = null;
    button.hidden = true;
    try {
      await request.prompt();
    } catch (_) {
      help.open = true;
    }
  });
  window.addEventListener('appinstalled', () => {
    help.hidden = true;
    button.hidden = true;
  });
})();
