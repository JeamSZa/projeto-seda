// Smoke test do frontend sem dependências (node --test).
//
// Carrega os scripts reais listados em app.html, na mesma ordem, sobre um
// DOM mínimo e uma API falsa, e abre a tela de revisão de um documento.
// É o teste que teria pego o bug do `summaryHost` (variável `let` usada
// antes da declaração): `node --check` só valida sintaxe, não execução.
//
// Não substitui um teste em navegador de verdade (layout, CSS, cliques
// reais), mas garante que cada tela monta sem erro de JavaScript.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const frontendDir = join(dirname(fileURLToPath(import.meta.url)), "..");

class Node {
  constructor() {
    this.parentNode = null;
  }
}

class TextNode extends Node {
  constructor(text) {
    super();
    this.textContent = String(text);
  }
}

function matchesSelector(element, selector) {
  if (!(element instanceof Element)) return false;
  const parts = selector.trim().split(/\s+/);
  if (parts.length > 1) {
    if (!matchesSelector(element, parts.pop())) return false;
    let ancestor = element.parentNode;
    for (let index = parts.length - 1; index >= 0; index -= 1) {
      while (ancestor && !(ancestor instanceof Element && matchesSelector(ancestor, parts[index]))) {
        ancestor = ancestor.parentNode;
      }
      if (!ancestor) return false;
      ancestor = ancestor.parentNode;
    }
    return true;
  }
  const attr = selector.match(/\[([\w-]+)(?:="([^"]*)")?\]/);
  let base = selector.replace(/\[.*\]/, "");
  const pseudo = base.match(/:(first|last)-child$/);
  if (pseudo) {
    base = base.replace(/:(first|last)-child$/, "");
    const siblings = (element.parentNode?.children || [])
      .filter((child) => child instanceof Element);
    const expected = pseudo[1] === "first" ? siblings[0] : siblings[siblings.length - 1];
    if (element !== expected) return false;
  }
  if (attr) {
    const value = element.getAttribute(attr[1]);
    if (value === null) return false;
    if (attr[2] !== undefined && value !== attr[2]) return false;
  }
  if (!base) return true;
  if (base.startsWith(".")) return element.classList.contains(base.slice(1));
  if (base.startsWith("#")) return element.id === base.slice(1);
  const [tag, cls] = base.split(".");
  if (element.tagName !== tag.toUpperCase()) return false;
  return !cls || element.classList.contains(cls);
}

class Element extends Node {
  constructor(tag) {
    super();
    this.tagName = String(tag).toUpperCase();
    this.children = [];
    this.attributes = new Map();
    this.dataset = {};
    this.style = {};
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.checked = false;
    this.id = "";
    this._className = "";
    this._text = "";
    this._listeners = new Map();
    const self = this;
    this.classList = {
      add(...names) {
        const set = new Set(self._className.split(/\s+/).filter(Boolean));
        names.forEach((name) => set.add(name));
        self._className = [...set].join(" ");
      },
      remove(...names) {
        const set = new Set(self._className.split(/\s+/).filter(Boolean));
        names.forEach((name) => set.delete(name));
        self._className = [...set].join(" ");
      },
      toggle(name, force) {
        const has = this.contains(name);
        if (force === true || (force === undefined && !has)) this.add(name);
        else this.remove(name);
        return this.contains(name);
      },
      contains(name) {
        return self._className.split(/\s+/).includes(name);
      },
    };
  }

  get className() { return this._className; }
  set className(value) { this._className = String(value || ""); }

  get textContent() {
    return this._text + this.children.map((child) => child.textContent).join("");
  }
  set textContent(value) {
    this._text = String(value ?? "");
    this.children = [];
  }

  appendChild(child) {
    child.parentNode = this;
    this.children.push(child);
    return child;
  }

  append(...children) {
    children.flat(Infinity).forEach((child) => {
      if (child === null || child === undefined || child === false) return;
      this.appendChild(child instanceof Node ? child : new TextNode(child));
    });
  }

  select() {}
  checkValidity() { return true; }

  replaceChildren(...children) {
    this._text = "";
    this.children = [];
    children.flat(Infinity).forEach((child) => {
      if (child === null || child === undefined || child === false) return;
      this.appendChild(child instanceof Node ? child : new TextNode(child));
    });
  }

  remove() {
    if (!this.parentNode) return;
    this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
    this.parentNode = null;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
    if (name === "id") this.id = String(value);
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-(\w)/g, (_, ch) => ch.toUpperCase());
      this.dataset[key] = String(value);
    }
  }
  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  removeAttribute(name) { this.attributes.delete(name); }

  addEventListener(type, handler) {
    if (!this._listeners.has(type)) this._listeners.set(type, []);
    this._listeners.get(type).push(handler);
  }
  removeEventListener(type, handler) {
    const list = this._listeners.get(type) || [];
    this._listeners.set(type, list.filter((item) => item !== handler));
  }
  dispatch(type, event = {}) {
    (this._listeners.get(type) || []).forEach((handler) => handler({
      target: this,
      preventDefault() {},
      stopPropagation() {},
      ...event,
    }));
  }
  click() { this.dispatch("click"); }
  focus() {}
  scrollIntoView() {}

  contains(other) {
    let node = other;
    while (node) {
      if (node === this) return true;
      node = node.parentNode;
    }
    return false;
  }
  closest(selector) {
    let node = this;
    while (node) {
      if (matchesSelector(node, selector)) return node;
      node = node.parentNode;
    }
    return null;
  }
  querySelectorAll(selector) {
    const found = [];
    const walk = (node) => {
      node.children.forEach((child) => {
        if (matchesSelector(child, selector)) found.push(child);
        if (child instanceof Element) walk(child);
      });
    };
    walk(this);
    return found;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
}

