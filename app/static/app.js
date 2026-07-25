if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/static/service-worker.js');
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
