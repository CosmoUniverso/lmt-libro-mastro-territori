(() => {
  const root = document.getElementById("swagger-ui");
  const tokenInput = document.getElementById("swagger-token");
  const authorizeButton = document.getElementById("swagger-authorize");
  const clearButton = document.getElementById("swagger-clear");
  if (!root) return;
  const state = {token: sessionStorage.getItem("lmt-api-token") || ""};
  if (tokenInput) tokenInput.value = state.token;
  const setAuthState = () => {
    authorizeButton?.classList.toggle("auth-ok", Boolean(state.token));
    if (authorizeButton) authorizeButton.textContent = state.token ? "Autorizzato" : "Authorize";
  };
  authorizeButton?.addEventListener("click", () => {
    state.token = (tokenInput?.value || "").trim().replace(/^Bearer\s+/i, "");
    if (state.token) sessionStorage.setItem("lmt-api-token", state.token);
    else sessionStorage.removeItem("lmt-api-token");
    setAuthState();
  });
  clearButton?.addEventListener("click", () => {
    state.token = "";
    if (tokenInput) tokenInput.value = "";
    sessionStorage.removeItem("lmt-api-token");
    setAuthState();
  });
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>'"]/g, (char) => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[char]));
  const pretty = (value) => JSON.stringify(value, null, 2);
  const resolveRef = (schema, document) => {
    if (!schema || !schema.$ref) return schema || {};
    return schema.$ref.split("/").slice(1).reduce((node, part) => node?.[part], document) || schema;
  };
  const exampleForSchema = (schema, document, depth = 0) => {
    schema = resolveRef(schema, document);
    if (depth > 5) return null;
    if (schema.example !== undefined) return schema.example;
    if (schema.default !== undefined) return schema.default;
    if (schema.enum) return schema.enum[0];
    if (schema.type === "array") return [exampleForSchema(schema.items || {}, document, depth + 1)];
    if (schema.type === "object" || schema.properties) {
      return Object.fromEntries(Object.entries(schema.properties || {}).map(([key, value]) => [key, exampleForSchema(value, document, depth + 1)]));
    }
    if (schema.type === "integer" || schema.type === "number") return 0;
    if (schema.type === "boolean") return false;
    return "string";
  };
  const renderOperation = (method, path, operation, document) => {
    const roles = operation["x-required-roles"] || [];
    const bodySchema = operation.requestBody?.content?.["application/json"]?.schema;
    const bodyExample = bodySchema ? exampleForSchema(bodySchema, document) : null;
    const params = operation.parameters || [];
    const responseCodes = Object.keys(operation.responses || {});
    const id = `op-${method}-${path}`.replace(/[^a-z0-9_-]/gi, "-");
    return `<details class="operation ${method}">
      <summary><span class="method">${escapeHtml(method)}</span><span class="path">${escapeHtml(path)}</span><span class="summary">${escapeHtml(operation.summary || operation.description || "")}</span></summary>
      <div class="operation-body">
        ${operation.description ? `<p>${escapeHtml(operation.description)}</p>` : ""}
        ${roles.length ? `<p><span class="roles">Ruoli: ${escapeHtml(roles.join(", "))}</span></p>` : ""}
        <div class="grid">
          <section class="panel"><h3>Richiesta</h3>
            ${params.length ? `<div class="schema">${escapeHtml(pretty(params.map((param) => ({name:param.name,in:param.in,required:param.required||false,schema:param.schema}))))}</div>` : `<p>Nessun parametro dichiarato.</p>`}
            ${bodySchema ? `<label>Corpo JSON<textarea id="${id}-body">${escapeHtml(pretty(bodyExample))}</textarea></label>` : ""}
            <button class="execute" data-method="${escapeHtml(method.toUpperCase())}" data-path="${escapeHtml(path)}" data-body-id="${bodySchema ? `${id}-body` : ""}">Esegui richiesta</button>
          </section>
          <section class="panel"><h3>Risposte</h3><div class="schema">${escapeHtml(pretty(responseCodes))}</div><div id="${id}-response" class="response"></div></section>
        </div>
      </div>
    </details>`;
  };
  const execute = async (button) => {
    const method = button.dataset.method;
    let path = button.dataset.path;
    const params = [...path.matchAll(/\{([^}]+)\}/g)].map((match) => match[1]);
    for (const name of params) {
      const value = window.prompt(`Valore per ${name}`);
      if (value === null) return;
      path = path.replace(`{${name}}`, encodeURIComponent(value));
    }
    const headers = {Accept: "application/json"};
    if (state.token) headers.Authorization = `Bearer ${state.token}`;
    const options = {method, headers};
    const bodyId = button.dataset.bodyId;
    if (bodyId) {
      try {
        options.body = JSON.stringify(JSON.parse(document.getElementById(bodyId).value));
        headers["Content-Type"] = "application/json";
      } catch (error) {
        window.alert(`JSON non valido: ${error.message}`);
        return;
      }
    }
    const responseId = button.closest(".operation").querySelector(".response").id;
    const output = document.getElementById(responseId);
    output.innerHTML = "<p>Richiesta in corso…</p>";
    try {
      const response = await fetch(path, options);
      const text = await response.text();
      let payload = text;
      try { payload = JSON.parse(text); } catch (_) {}
      output.innerHTML = `<p><strong>HTTP ${response.status}</strong></p><pre>${escapeHtml(typeof payload === "string" ? payload : pretty(payload))}</pre>`;
    } catch (error) {
      output.innerHTML = `<p class="error">${escapeHtml(error.message)}</p>`;
    }
  };
  fetch("/api/openapi.json", {headers:{Accept:"application/json"}})
    .then((response) => { if (!response.ok) throw new Error(`HTTP ${response.status}`); return response.json(); })
    .then((document) => {
      const tags = new Map();
      Object.entries(document.paths || {}).forEach(([path, methods]) => {
        Object.entries(methods).forEach(([method, operation]) => {
          if (!["get","post","put","patch","delete"].includes(method)) return;
          const tag = operation.tags?.[0] || "API";
          if (!tags.has(tag)) tags.set(tag, []);
          tags.get(tag).push({method, path, operation});
        });
      });
      root.innerHTML = `<section class="swagger-title"><span class="swagger-status">OpenAPI ${escapeHtml(document.openapi)}</span><h1>${escapeHtml(document.info?.title || "LMT API")}</h1><p>Versione ${escapeHtml(document.info?.version || "")}</p><p>${escapeHtml(document.info?.description || "")}</p></section>` +
        [...tags.entries()].map(([tag, operations]) => `<section class="swagger-tag"><h2>${escapeHtml(tag)}</h2>${operations.map((item) => renderOperation(item.method, item.path, item.operation, document)).join("")}</section>`).join("");
      root.querySelectorAll(".execute").forEach((button) => button.addEventListener("click", () => execute(button)));
    })
    .catch((error) => { root.innerHTML = `<p class="error">Impossibile caricare OpenAPI: ${escapeHtml(error.message)}</p>`; });
  setAuthState();
})();