function buildDocument() {
  const html = readFileSync(join(frontendDir, "app.html"), "utf8");
  const byId = new Map();
  const roots = [];
  for (const match of html.matchAll(/id="([^"]+)"/g)) {
    if (byId.has(match[1])) continue;
    const element = new Element("div");
    element.id = match[1];
    element.setAttribute("id", match[1]);
    byId.set(match[1], element);
    roots.push(element);
  }
  // Links de navegação e o bloco do motor na sidebar.
  const navLinks = [];
  for (const match of html.matchAll(/class="nav-link"[^>]*data-route="([^"]+)"/g)) {
    const link = new Element("a");
    link.className = "nav-link";
    link.setAttribute("data-route", match[1]);
    navLinks.push(link);
    roots.push(link);
  }
  const engine = byId.get("sidebarEngine");
  engine.appendChild(new Element("strong"));
  engine.appendChild(new Element("small"));
  byId.get("notificationPanel").hidden = true;

  const documentListeners = new Map();
  return {
    title: "",
    activeElement: null,
    getElementById(id) {
      if (byId.has(id)) return byId.get(id);
      for (const root of roots) {
        const found = root.querySelector(`#${id}`);
        if (found) return found;
      }
      return null;
    },
    createElement: (tag) => new Element(tag),
    createElementNS: (_ns, tag) => new Element(tag),
    createTextNode: (text) => new TextNode(text),
    querySelectorAll(selector) {
      const found = [];
      roots.forEach((root) => {
        if (matchesSelector(root, selector)) found.push(root);
        found.push(...root.querySelectorAll(selector));
      });
      return found;
    },
    querySelector(selector) {
      return this.querySelectorAll(selector)[0] || null;
    },
    addEventListener(type, handler) {
      if (!documentListeners.has(type)) documentListeners.set(type, []);
      documentListeners.get(type).push(handler);
    },
    removeEventListener() {},
    _byId: byId,
  };
}

function memoryStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: (key) => map.delete(key),
  };
}

