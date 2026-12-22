if ('serviceWorker' in navigator) {
  window.addEventListener('load', async () => {
    try {
      const registration = await navigator.serviceWorker.register('/service-worker.js');
      for (const previous of await navigator.serviceWorker.getRegistrations()) {
        if (previous.scope.endsWith('/static/') && previous.active?.scriptURL.endsWith('/static/service-worker.js')) {
          await previous.unregister();
        }
      }
      registration.addEventListener('updatefound', () => {
        registration.installing?.addEventListener('statechange', (event) => {
          if (event.target.state === 'installed' && navigator.serviceWorker.controller && updateBanner) {
            updateBanner.hidden = false;
          }
        });
      });
      if (registration.waiting && updateBanner) updateBanner.hidden = false;
      await registration.update();
    } catch (error) {
      console.warn('Service worker non disponibile', error);
    }
  });
}

const territoryZoneFilter = document.querySelector('#territory-zone-filter');
if (territoryZoneFilter) {
  const rows = [...document.querySelectorAll('[data-zone-row]')];
  territoryZoneFilter.addEventListener('input', () => {
    const query = territoryZoneFilter.value.trim().toLocaleLowerCase('it');
    for (const row of rows) {
      row.hidden = query !== '' && !row.dataset.search.includes(query);
    }
  });
}

const versionMeta = document.querySelector('meta[name="lmt-version"]');
const intervalMeta = document.querySelector('meta[name="lmt-update-check-seconds"]');
const loadedVersion = versionMeta?.content;
const updateBanner = document.querySelector('#update-banner');
const applyUpdate = document.querySelector('#apply-update');
const dismissUpdate = document.querySelector('#dismiss-update');
let updateDismissed = false;

async function checkForApplicationUpdate() {
  if (!loadedVersion || updateDismissed || !updateBanner) return;
  try {
    const response = await fetch(`/api/v1/update-status?_=${Date.now()}`, {
      cache: 'no-store',
      headers: {'Accept': 'application/json'}
    });
    if (!response.ok) return;
    const status = await response.json();
    if (status.version && status.version !== loadedVersion) {
      updateBanner.hidden = false;
    }
  } catch (_) {
    // La web app deve continuare a funzionare anche se il controllo non è raggiungibile.
  }
}

applyUpdate?.addEventListener('click', async () => {
  if (!window.dispatchEvent(new Event('lmt:before-update', {cancelable: true}))) return;
  if ('serviceWorker' in navigator) {
    const registration = await navigator.serviceWorker.getRegistration();
    await registration?.update();
    registration?.waiting?.postMessage({type: 'activate'});
  }
  window.location.reload();
});

dismissUpdate?.addEventListener('click', () => {
  updateDismissed = true;
  updateBanner.hidden = true;
});

if (loadedVersion) {
  const seconds = Math.max(15, Number(intervalMeta?.content || 60));
  window.setTimeout(checkForApplicationUpdate, 2500);
  window.setInterval(checkForApplicationUpdate, seconds * 1000);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') checkForApplicationUpdate();
  });
}

document.addEventListener('click', async (event) => {
  const copyButton = event.target.closest('.copy-value');
  if (copyButton) {
    try {
      await navigator.clipboard.writeText(copyButton.dataset.copyValue || '');
      const previous = copyButton.textContent;
      copyButton.textContent = 'Copiato';
      window.setTimeout(() => { copyButton.textContent = previous; }, 1500);
    } catch (_) {
      window.prompt('Copia il valore:', copyButton.dataset.copyValue || '');
    }
    return;
  }
  const shareButton = event.target.closest('.share-native');
  if (shareButton) {
    const data = {
      title: shareButton.dataset.shareTitle || document.title,
      text: shareButton.dataset.shareText || '',
      url: shareButton.dataset.shareUrl || window.location.href
    };
    if (navigator.share) {
      try { await navigator.share(data); } catch (error) {
        if (error?.name !== 'AbortError') console.warn('Condivisione non riuscita', error);
      }
    } else {
      try { await navigator.clipboard.writeText(data.url); }
      catch (_) { window.prompt('Copia il collegamento:', data.url); }
    }
  }
});

const searchWords = (value) => value.normalize('NFKD').replace(/\p{M}/gu, '')
  .toLocaleLowerCase('it').match(/[\p{L}\p{N}]+/gu) || [];

