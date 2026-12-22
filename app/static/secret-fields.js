for (const input of document.querySelectorAll('input[type="password"]')) {
  const field = document.createElement('span');
  field.className = 'secret-field';
  input.before(field);
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.className = 'secondary secret-toggle';
  toggle.setAttribute('aria-label', 'Mostra credenziale');
  toggle.setAttribute('aria-pressed', 'false');
  toggle.innerHTML = '<svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/><path class="secret-slash" d="M3 3l18 18"/></svg>';
  field.append(input, toggle);
  function reveal(show) {
    const start = input.selectionStart;
    const end = input.selectionEnd;
    input.type = show ? 'text' : 'password';
    if (start !== null && end !== null) input.setSelectionRange(start, end);
    toggle.setAttribute('aria-pressed', String(show));
    toggle.setAttribute('aria-label', show ? 'Nascondi credenziale' : 'Mostra credenziale');
  }
  toggle.addEventListener('click', (event) => {
    event.preventDefault();
    reveal(input.type === 'password');
  });
  input.form?.addEventListener('submit', () => reveal(false));
}

for (const mode of document.querySelectorAll('select[data-credential-mode]')) {
  const input = mode.form.elements.password;
  const sync = () => {
    const pin = mode.value === 'true';
    input.minLength = pin ? 6 : 10;
    input.maxLength = pin ? 6 : 1024;
    input.inputMode = pin ? 'numeric' : 'text';
    if (pin) input.pattern = '[0-9]{6}';
    else input.removeAttribute('pattern');
  };
  mode.addEventListener('change', sync);
  sync();
}