const USER = {
  id: 1,
  name: "Usuário Teste",
  email: "teste@exemplo.local",
  role: "super_admin",
  must_change_password: false,
};

const DOCUMENT = {
  id: "doc1",
  filename: "extrato-exemplo.pdf",
  status: "review",
  version: 1,
  page_count: 1,
  document_type: "extrato_bancario",
  extraction_mode: "custom",
  requested_columns: ["Data", "Lançamento", "Valor (R$)", "Saldo (R$)"],
  row_layout: "multiple",
  extraction_source: "gemini",
  fields: [
    {
      key: "lancamentos",
      label: "Lançamentos",
      confidence: 0.35,
      source_snippet: null,
      row_meta: [
        { confidence: 0.98, source_snippet: "02/09/2013 Saldo anterior 8.694,57" },
        { confidence: 0.35, source_snippet: "03/09/2013 Pagamento -100,00" },
      ],
      value: [
        { Data: "02/09/2013", "Lançamento": "Saldo anterior", "Valor (R$)": "", "Saldo (R$)": "8.694,57" },
        { Data: "03/09/2013", "Lançamento": "Pagamento", "Valor (R$)": "-100,00", "Saldo (R$)": "8.594,57" },
      ],
    },
    { key: "cliente", label: "Cliente", confidence: 0.95, value: "EMPRESA EXEMPLO LTDA" },
  ],
};

function fakeFetch(url, options, hash) {
  const path = new URL(url).pathname;
  const json = (payload) => ({
    ok: true,
    status: 200,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => payload,
    text: async () => JSON.stringify(payload),
    blob: async () => new Blob(["x"], { type: "image/png" }),
  });
  if (path === "/auth/me") return Promise.resolve(json(USER));
  if (path === "/system/status") {
    return Promise.resolve(json({
      gemini_configured: true,
      data_tier: "free",
      free_tier_confirmation_required: true,
      model: "gemini-3.5-flash-lite",
      tesseract: { available: true },
    }));
  }
  if (path === "/dashboard/summary") return Promise.resolve(json({ counts: { review: 1 } }));
  if (path === "/notifications") return Promise.resolve(json([]));
  if (path === "/notifications/unread-count") return Promise.resolve(json({ count: 0 }));
  if (path === "/templates") return Promise.resolve(json([]));
  if (path === "/documents") {
    const documents = [
      { id: "doc1", filename: "extrato-exemplo.pdf", status: "review", uploaded_at: "2026-12-16T10:00:00" },
      { id: "doc2", filename: "nota.pdf", status: "approved", uploaded_at: "2026-12-16T10:01:00" },
    ];
    if (hash === "#extracoes") {
      documents.push({
        id: "doc-corrupt",
        filename: "corrompido.pdf",
        status: "review",
        uploaded_at: "2026-12-16T10:02:00",
        fields_error: "Os campos deste documento estão corrompidos.",
      });
    }
    return Promise.resolve(json(documents));
  }
  if (path === "/documents/doc1") return Promise.resolve(json(DOCUMENT));
  if (path === "/documents/doc1/pages/1/image") {
    return Promise.resolve({
      ok: true,
      status: 200,
      headers: new Headers({ "content-type": "image/png" }),
      json: async () => null,
      text: async () => "",
      blob: async () => new Blob(["png"], { type: "image/png" }),
    });
  }
  return Promise.resolve({
    ok: false,
    status: 404,
    headers: new Headers({ "content-type": "application/json" }),
    json: async () => ({ detail: `Rota falsa não mapeada: ${path}` }),
    text: async () => "",
    blob: async () => new Blob([]),
  });
}