function editDistance(left, right) {
  const rows = [Array.from({ length: right.length + 1 }, (_, index) => index)];
  for (let i = 1; i <= left.length; i++) {
    rows[i] = [i];
    for (let j = 1; j <= right.length; j++) {
      rows[i][j] = Math.min(rows[i - 1][j] + 1, rows[i][j - 1] + 1,
        rows[i - 1][j - 1] + Number(left[i - 1] !== right[j - 1]));
      if (i > 1 && j > 1 && left[i - 1] === right[j - 2] && left[i - 2] === right[j - 1]) {
        rows[i][j] = Math.min(rows[i][j], rows[i - 2][j - 2] + 1);
      }
    }
  }
  return rows[left.length][right.length];
}

function wordScore(query, word) {
  if (query === word) return 0;
  if (word.startsWith(query)) return 1;
  if (word.includes(query)) return 2;
  if (query.length < 3 || /^\d+$/.test(query) || /^\d+$/.test(word)) return Infinity;
  const maxEdits = query.length >= 7 ? 2 : 1;
  const candidates = [word, word.slice(0, query.length), word.slice(0, query.length + 1)];
  const distance = Math.min(...candidates.filter((part) => Math.abs(part.length - query.length) <= maxEdits)
    .map((part) => editDistance(query, part)));
  return distance <= maxEdits ? 3 + distance : Infinity;
}

function matchScore(rawQuery, words) {
  const query = searchWords(rawQuery);
  if (!query.length) return 0;
  if (query.join(' ') === words.join(' ')) return -1;
  const scores = query.map((term) => Math.min(...words.map((word) => wordScore(term, word))));
  return Math.max(...scores) * 100 + scores.reduce((sum, score) => sum + score, 0);
}

function rankedMatches(query, candidates) {
  return candidates.map((candidate) => ({ candidate, score: matchScore(query, candidate.words) }))
    .filter(({ score }) => Number.isFinite(score)).sort((a, b) => a.score - b.score)
    .map(({ candidate }) => candidate);
}

function enhancePicker(picker) {
  const select = picker.querySelector('select');
  if (select.disabled) return;
  const label = picker.querySelector('label');
  const input = document.createElement('input');
  const list = document.createElement('ul');
  const status = document.createElement('p');
  const candidates = [...select.options].filter((option) => option.value).map((option) => ({
    option, words: searchWords(option.dataset.match || option.textContent),
  }));
  input.id = select.id + '-search';
  input.autocomplete = 'off';
  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-expanded', 'false');
  input.setAttribute('aria-required', 'true');
  input.maxLength = 200;
  input.placeholder = picker.dataset.placeholder;
  label.htmlFor = input.id;
  list.id = input.id + '-options';
  list.className = 'picker-list';
  list.hidden = true;
  list.setAttribute('role', 'listbox');
  list.setAttribute('aria-label', label.textContent);
  input.setAttribute('aria-controls', list.id);
  status.className = 'picker-status';
  status.setAttribute('role', 'status');
  select.hidden = true;
  select.required = false;
  if (select.value) input.value = select.selectedOptions[0].textContent.trim();
  select.after(input, list, status);

  let matches = [];
  let activeIndex = -1;

  function setActive(index) {
    activeIndex = index;
    [...list.children].forEach((item, position) => {
      item.setAttribute('aria-selected', String(position === index));
    });
    input.removeAttribute('aria-activedescendant');
    if (index >= 0) {
      const item = list.children[index];
      input.setAttribute('aria-activedescendant', item.id);
      item.scrollIntoView({ block: 'nearest' });
    }
  }

  function close() {
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    setActive(-1);
  }

  function show() {
    const found = rankedMatches(input.value, candidates);
    matches = found.slice(0, 12);
    list.replaceChildren(...matches.map(({ option }, index) => {
      const item = document.createElement('li');
      item.id = list.id + '-' + index;
      item.dataset.index = String(index);
      item.setAttribute('role', 'option');
      item.textContent = option.textContent.trim();
      return item;
    }));
    list.hidden = !matches.length;
    input.setAttribute('aria-expanded', String(Boolean(matches.length)));
    setActive(-1);
    status.textContent = !matches.length
      ? 'Nessun risultato. Prova con meno lettere o verifica la grafia.'
      : found.length > matches.length
        ? `${found.length} risultati. Digita ancora per restringere l’elenco.`
        : `${found.length} ${found.length === 1 ? 'risultato. Sceglilo' : 'risultati. Scegline uno'} dall’elenco.`;
  }

  function choose(index) {
    const { option } = matches[index];
    select.value = option.value;
    input.value = option.textContent.trim();
    input.setAttribute('aria-invalid', 'false');
    status.textContent = 'Selezionato.';
    input.focus();
    close();
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }

  select.addEventListener('lmt:add-person', (event) => {
    const {id, name, homonym} = event.detail;
    if (homonym) {
      for (const candidate of candidates) {
        if (candidate.words.join(' ') !== searchWords(name).join(' ')) continue;
        candidate.option.textContent += ' · Rif. ' + candidate.option.value.slice(0, 8);
      }
    }
    const option = new Option(homonym ? name + ' · Rif. ' + id.slice(0, 8) : name, id);
    select.add(option);
    candidates.push({ option, words: searchWords(option.textContent) });
    select.dispatchEvent(new CustomEvent('lmt:choose', {detail: id}));
    input.focus();
  });
  select.addEventListener('lmt:choose', (event) => {
    const candidate = candidates.find(({ option }) => option.value === event.detail);
    if (!candidate) return;
    select.value = candidate.option.value;
    input.value = candidate.option.textContent.trim();
    status.textContent = 'Selezionato.';
    close();
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });

  input.addEventListener('focus', () => { if (!select.value) show(); });
  input.addEventListener('input', () => {
    select.value = '';
    input.removeAttribute('aria-invalid');
    select.dispatchEvent(new Event('change', { bubbles: true }));
    show();
  });
  input.addEventListener('keydown', (event) => {
    if (['ArrowDown', 'ArrowUp'].includes(event.key)) {
      event.preventDefault();
      if (list.hidden) show();
      if (!matches.length) return;
      const next = event.key === 'ArrowDown' ? activeIndex + 1 : (activeIndex < 0 ? 0 : activeIndex) - 1;
      setActive((next + matches.length) % matches.length);
    } else if (event.key === 'Enter' && !list.hidden) {
      event.preventDefault();
      if (activeIndex >= 0) choose(activeIndex);
    } else if (event.key === 'Escape' && !list.hidden) {
      event.preventDefault();
      close();
    }
  });
  picker.addEventListener('focusout', (event) => { if (!picker.contains(event.relatedTarget)) close(); });
  list.addEventListener('pointerdown', (event) => event.preventDefault());
  list.addEventListener('click', (event) => {
    const item = event.target.closest('[data-index]');
    if (item) choose(Number(item.dataset.index));
  });
}

