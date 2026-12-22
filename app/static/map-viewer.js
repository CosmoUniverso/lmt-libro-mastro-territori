(() => {
  const template = document.getElementById("map-data");
  const data = template ? JSON.parse(template.content.textContent || "[]") : [];
  const svg = document.getElementById("canvas");
  const viewport = document.getElementById("viewport");
  const filter = document.getElementById("territory-filter");
  const search = document.getElementById("search");
  const info = document.getElementById("info");
  const reset = document.getElementById("reset");
  if (!svg || !viewport || !filter || !search || !info || !reset) return;
  let transform = {x: 0, y: 0, scale: 1};
  let drag = null;
  const applyTransform = () => viewport.setAttribute("transform", `translate(${transform.x} ${transform.y}) scale(${transform.scale})`);
  const resetView = () => { transform = {x: 0, y: 0, scale: 1}; applyTransform(); };
  reset.addEventListener("click", resetView);
  svg.addEventListener("wheel", (event) => {
    event.preventDefault();
    const factor = event.deltaY < 0 ? 1.13 : 0.885;
    const next = Math.min(12, Math.max(.55, transform.scale * factor));
    const rect = svg.getBoundingClientRect();
    const px = (event.clientX - rect.left) / rect.width * 1500;
    const py = (event.clientY - rect.top) / rect.height * 1000;
    transform.x = px - (px - transform.x) * (next / transform.scale);
    transform.y = py - (py - transform.y) * (next / transform.scale);
    transform.scale = next;
    applyTransform();
  }, {passive: false});
  svg.addEventListener("pointerdown", (event) => {
    drag = {x: event.clientX, y: event.clientY, tx: transform.x, ty: transform.y};
    svg.setPointerCapture(event.pointerId);
    svg.classList.add("dragging");
  });
  svg.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const rect = svg.getBoundingClientRect();
    transform.x = drag.tx + (event.clientX - drag.x) / rect.width * 1500;
    transform.y = drag.ty + (event.clientY - drag.y) / rect.height * 1000;
    applyTransform();
  });
  const stopDrag = () => { drag = null; svg.classList.remove("dragging"); };
  svg.addEventListener("pointerup", stopDrag);
  svg.addEventListener("pointercancel", stopDrag);
  const applyFilters = () => {
    const territory = filter.value;
    const term = search.value.trim().toLocaleLowerCase("it");
    document.querySelectorAll("[data-territory]").forEach((node) => {
      const same = territory === "all" || node.dataset.territory === territory;
      let matches = true;
      if (term && node.classList.contains("address-point")) {
        const row = data.find((item) => item.key === node.dataset.key);
        matches = Boolean(row && `${row.address} ${row.zone} ${row.territory} ${row.book_label}`.toLocaleLowerCase("it").includes(term));
      }
      node.classList.toggle("hidden", !(same && matches));
    });
  };
  filter.addEventListener("change", applyFilters);
  search.addEventListener("input", applyFilters);
  document.querySelectorAll(".address-point").forEach((node) => {
    const show = () => {
      const row = data.find((item) => item.key === node.dataset.key);
      if (!row) return;
      info.textContent = `${row.book_label} ${String(row.territory).padStart(3, "0")}\n${row.sequence}. ${row.address}\n${row.families} famiglie · ${row.zone || "Zona non indicata"}`;
    };
    node.addEventListener("click", show);
    node.addEventListener("focus", show);
  });
  applyTransform();
})();