async function bootApp(hash) {
  const document = buildDocument();
  const windowListeners = new Map();
  const sandbox = {
    console,
    document,
    Node,
    Element,
    Headers,
    Blob,
    FormData,
    URL,
    URLSearchParams,
    crypto,
    navigator: { clipboard: { writeText: async () => {} } },
    sessionStorage: memoryStorage({
      seda_access_token: "token-de-teste",
      seda_user: JSON.stringify(USER),
    }),
    localStorage: memoryStorage(),
    location: {
      hash,
      pathname: "/app.html",
      origin: "http://127.0.0.1:8000",
      protocol: "http:",
      hostname: "127.0.0.1",
      port: "8000",
      replace() {},
    },
    history: { replaceState() {} },
    fetch: (url, options) => fakeFetch(url, options, hash),
    setTimeout,
    clearTimeout,
    innerWidth: 1280,
    addEventListener(type, handler) {
      if (!windowListeners.has(type)) windowListeners.set(type, []);
      windowListeners.get(type).push(handler);
    },
    removeEventListener() {},
    open() {},
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);

  const html = readFileSync(join(frontendDir, "app.html"), "utf8");
  const scripts = [...html.matchAll(/<script src="\.\/js\/([^"]+)"><\/script>/g)]
    .map((match) => match[1]);
  assert.ok(scripts.length >= 3, "app.html deve listar os scripts");
  for (const script of scripts) {
    const code = readFileSync(join(frontendDir, "js", script), "utf8");
    vm.runInContext(code, sandbox, { filename: script });
  }
  // Deixa as promises da inicialização (me, status, rota) assentarem.
  for (let i = 0; i < 20; i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
  return { sandbox, document, view: document.getElementById("view") };
}

test("tela de revisão abre e monta a tabela editável", async () => {
  const { view } = await bootApp("#revisar?id=doc1");
  const text = view.textContent;
  assert.match(text, /Confira os dados/);
  assert.match(text, /Documento 1 de 2/);
  assert.match(text, /Falta 1 item para conferir/);
  assert.match(text, /Ir para o próximo item pendente/);
  const values = [...view.querySelectorAll("input"), ...view.querySelectorAll("textarea")]
    .map((input) => input.value);
  assert.ok(values.includes("Lançamentos"), "rótulo da tabela editável");
  assert.ok(values.includes("EMPRESA EXEMPLO LTDA"), "valor do campo cliente");
  assert.ok(values.includes("8.694,57"), "célula da tabela de lançamentos");
  assert.match(text, /Aprovar e ir para o próximo/);
  assert.match(text, /35%/);
  assert.match(text, /Conferi este item/);
  assert.match(text, /1 linha precisa de conferência/);
  assert.doesNotMatch(text, /Algo não carregou/);
});

test("tela de nova extração abre", async () => {
  const { view } = await bootApp("#nova");
  assert.doesNotMatch(view.textContent, /Algo não carregou/);
  assert.match(view.textContent, /O que você está enviando\?/);
  assert.match(view.textContent, /Deixar o sistema decidir/);
  assert.match(view.textContent, /Formato da empresa/);
  assert.match(view.textContent, /Extrair e revisar/);
  assert.match(view.textContent, /Meu PDF tem senha/);
});

test("extrações com campos corrompidos exibem erro e bloqueiam a revisão", async () => {
  const { view } = await bootApp("#extracoes");
  const corruptedRow = view.querySelectorAll("tr")
    .find((row) => row.textContent.includes("corrompido.pdf"));
  assert.ok(corruptedRow, "o documento corrompido continua visível para gestão");
  assert.ok(corruptedRow.querySelector(".alert-danger"), "o erro deve ser destacado");
  assert.match(corruptedRow.textContent, /Os campos deste documento estão corrompidos/);
  assert.equal(corruptedRow.querySelectorAll("a").length, 0, "não deve oferecer revisão indisponível");
});

test("todas as telas estão registradas", async () => {
  const { sandbox } = await bootApp("#extracoes");
  for (const name of [
    "renderNova", "renderExtracoes", "renderRevisar", "renderModelos",
    "renderEquipe", "renderHistorico", "renderConfiguracoes",
  ]) {
    assert.equal(typeof sandbox.SedaScreens[name], "function", name);
  }
});