for (const picker of document.querySelectorAll('[data-picker]')) enhancePicker(picker);

for (const field of document.querySelectorAll('[data-record-person-picker]')) {
  const details = field.closest('details');
  details.addEventListener('toggle', () => {
    if (!details.open || field.classList.contains('picker')) return;
    const template = document.getElementById(field.dataset.optionsTemplate);
    if (!template) return;
    const select = template.content.querySelector('select').cloneNode(true);
    select.id += '-' + field.dataset.recordPersonPicker;
    const original = field.querySelector('input[type="hidden"]').value;
    if (![...select.options].some((option) => option.value === original)) {
      select.add(new Option(field.querySelector('input[readonly]').value, original));
    }
    select.disabled = false;
    select.value = original;
    const label = document.createElement('label');
    label.textContent = field.dataset.label || 'Fratello';
    field.classList.add('picker');
    field.dataset.placeholder ||= 'Cerca un nominativo';
    field.replaceChildren(label, select);
    enhancePicker(field);
    const form = field.closest('form');
    form.addEventListener('change', () => {
      form.querySelector('button').disabled = [...form.querySelectorAll('.picker select')].some((item) => !item.value);
    });
  });
}

for (const form of document.querySelectorAll('[data-pick-form]')) {
  const territorySelection = form.elements.territory_id || form.elements.number;
  const person = form.elements.person_id;
  const submit = form.querySelector('button[type="submit"]');
  const inline = form.querySelector('[data-inline-person]');
  if (inline) {
    inline.hidden = false;
    const name = inline.querySelector('[data-new-name]');
    const notes = inline.querySelector('[data-new-notes]');
    const homonym = inline.querySelector('[data-new-homonym]');
    const button = inline.querySelector('[data-new-person]');
    const status = inline.querySelector('[data-new-status]');
    async function addPerson() {
      if (!name.value.trim()) {
        status.textContent = 'Inserisci il nominativo.';
        name.focus();
        return;
      }
      button.disabled = true;
      status.textContent = 'Salvataggio in corso…';
      const body = new URLSearchParams({
        display_name: name.value, notes: notes.value, confirm_homonym: String(homonym.checked),
        csrf_token: form.elements.csrf_token.value, inline: 'true'
      });
      try {
        const response = await fetch('/people', {method: 'POST', body});
        const data = await response.json();
        if (!response.ok) {
          status.textContent = typeof data.detail === 'string' ? data.detail : 'Controlla i dati inseriti.';
          return;
        }
        person.dispatchEvent(new CustomEvent('lmt:add-person', {detail: data}));
        status.textContent = 'Fratello aggiunto e selezionato.';
        name.value = '';
        notes.value = '';
        homonym.checked = false;
      } catch (_) {
        status.textContent = 'Il salvataggio non è riuscito. Riprova.';
      } finally {
        button.disabled = false;
      }
    }
    button.addEventListener('click', addPerson);
    for (const field of [name, notes]) field.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') { event.preventDefault(); if (!button.disabled) addPerson(); }
    });
  }
  function syncChoices() {
    submit.disabled = !person.value || !territorySelection.value;
  }
  form.addEventListener('change', syncChoices);
  form.addEventListener('submit', (event) => {
    syncChoices();
    if (submit.disabled) event.preventDefault();
  });
  syncChoices();
}

