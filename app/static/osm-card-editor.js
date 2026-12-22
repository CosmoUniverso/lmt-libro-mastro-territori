(() => {
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const wrapLon = (value) => {
    let lon = value;
    while (lon < -180) lon += 360;
    while (lon > 180) lon -= 360;
    return lon;
  };
  const worldXY = (lat, lon, zoom) => {
    const safeLat = clamp(lat, -85.05112878, 85.05112878);
    const scale = 256 * 2 ** zoom;
    const x = ((wrapLon(lon) + 180) / 360) * scale;
    const sin = Math.sin((safeLat * Math.PI) / 180);
    const y = (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * scale;
    return [x, y];
  };
  const latLon = (x, y, zoom) => {
    const scale = 256 * 2 ** zoom;
    const lon = wrapLon((x / scale) * 360 - 180);
    const n = Math.PI - (2 * Math.PI * y) / scale;
    const lat = clamp((Math.atan(Math.sinh(n)) * 180) / Math.PI, -85.05112878, 85.05112878);
    return [lat, lon];
  };

  document.querySelectorAll('[data-osm-card-editor]').forEach((root) => {
    const viewport = root.querySelector('.osm-map-viewport');
    const tiles = root.querySelector('.osm-map-tiles');
    const latInput = root.querySelector('input[name="center_latitude"]');
    const lonInput = root.querySelector('input[name="center_longitude"]');
    const zoomInput = root.querySelector('input[name="zoom"]');
    const status = root.querySelector('.osm-map-status');
    const referenceOverlay = root.querySelector('.osm-reference-overlay');
    const referenceOpacity = root.querySelector('[data-reference-opacity]');
    if (!viewport || !tiles || !latInput || !lonInput || !zoomInput) return;
    if (referenceOverlay && referenceOpacity) {
      const syncReferenceOpacity = () => {
        referenceOverlay.style.opacity = String(clamp(Number(referenceOpacity.value || 45), 0, 100) / 100);
      };
      referenceOpacity.addEventListener('input', syncReferenceOpacity);
      syncReferenceOpacity();
    }

    let lat = Number(root.dataset.lat || latInput.value || 45.4642);
    let lon = Number(root.dataset.lon || lonInput.value || 9.19);
    let zoom = clamp(Number(root.dataset.zoom || zoomInput.value || 17), 12, 20);
    const virtualW = 1160;
    const virtualH = 760;
    let dragging = false;
    let dragX = 0;
    let dragY = 0;
    let dragCenter = null;

    const syncFields = () => {
      latInput.value = lat.toFixed(7);
      lonInput.value = lon.toFixed(7);
      zoomInput.value = String(zoom);
      if (status) status.textContent = `${lat.toFixed(6)}, ${lon.toFixed(6)} · zoom ${zoom}`;
      const osmLink = root.querySelector('[data-osm-live-link]');
      if (osmLink) osmLink.href = `https://www.openstreetmap.org/#map=${zoom}/${lat.toFixed(7)}/${lon.toFixed(7)}`;
    };

    const render = () => {
      syncFields();
      const w = viewport.clientWidth;
      const h = viewport.clientHeight;
      if (!w || !h) return;
      const scale = w / virtualW;
      const [cx, cy] = worldXY(lat, lon, zoom);
      const left = cx - virtualW / 2;
      const top = cy - virtualH / 2;
      const minX = Math.floor(left / 256);
      const maxX = Math.floor((left + virtualW) / 256);
      const minY = Math.floor(top / 256);
      const maxY = Math.floor((top + virtualH) / 256);
      const n = 2 ** zoom;
      tiles.replaceChildren();
      for (let tx = minX; tx <= maxX; tx += 1) {
        const wrappedX = ((tx % n) + n) % n;
        for (let ty = minY; ty <= maxY; ty += 1) {
          if (ty < 0 || ty >= n) continue;
          const img = document.createElement('img');
          img.alt = '';
          img.draggable = false;
          img.src = `https://tile.openstreetmap.org/${zoom}/${wrappedX}/${ty}.png`;
          img.style.left = `${(tx * 256 - left) * scale}px`;
          img.style.top = `${(ty * 256 - top) * scale}px`;
          img.style.width = `${256 * scale}px`;
          img.style.height = `${256 * scale}px`;
          tiles.appendChild(img);
        }
      }
    };

    const zoomBy = (delta) => {
      zoom = clamp(zoom + delta, 12, 20);
      render();
    };
    root.querySelector('[data-map-zoom-in]')?.addEventListener('click', () => zoomBy(1));
    root.querySelector('[data-map-zoom-out]')?.addEventListener('click', () => zoomBy(-1));

    viewport.addEventListener('wheel', (event) => {
      event.preventDefault();
      zoomBy(event.deltaY < 0 ? 1 : -1);
    }, {passive: false});

    viewport.addEventListener('pointerdown', (event) => {
      dragging = true;
      dragX = event.clientX;
      dragY = event.clientY;
      dragCenter = worldXY(lat, lon, zoom);
      viewport.setPointerCapture(event.pointerId);
      viewport.classList.add('dragging');
    });
    viewport.addEventListener('pointermove', (event) => {
      if (!dragging || !dragCenter) return;
      const scale = viewport.clientWidth / virtualW;
      const dx = (event.clientX - dragX) / scale;
      const dy = (event.clientY - dragY) / scale;
      [lat, lon] = latLon(dragCenter[0] - dx, dragCenter[1] - dy, zoom);
      render();
    });
    const finish = () => {
      dragging = false;
      dragCenter = null;
      viewport.classList.remove('dragging');
      syncFields();
    };
    viewport.addEventListener('pointerup', finish);
    viewport.addEventListener('pointercancel', finish);
    new ResizeObserver(render).observe(viewport);
    render();
  });
})();