for (const link of document.querySelectorAll('[data-open-detail]')) {
  const details = document.querySelector(link.dataset.openDetail);
  link.addEventListener('click', () => { details.open = true; });
  if (location.hash === link.dataset.openDetail) details.open = true;
}

for (const field of document.querySelectorAll('[data-duplicate-advice]')) {
  const form = field.form;
  const status = form.querySelector('[data-duplicate-status]');
  const names = [...form.querySelector('template').content.querySelectorAll('[data-existing-name]')].map((item) => ({
    words: searchWords(item.textContent), label: item.textContent.trim(),
  }));
  field.addEventListener('input', () => {
    const matches = searchWords(field.value).join('').length >= 2 ? rankedMatches(field.value, names) : [];
    status.textContent = matches.length
      ? 'Nominativi simili già presenti: ' + matches.slice(0, 5).map((match) => match.label).join(', ') + '.'
      : '';
  });
}

document.addEventListener('submit', (event) => {
  const confirmation = event.target.dataset.confirm;
  if (confirmation && !window.confirm(confirmation)) event.preventDefault();
});

const operations = document.querySelector('[data-operations]');
if (operations) {
  const layout = JSON.parse(operations.dataset.layout);
  const preview = operations.hasAttribute('data-layout-preview');
  const blankView = () => ({ query: '', status: '', movement: '', zones: [], sort: '', overdue: false });
  const storageKey = "lmt-rc6:" + operations.dataset.session + ":" + operations.dataset.book;
  function readPreferences() {
    try {
      return preview ? {} : JSON.parse(sessionStorage.getItem(storageKey)) || {};
    } catch (_) {
      return {};
    }
  }
  const saved = readPreferences();
  const navigation = new URLSearchParams(location.search);
  const completed = ['checkout', 'return'].includes(navigation.get('result'));
  const failed = navigation.has('error');
  const settledId = completed ? saved.selected : '';
  const fallbackMode = layout.desk_mode || 'desk';
  const displayMode = layout.desk_catalog === false ? 'desk' : (saved.mode || fallbackMode);
  const preferences = {
    view: layout.visible_views.includes(saved.view) ? saved.view : layout.initial_view,
    selected: completed ? '' : (navigation.get('selected') || saved.selected || ''),
    mode: displayMode,
    globalZones: saved.globalZones || [],
    globalQuery: saved.globalQuery || '',
    globalStatus: saved.globalStatus || '',
    scroll: saved.scroll,
    views: Object.fromEntries(layout.views.map((view) => [
      view, { ...blankView(), ...saved.views?.[view] },
    ])),
  };
  const retain = () => {
    try {
      if (!preview) sessionStorage.setItem(storageKey, JSON.stringify(preferences));
    } catch (_) { /* Le operazioni restano disponibili senza memoria di sessione. */ }
  };
  const list = operations.querySelector('[data-ops-cards]');
  window.addEventListener('lmt:sync-navigation', (event) => {
    preferences.scroll = window.scrollY;
    if (event.detail?.territory) preferences.selected = event.detail.territory;
    retain();
  });
  const pinned = operations.querySelector('[data-ops-pinned]');
  const results = operations.querySelector('[data-ops-results]');
  const query = operations.querySelector('[data-ops-query]');
  const globalQuery = operations.querySelector('[data-global-query]');
  const globalStatus = operations.querySelector('[data-global-status]');
  const sort = operations.querySelector('[data-ops-sort]');
  const status = operations.querySelector('[data-ops-status]');
  const movement = operations.querySelector('[data-ops-movement]');
  const controls = operations.querySelector('[data-operations-controls]');
  const cards = [...list.querySelectorAll('[data-ops-card]')].map((element) => ({
    element, ...element.dataset, words: searchWords(element.dataset.search),
    addressWords: JSON.parse(element.dataset.addressIndex || '[]').map(
      (row) => searchWords(row.join(' '))),
    free: Number(element.dataset.free), out: Number(element.dataset.out),
  }));
  const byId = new Map(cards.map((card) => [card.id, card]));
  const collator = new Intl.Collator('it', { numeric: true, sensitivity: 'base' });
  const zoneFields = [...controls.querySelectorAll('[data-zone-options]')];

  function addressMatches(terms, row) {
    return terms.length > 0 && terms.every((term) => row.some((word) => {
      if (/^\d/.test(term)) return word === term || (/^\d+$/.test(term) &&
        word.startsWith(term) && /^[a-z]$/.test(word.slice(term.length)));
      return word.includes(term);
    }));
  }

  function matchesSearch(card, raw, terms) {
    return !terms.length || card.addressWords.some((row) => addressMatches(terms, row))
      || Number.isFinite(matchScore(raw, card.words));
  }

  function refreshHighlights(panel) {
    const termGroups = [searchWords(local().query), searchWords(preferences.globalQuery)].filter((group) => group.length);
    for (const row of panel.querySelectorAll('[data-desk-address]')) {
      const words = searchWords(JSON.parse(row.dataset.deskAddress).join(' '));
      row.classList.toggle('desk-address-match', termGroups.some((terms) => addressMatches(terms, words)));
    }
  }

  async function loadSheet(panel) {
    if (panel.dataset.loaded) return;
    panel.dataset.loaded = 'loading';
    const target = panel.querySelector('[data-sheet-content]');
    target.textContent = 'Caricamento scheda…';
    try {
      const response = await fetch(panel.dataset.deskSheet, {cache: 'no-store', credentials: 'same-origin'});
      if (!response.ok || response.redirected) throw new Error();
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      target.replaceChildren(...page.body.childNodes);
      for (const map of target.querySelectorAll('[data-desk-map]')) {
        map.addEventListener('toggle', () => {
          if (!map.open || map.querySelector('img')) return;
          const link = document.createElement('a');
          link.href = map.dataset.mapUrl;
          link.target = '_blank';
          link.rel = 'noopener';
          const picture = document.createElement('img');
          picture.src = map.dataset.mapUrl;
          picture.alt = 'Apri il retro originale';
          link.append(picture);
          map.append(link);
        });
      }
      refreshHighlights(target);
    } catch (_) {
      target.textContent = 'Scheda non disponibile. Chiudi e riapri per riprovare.';
      delete panel.dataset.loaded;
    }
  }

  const visited = new WeakSet();
  const catalogObserver = typeof IntersectionObserver === 'undefined' ? null : new IntersectionObserver((entries) => {
    if (preferences.mode !== 'catalog') return;
    for (const entry of entries) {
      if (!entry.isIntersecting || entry.target.hidden || entry.target.dataset.id === settledId) continue;
      const panel = entry.target.querySelector('[data-desk-sheet]');
      if (!panel || visited.has(panel)) continue;
      visited.add(panel);
      entry.target.querySelector('details').open = true;
      panel.open = true;
    }
  }, {rootMargin: '0px 0px 100px 0px'});

  function updateMode() {
    for (const button of controls.querySelectorAll('[data-desk-mode]')) {
      button.setAttribute('aria-pressed', String(button.dataset.deskMode === preferences.mode));
    }
    for (const card of cards) {
      const detailed = preferences.mode === 'catalog';
      for (const bit of card.element.querySelectorAll('[data-catalog-only]')) bit.hidden = !detailed;
      if (detailed) catalogObserver?.observe(card.element);
      else {
        catalogObserver?.unobserve(card.element);
        const panel = card.element.querySelector('[data-desk-sheet]');
        if (panel && visited.has(panel) && card.id !== preferences.selected) {
          card.element.querySelector('details').open = false;
          visited.delete(panel);
        }
      }
    }
    retain();
  }

  function local() {
    return preferences.views[preferences.view];
  }

  function inView(card) {
    return preferences.view === 'all' || (preferences.view === 'assigned' ? card.out > 0 : card.free > 0);
  }

  function statusMatches(card, state) {
    switch (state) {
      case 'free': return card.free > 0;
      case 'out': return card.out > 0;
      default: return true;
    }
  }

  function movementMatches(card, filter) {
    switch (filter) {
      case 'never-out': return !card.lastOut;
      case 'never-return': return !card.lastReturn;
      case 'returned': return Boolean(card.lastReturn);
      default: return true;
    }
  }

  function dateValue(card, field) {
    if (field === 'return') return card.lastReturn;
    return preferences.view === 'assigned' ? card.lastOpen : card.lastOut;
  }

  function compare(a, b, field, direction, numberQuery) {
    if (numberQuery) {
      const match = Number(Number(b.number) === numberQuery) - Number(Number(a.number) === numberQuery);
      if (match) return match;
    }
    const sign = direction === 'desc' ? -1 : 1;
    let primary;
    if (field === 'zone') {
      primary = collator.compare(a.zone, b.zone);
    } else if (field === 'number') {
      primary = collator.compare(a.number, b.number);
    } else {
      const left = dateValue(a, field);
      const right = dateValue(b, field);
      if (!left || !right) {
        const missing = Number(!left) - Number(!right);
        if (missing) return missing;
      }
      primary = Number(left) - Number(right);
    }
    return sign * primary || collator.compare(a.number, b.number) || a.id.localeCompare(b.id);
  }

  function zoneIds(field) {
    return field.dataset.zoneOptions === 'global' ? preferences.globalZones : local().zones;
  }

  const overdue = operations.querySelector('[data-ops-overdue]');
  function applyFilters(group, order) {
    const parent = operations.querySelector(group);
    const elements = [...parent.children];
    const current = elements.filter((item) => order.includes(item.dataset.filter)).map((item) => item.dataset.filter);
    if (JSON.stringify(current) !== JSON.stringify(order)) {
      for (const id of order) parent.append(elements.find((item) => item.dataset.filter === id));
    }
    for (const item of elements) item.hidden = !order.includes(item.dataset.filter);
  }

  function refreshControls() {
    const allowed = layout.local_filters[preferences.view];
    applyFilters('[data-local-filters]', allowed);
    applyFilters('[data-global-filters]', layout.global_filters);
    const states = ['', 'out', 'free'];
    if (!allowed.includes('status') || !states.includes(local().status)) local().status = '';
    if (!allowed.includes('movement')) local().movement = '';
    if (!allowed.includes('overdue')) local().overdue = false;
    if (!allowed.includes('zones')) local().zones = [];
    if (!allowed.includes('sort') || ![...sort.options].some((option) => option.value === local().sort)) local().sort = '';
    if (!layout.global_filters.includes('query')) preferences.globalQuery = '';
    if (!layout.global_filters.includes('zones')) preferences.globalZones = [];
    if (!layout.global_filters.includes('status') || !states.includes(preferences.globalStatus)) preferences.globalStatus = '';
    overdue.checked = local().overdue;
    const activeSort = local().sort || layout.sorts[preferences.view];
    operations.querySelector('[data-never-note]').hidden = preferences.view !== 'available' || !activeSort.startsWith('return-');
    const view = local();
    query.value = view.query;
    globalQuery.value = preferences.globalQuery;
    globalStatus.value = preferences.globalStatus;
    sort.value = view.sort || layout.sorts[preferences.view];
    status.value = view.status;
    movement.value = view.movement;
    for (const button of controls.querySelectorAll('[data-view]')) {
      button.setAttribute('aria-pressed', String(button.dataset.view === preferences.view));
    }
    for (const field of zoneFields) {
      const ids = zoneIds(field);
      const boxes = [...field.querySelectorAll('input[type="checkbox"]')];
      const names = boxes.filter((box) => ids.includes(box.value)).map((box) => box.parentElement.textContent.trim());
      for (const box of boxes) box.checked = ids.includes(box.value);
      field.querySelector('[data-zone-summary]').textContent = names.join(', ') || 'Tutte';
    }
    const globalCount = preferences.globalZones.length + Number(Boolean(preferences.globalQuery)) + Number(Boolean(preferences.globalStatus));
    controls.querySelector('[data-global-label]').textContent = globalCount
      ? `Filtri globali · ${globalCount} attivi` : 'Filtri globali';

  }

  function render() {
    refreshControls();
    const view = local();
    const parts = (view.sort || layout.sorts[preferences.view]).split('-');
    const exactNumber = /^\d+$/.test(view.query.trim()) ? Number(view.query) : null;
    const matches = [];
    let out = 0;
    let free = 0;
    const terms = searchWords(view.query);
    const globalTerms = searchWords(preferences.globalQuery);
    for (const card of cards) {
      if (view.overdue && card.overdue !== 'yes') continue;
      if (!inView(card) || !statusMatches(card, view.status) || !movementMatches(card, view.movement)) continue;
      if (!statusMatches(card, preferences.globalStatus)) continue;
      if (!matchesSearch(card, preferences.globalQuery, globalTerms)) continue;
      if (preferences.globalZones.length && !preferences.globalZones.includes(card.zoneId)) continue;
      if (view.zones.length && !view.zones.includes(card.zoneId)) continue;
      if (Number(card.number) !== exactNumber && !matchesSearch(card, view.query, terms)) continue;
      matches.push(card);
      out += card.out;
      free += card.free;
    }
    matches.sort((a, b) => compare(a, b, ...parts, exactNumber));
    const visible = new Set(matches.map((card) => card.id));
    const selected = byId.get(preferences.selected);
    for (const card of cards) {
      card.element.hidden = !visible.has(card.id);
      if (card.element.parentElement !== list) list.append(card.element);
    }
    const ordered = document.createDocumentFragment();
    for (const card of matches) ordered.append(card.element);
    list.append(ordered);
    if (selected) selected.element.querySelector('details').open = true;
    for (const panel of list.querySelectorAll('[data-desk-sheet][open]')) refreshHighlights(panel);
    pinned.hidden = !selected || visible.has(selected.id) || !(failed || navigation.has('selected'));
    if (!pinned.hidden) {
      pinned.querySelector('[data-ops-pinned-label]').textContent =
        `Il territorio ${selected.number} non compare con questi filtri.`;
      pinned.querySelector('[data-ops-show-selection]').hidden = false;
    }
    results.hidden = false;
    if (matches.length) {
      results.textContent = `${matches.length} ${matches.length === 1 ? 'territorio' : 'territori'} · ${free} disponibili · ${out} fuori`;
    } else {
      results.textContent = view.query || view.status || view.movement || view.zones.length || preferences.globalZones.length
        ? 'Nessun territorio rispetta tutti i filtri. Azzera i filtri della vista o quelli globali.'
        : 'Nessun territorio in questa vista.';
    }
    retain();
  }

  function updateView() {
    render();
  }

  overdue.addEventListener('change', () => {
    local().overdue = overdue.checked;
    render();
  });
  for (const [field, input] of Object.entries({ query, sort, status, movement })) {
    input.addEventListener(input === query ? 'input' : 'change', () => {
      local()[field] = input.value;
      updateView();
    });
  }

  for (const [field, input] of Object.entries({ globalQuery, globalStatus })) {
    input.addEventListener(input === globalQuery ? 'input' : 'change', () => {
      preferences[field] = input.value;
      render();
    });
  }

  for (const field of zoneFields) {
    const isGlobal = field.dataset.zoneOptions === 'global';
    field.addEventListener('change', (event) => {
      if (!event.target.matches('input[type="checkbox"]')) return;
      const checked = [...field.querySelectorAll('input:checked')].map((box) => box.value);
      if (isGlobal) preferences.globalZones = checked;
      else local().zones = checked;
      updateView();
    });
    field.querySelector('[data-zones-clear]').addEventListener('click', () => {
      if (isGlobal) preferences.globalZones = [];
      else local().zones = [];
      updateView();
    });
    const zoneQuery = field.querySelector('[data-zones-search]');
    zoneQuery?.addEventListener('input', () => {
      for (const option of field.querySelectorAll('.check-label')) {
        option.hidden = !Number.isFinite(matchScore(zoneQuery.value, searchWords(option.textContent)));
      }
    });
  }
  controls.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.dataset.deskMode) {
      preferences.mode = button.dataset.deskMode;
      updateMode();
    } else if (button.dataset.view) {
      preferences.view = button.dataset.view;
      render();
    } else if (button.hasAttribute('data-clear-global')) {
      preferences.globalZones = [];
      preferences.globalQuery = '';
      preferences.globalStatus = '';
      updateView();
    } else if (button.hasAttribute('data-clear-local')) {
      preferences.views[preferences.view] = blankView();
      render();
    }
  });
  for (const link of operations.querySelectorAll('[data-view-link]')) {
    link.addEventListener('click', () => {
      preferences.view = link.dataset.viewLink;
      render();
    });
  }
  const checkoutDetails = operations.querySelector('[data-checkout-details]');
  const bulk = operations.querySelector('[data-bulk-details]');
  if (bulk) {
    bulk.hidden = false;
    bulk.addEventListener('click', (event) => {
      const button = event.target.closest('button');
      if (!button) return;
      const expand = button.hasAttribute('data-expand-territories');
      for (const card of cards) {
        if (card.element.hidden || !list.contains(card.element)) continue;
        const sheet = card.element.querySelector('[data-desk-sheet]');
        if (!expand && sheet) {
          if (preferences.mode === 'catalog') visited.add(sheet);
          sheet.open = false;
          const map = sheet.querySelector('[data-desk-map]');
          if (map) map.open = false;
        }
        card.element.querySelector('details').open = expand;
      }
    });
  }
  if (checkoutDetails && location.hash === '#assegna') checkoutDetails.open = true;
  pinned.querySelector('[data-ops-show-selection]').addEventListener('click', (event) => {
    const card = byId.get(preferences.selected)?.element;
    if (!card) return;
    card.hidden = false;
    pinned.append(card);
    event.target.hidden = true;
    card.querySelector('summary').focus();
  });
  for (const card of cards) {
    const sheet = card.element.querySelector('[data-desk-sheet]');
    sheet?.addEventListener('toggle', () => { if (sheet.open) loadSheet(sheet); });
    const summary = card.element.querySelector('summary');
    summary.addEventListener('click', () => {
      if (!summary.parentElement.open) preferences.selected = card.id;
      else if (preferences.selected === card.id) preferences.selected = '';
      retain();
    });
    const assign = card.element.querySelector('[data-assign-id]');
    if (!assign || !checkoutDetails) continue;
    assign.hidden = false;
    assign.addEventListener('click', () => {
      preferences.selected = card.id;
      retain();
      checkoutDetails.open = true;
      const picker = operations.querySelector('#checkout-territory');
      picker.dispatchEvent(new CustomEvent('lmt:choose', { detail: card.id }));
      const person = operations.querySelector('#checkout-person-search');
      if (person) person.focus();
      else checkoutDetails.querySelector('summary').focus();
    });
  }
  operations.addEventListener('submit', (event) => {
    if (event.defaultPrevented || !event.target.matches('[data-pick-form], [data-operation-submit]')) return;
    if (event.target.dataset.submitting) {
      event.preventDefault();
      return;
    }
    event.target.dataset.submitting = 'yes';
    if (event.submitter) event.submitter.disabled = true;
    preferences.selected = event.target.closest('[data-ops-card]')?.dataset.id
      || event.target.elements.territory_id?.value || preferences.selected;
    const data = [...new FormData(event.target)].filter(([name]) => name !== 'csrf_token' && name !== 'revision');
    preferences.draft = {action: event.target.getAttribute('action'), fields: data};
    preferences.scroll = window.scrollY;
    retain();
  });
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted) return;
    for (const form of operations.querySelectorAll('[data-submitting]')) {
      delete form.dataset.submitting;
      const button = form.querySelector('button[type="submit"]');
      if (button) button.disabled = false;
      form.dispatchEvent(new Event('change'));
    }
  });
  for (const form of document.querySelectorAll('form[action="/logout"]')) {
    form.addEventListener('submit', () => {
      try {
        for (const book of ['ordinary', 'commercial']) {
          sessionStorage.removeItem(`lmt-rc6:${operations.dataset.session}:${book}`);
        }
      } catch (_) { /* Navigazione normale anche senza memoria di sessione. */ }
    });
  }
  if (failed && saved.draft) {
    const form = [...operations.querySelectorAll('form')].find(
      (candidate) => candidate.getAttribute('action') === saved.draft.action);
    if (form) {
      for (const [name, value] of saved.draft.fields) {
        const input = form.elements.namedItem(name);
        if (!input || input.type === 'hidden') continue;
        if (input.tagName === 'SELECT' && input.closest('[data-picker]')) {
          if ([...input.options].some((option) => option.value === value)) {
            input.dispatchEvent(new CustomEvent('lmt:choose', {detail: value}));
          }
        } else if (input.type !== 'checkbox' && 'value' in input) {
          input.value = value;
        }
      }
      if (form.matches('[data-pick-form]') && checkoutDetails) checkoutDetails.open = true;
      form.dispatchEvent(new Event('change'));
    }
  }
  operations.setAttribute('data-desk-ready', '');
  controls.hidden = false;
  render();
  updateMode();
  if (typeof preferences.scroll === 'number') {
    const savedScroll = preferences.scroll;
    delete preferences.scroll;
    retain();
    requestAnimationFrame(() => { window.scrollTo(0, savedScroll); });
  }
}

for (const group of document.querySelectorAll('[data-layout-order]')) {
  group.addEventListener('click', (event) => {
    const button = event.target.closest('[data-layout-move]');
    if (!button) return;
    const row = button.closest('li');
    const up = Number(button.dataset.layoutMove) < 0;
    const adjacent = up ? row.previousElementSibling : row.nextElementSibling;
    if (!adjacent) return;
    if (up) adjacent.before(row);
    else adjacent.after(row);
    button.focus();
    document.querySelector('[data-layout-announcement]').textContent =
      button.getAttribute('aria-label') + ' · posizione ' + ([...row.parentElement.children].indexOf(row) + 1);
  });
}
