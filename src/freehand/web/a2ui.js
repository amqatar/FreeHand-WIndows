/* A2UI v1.0 (https://a2ui.org): a model describes a surface as JSON, and this file draws a safe subset of the basic
   catalog. The JSON is data: nothing in it is run, and model text only ever reaches the page through textContent. */

const A2UI_MAX_BYTES = 64 * 1024, A2UI_MAX_COMPONENTS = 200, A2UI_MAX_DEPTH = 12;
const A2UI_MESSAGES = ["createSurface", "updateComponents", "updateDataModel", "deleteSurface"];
// A pointer segment that would reach the prototype chain is never followed, read or written.
const A2UI_FORBIDDEN = new Set(["__proto__", "constructor", "prototype"]);
const a2uiOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
const a2uiIsObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);

// The ids a component names as its children, in any of the shapes the catalog uses.
function a2uiChildIds(component) {
  const ids = [];
  const add = (value) => { if (typeof value === "string") ids.push(value); };
  if (Array.isArray(component.children)) component.children.forEach(add);
  else if (a2uiIsObject(component.children)) add(component.children.componentId);
  add(component.child);
  add(component.trigger);
  add(component.content);
  if (Array.isArray(component.tabs)) component.tabs.forEach((tab) => a2uiIsObject(tab) && add(tab.child));
  return ids;
}

// How deep the tree under "root" goes; a cycle stops the walk where it closes (the renderer shows it as a gap).
function a2uiDepth(components) {
  const byId = new Map(components.filter((c) => a2uiIsObject(c) && typeof c.id === "string").map((c) => [c.id, c]));
  // Each component is measured once: a tree that shares children (two parents, one child, many levels) would
  // otherwise be walked once per path, which grows without bound. The step cap is a second guard.
  const memo = new Map();
  let steps = 0;
  const walk = (id, path) => {
    if (memo.has(id)) return memo.get(id);
    const component = byId.get(id);
    if (!component || path.has(id)) return 0;
    if (++steps > 4 * A2UI_MAX_COMPONENTS) return A2UI_MAX_DEPTH + 1;
    path.add(id);
    const deepest = Math.max(0, ...a2uiChildIds(component).map((child) => walk(child, path)));
    path.delete(id);
    memo.set(id, 1 + deepest);
    return 1 + deepest;
  };
  return walk("root", new Set());
}

// The messages in a block, or null when the block is not usable A2UI: the block then stays an ordinary code block.
function a2uiParse(text) {
  const source = String(text).trim();
  if (!source || source.length > A2UI_MAX_BYTES || new Blob([source]).size > A2UI_MAX_BYTES) return null;
  let parsed;
  try { parsed = JSON.parse(source); } catch {
    try {
      parsed = source.split("\n").filter((line) => line.trim()).map((line) => JSON.parse(line));
    } catch { return null; }
  }
  const messages = Array.isArray(parsed) ? parsed : [parsed];
  if (!messages.length) return null;
  let count = 0;
  for (const message of messages) {
    if (!a2uiIsObject(message) || message.version !== "1.0") return null;
    const keys = A2UI_MESSAGES.filter((key) => a2uiOwn(message, key));
    if (keys.length !== 1 || !a2uiIsObject(message[keys[0]])) return null;
    const body = message[keys[0]];
    if (typeof body.surfaceId !== "string") return null;
    if (body.components !== undefined) {
      if (!Array.isArray(body.components)) return null;
      count += body.components.length;
      if (count > A2UI_MAX_COMPONENTS || a2uiDepth(body.components) > A2UI_MAX_DEPTH) return null;
    }
  }
  return { messages };
}

// The key to use on `node`, or null when refused. An array takes an index or "-" (append, as JSON Patch has it),
// and a small one: "length" or a huge index would make a sparse array that a list then walks for ever.
function a2uiKey(node, key) {
  if (!Array.isArray(node)) return key;
  if (key === "-") return String(node.length);
  return /^(0|[1-9]\d{0,3})$/.test(key) ? key : null;
}

function a2uiSegments(path) {
  if (typeof path !== "string" || (path !== "" && !path.startsWith("/"))) return null;
  const parts = path === "" || path === "/" ? []
    : path.slice(1).split("/").map((s) => s.replace(/~1/g, "/").replace(/~0/g, "~"));
  return parts.some((part) => A2UI_FORBIDDEN.has(part)) ? null : parts;
}

// Surfaces by id: their components and their data. Paths are JSON Pointers (RFC 6901); inside a list template a path
// without a leading slash is relative to the item (`scope`, the item's absolute pointer).
function a2uiStore() {
  const surfaces = new Map();
  const surface = (id) => {
    if (!surfaces.has(id)) surfaces.set(id, { components: new Map(), data: {} });
    return surfaces.get(id);
  };
  const resolve = (path, scope) => {
    if (typeof path !== "string") return null;
    return a2uiSegments(path.startsWith("/") || !scope ? path : `${scope}/${path}`);
  };
  function read(surfaceId, path, scope = "") {
    const parts = resolve(path, scope);
    if (!parts || !surfaces.has(surfaceId)) return undefined;
    let node = surfaces.get(surfaceId).data;
    for (const part of parts) {
      if (node === null || typeof node !== "object" || !a2uiOwn(node, part)) return undefined;
      node = node[part];
    }
    return node;
  }
  function write(surfaceId, path, value, scope = "") {
    const parts = resolve(path, scope);
    if (!parts || !surfaces.has(surfaceId)) return false;
    const target = surfaces.get(surfaceId);
    if (!parts.length) { target.data = a2uiIsObject(value) ? value : {}; return true; }
    let node = target.data;
    for (let i = 0; i < parts.length - 1; i++) {
      const key = a2uiKey(node, parts[i]);
      if (key === null) return false;
      if (node[key] === null || typeof node[key] !== "object" || !a2uiOwn(node, key)) {
        node[key] = /^(\d+|-)$/.test(parts[i + 1]) ? [] : {};
      }
      node = node[key];
    }
    const last = a2uiKey(node, parts[parts.length - 1]);
    if (last === null) return false;
    if (value !== null) node[last] = value;
    else if (Array.isArray(node)) node.splice(Number(last), 1);
    else delete node[last];
    return true;
  }
  function apply(message) {
    const [kind] = A2UI_MESSAGES.filter((key) => a2uiOwn(message, key));
    const body = message[kind];
    if (kind === "deleteSurface") { surfaces.delete(body.surfaceId); return; }
    if (kind === "createSurface") surfaces.delete(body.surfaceId);
    const target = surface(body.surfaceId);
    for (const component of body.components || []) {
      if (a2uiIsObject(component) && typeof component.id === "string") target.components.set(component.id, component);
    }
    if (kind === "createSurface" && a2uiIsObject(body.dataModel)) target.data = body.dataModel;
    if (kind === "updateDataModel") {
      write(body.surfaceId, body.path ?? "/", body.value === undefined ? null : body.value);
    }
  }
  return { surfaces, read, write, apply };
}

// ---- drawing ---------------------------------------------------------------------------------------------------
const A2UI_MAX_NODES = 2000;
// Icons are small strokes drawn here, not fetched: no request is made and the model cannot add one.
const A2UI_ICONS = {
  check: "M5 12.5l4.5 4.5L19 7.5", close: "M6 6l12 12M18 6L6 18", add: "M12 5v14M5 12h14",
  arrowForward: "M5 12h14M13 6l6 6-6 6", arrowBack: "M19 12H5M11 6l-6 6 6 6",
  star: "M12 4l2.5 5.2 5.5.8-4 4 1 5.6-5-2.7-5 2.7 1-5.6-4-4 5.5-.8z",
  home: "M4 11l8-7 8 7M6 10v10h12V10", search: "M10.5 4a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM16 16l4.5 4.5",
  mail: "M4 6h16v12H4zM4 7l8 6 8-6", person: "M12 4a4 4 0 100 8 4 4 0 000-8zM5 20c0-4 3-6 7-6s7 2 7 6",
  info: "M12 3a9 9 0 100 18 9 9 0 000-18zM12 11v6M12 7.5v.5",
  warning: "M12 4l9 16H3zM12 10v4.5M12 17v.5",
  error: "M12 3a9 9 0 100 18 9 9 0 000-18zM12 7.5v6M12 16.5v.5",
  help: "M12 3a9 9 0 100 18 9 9 0 000-18zM9.5 9.5a2.5 2.5 0 114 2c-1 .7-1.5 1.2-1.5 2.5M12 17v.5",
  delete: "M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13", edit: "M4 20l1-4L16 5l3 3L8 19zM14 7l3 3",
  settings: "M12 9a3 3 0 100 6 3 3 0 000-6zM12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1"
    + "M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1",
};
const A2UI_FALLBACK_ICON = "M12 8a4 4 0 100 8 4 4 0 000-8z";

// An image the page may show: inline data, or a path on this page. A remote address is not loaded (the page's own
// security policy forbids it too), so a reply cannot make the window call out.
function a2uiImageUrl(url) {
  if (typeof url !== "string") return "";
  if (/^data:image\/(png|jpe?g|gif|webp|svg\+xml|avif);/i.test(url)) return url;
  // a backslash or a control character can turn "/\host" into "//host" once the browser has read it
  if (/[\\\u0000-\u001f\u007f]/.test(url)) return "";
  return /^\/(?!\/)/.test(url) || /^\.\.?\//.test(url) ? url : "";
}

// Draws the surfaces of `messages` into `host`. options.onAction(event) is called for a button; it may return a
// promise, and a rejection gives the surface back its buttons. Returns {update(messages), setReadOnly(flag), store}.
function a2uiMount(host, messages, options = {}) {
  const store = a2uiStore();
  const views = new Map();                              // surface id -> { node, refreshers[], controls[] }
  let readOnly = Boolean(options.readOnly), radios = 0;
  host.classList.add("a2ui");

  const make = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const value = (sid, v, scope) => {
    if (!a2uiIsObject(v)) return v;
    if (typeof v["@path"] === "string") return store.read(sid, v["@path"], scope);
    if (v["@call"] === "formatString" && a2uiIsObject(v.args)) {
      const template = value(sid, v.args.value, scope);
      return typeof template === "string"
        ? template.replace(/\$\{([^}]*)\}/g, (_, path) => String(store.read(sid, path.trim(), scope) ?? "")) : "";
    }
    return undefined;
  };
  // Only a string, number or boolean is text; an object would be turned into one by whatever it carries.
  const str = (got) => (["string", "number", "boolean"].includes(typeof got) ? String(got) : "");
  const text = (sid, v, scope) => str(value(sid, v, scope));
  const resolveDeep = (sid, v, scope) => {
    if (Array.isArray(v)) return v.map((item) => resolveDeep(sid, item, scope));
    if (!a2uiIsObject(v) || "@path" in v || "@call" in v) return value(sid, v, scope);
    return Object.fromEntries(Object.entries(v).map(([k, item]) => [k, resolveDeep(sid, item, scope)]));
  };
  const placeholder = (name) => make("span", "a2ui-unknown", `(${name})`);

  function drawSurface(sid) {
    const view = views.get(sid) || { node: make("section", "a2ui-surface"), refreshers: [], controls: [] };
    if (!views.has(sid)) { view.node.dataset.surfaceId = sid; views.set(sid, view); host.append(view.node); }
    view.refreshers = [];
    view.controls = [];
    const budget = { nodes: 0 };
    view.node.replaceChildren(draw(sid, view, "root", "", new Set(), budget));
    refresh(sid);
  }
  function refresh(sid) {
    views.get(sid)?.refreshers.forEach((run) => {
      try { run(); } catch { /* one odd value must not stop the other bindings */ }
    });
  }

  function control(view, node) { view.controls.push(node); node.disabled = readOnly; return node; }
  function bound(sid, view, v, scope, read, apply) {    // a node that follows a value in the data model
    view.refreshers.push(() => apply(read(value(sid, v, scope))));
  }
  function setBound(sid, v, scope, next) {
    if (a2uiIsObject(v) && typeof v["@path"] === "string") { store.write(sid, v["@path"], next, scope); refresh(sid); }
  }

  function children(sid, view, component, scope, seen, budget) {
    const list = component.children, nodes = [];
    if (Array.isArray(list)) {
      for (const id of list) nodes.push(draw(sid, view, id, scope, seen, budget));
    } else if (a2uiIsObject(list) && typeof list.path === "string" && typeof list.componentId === "string") {
      const base = a2uiSegments(list.path.startsWith("/") || !scope ? list.path : `${scope}/${list.path}`);
      const items = base && store.read(sid, list.path, scope);
      const keys = Array.isArray(items)
        ? Array.from({ length: Math.min(items.length, A2UI_MAX_COMPONENTS) }, (_, i) => String(i))
        : a2uiIsObject(items) ? Object.keys(items).slice(0, A2UI_MAX_COMPONENTS) : [];
      const pointer = (key) => `/${[...base, key].map((s) => s.replace(/~/g, "~0").replace(/\//g, "~1")).join("/")}`;
      for (const key of keys) {
        nodes.push(draw(sid, view, list.componentId, pointer(key), seen, budget));
      }
    }
    return nodes;
  }

  function draw(sid, view, id, scope, seen, budget) {
    const component = store.surfaces.get(sid)?.components.get(id);
    if (!component) return placeholder("missing");
    if (seen.has(id) || ++budget.nodes > A2UI_MAX_NODES) return placeholder("too deep");
    seen.add(id);
    try {
      return build(sid, view, component, scope, seen, budget);
    } catch {
      return placeholder(String(component.component));
    } finally {
      seen.delete(id);
    }
  }

  function build(sid, view, component, scope, seen, budget) {
    const kind = component.component, sub = (child) => draw(sid, view, child, scope, seen, budget);
    let node;
    switch (kind) {
      case "Text": {
        node = make("span", `a2ui-text ${component.variant === "caption" ? "caption" : "body"}`);
        bound(sid, view, component.text, scope, (got) => got, (got) => {
          const raw = str(got), head = /^(#{1,3})\s+/.exec(raw);
          node.textContent = head ? raw.slice(head[0].length) : raw;
          node.dataset.level = head ? head[1].length : "";
        });
        break;
      }
      case "Row": case "Column": case "List": {
        const row = kind === "Row" || (kind === "List" && component.direction === "horizontal");
        node = make("div", `a2ui-${row ? "row" : "col"}${kind === "List" ? " a2ui-list" : ""}`);
        if (kind !== "List" && /^[a-zA-Z]+$/.test(String(component.justify || ""))) {
          node.dataset.justify = component.justify;
        }
        if (/^[a-zA-Z]+$/.test(String(component.align || ""))) node.dataset.align = component.align;
        node.append(...children(sid, view, component, scope, seen, budget));
        break;
      }
      case "Card":
        node = make("div", "a2ui-card");
        node.append(sub(component.child));
        break;
      case "Divider":
        node = make("hr", `a2ui-divider${component.axis === "vertical" ? " vertical" : ""}`);
        break;
      case "Button": return button(sid, view, component, scope, sub);
      case "TextField": node = field(sid, view, component, scope); break;
      case "CheckBox": node = checkbox(sid, view, component, scope); break;
      case "ChoicePicker": node = picker(sid, view, component, scope); break;
      case "Slider": node = slider(sid, view, component, scope); break;
      case "Tabs": node = tabs(sid, component, sub); break;
      case "Image": node = image(sid, component, scope); break;
      case "Icon": node = icon(sid, component, scope); break;
      default: return placeholder(String(kind));
    }
    const weight = Number(component.weight);
    if (Number.isFinite(weight) && weight > 0) node.style.flexGrow = String(Math.min(weight, 12));
    return node;
  }

  function button(sid, view, component, scope, sub) {
    const action = component.action, call = a2uiIsObject(action) ? action.functionCall : null;
    const look = `a2ui-button ${["primary", "borderless"].includes(component.variant) ? component.variant : "default"}`;
    // A link only opens a page, so it stays usable after the surface has been answered.
    const node = a2uiIsObject(call) ? make("button", look) : control(view, make("button", look));
    node.type = "button";
    node.append(sub(component.child));
    const said = a2uiIsObject(action?.event) && action.event.userMessage !== undefined
      ? text(sid, action.event.userMessage, scope) : "";
    if (said) node.title = said;                       // what a click will say, before it is clicked
    node.addEventListener("click", () => {
      if (!a2uiIsObject(action) || (readOnly && !a2uiIsObject(call))) return;
      if (a2uiIsObject(call) && call["@call"] === "openUrl" && a2uiIsObject(call.args)) {
        const url = text(sid, call.args.url, scope);
        if (/^https?:\/\//i.test(url)) window.open(url, "_blank", "noopener,noreferrer");
        return;
      }
      const event = action.event;
      if (!a2uiIsObject(event) || typeof event.name !== "string") return;
      const message = { name: event.name, surfaceId: sid, sourceComponentId: component.id,
        context: resolveDeep(sid, a2uiIsObject(event.context) ? event.context : {}, scope) };
      const live = event.userMessage === undefined ? "" : text(sid, event.userMessage, scope);
      if (live) message.userMessage = live;
      setReadOnly(true);
      Promise.resolve(options.onAction?.(message)).catch(() => setReadOnly(false));
    });
    return node;
  }

  function field(sid, view, component, scope) {
    const wrap = make("label", "a2ui-field");
    const long = component.variant === "longText";
    const input = control(view, make(long ? "textarea" : "input"));
    if (!long) input.type = { number: "number", obscured: "password" }[component.variant] || "text";
    if (long) input.rows = 4;
    if (typeof component.placeholder === "string") input.placeholder = component.placeholder;
    const label = make("span", "a2ui-label");
    bound(sid, view, component.label, scope, (got) => got, (got) => { label.textContent = str(got); });
    bound(sid, view, component.value, scope, (got) => got, (got) => {
      const next = str(got);
      if (input.value !== next) input.value = next;
    });
    input.addEventListener("input", () => setBound(sid, component.value, scope, input.value));
    wrap.append(label, input);
    return wrap;
  }

  function checkbox(sid, view, component, scope) {
    const wrap = make("label", "a2ui-check");
    const input = control(view, make("input"));
    input.type = "checkbox";
    const label = make("span", "a2ui-label");
    bound(sid, view, component.label, scope, (got) => got, (got) => { label.textContent = str(got); });
    bound(sid, view, component.value, scope, (got) => got, (got) => { input.checked = got === true; });
    input.addEventListener("change", () => setBound(sid, component.value, scope, input.checked));
    wrap.append(input, label);
    return wrap;
  }

  function picker(sid, view, component, scope) {
    const many = component.variant === "multipleSelection", group = `a2ui-pick-${++radios}`;
    const wrap = make("fieldset", `a2ui-picker${component.displayStyle === "chips" ? " chips" : ""}`);
    if (component.label !== undefined) wrap.append(make("legend", "a2ui-label", text(sid, component.label, scope)));
    const inputs = [];
    for (const option of Array.isArray(component.options) ? component.options : []) {
      if (!a2uiIsObject(option) || typeof option.value !== "string") continue;
      const item = make("label", "a2ui-option");
      const input = control(view, make("input"));
      input.type = many ? "checkbox" : "radio";
      if (!many) input.name = group;
      input.value = option.value;
      input.addEventListener("change", () => {
        const chosen = many ? inputs.filter((i) => i.checked).map((i) => i.value) : [input.value];
        setBound(sid, component.value, scope, chosen);
      });
      inputs.push(input);
      item.append(input, make("span", "", text(sid, option.label, scope)));
      wrap.append(item);
    }
    bound(sid, view, component.value, scope, (got) => got, (got) => {
      const chosen = Array.isArray(got) ? got : typeof got === "string" ? [got] : [];
      inputs.forEach((input) => { input.checked = chosen.includes(input.value); });
    });
    return wrap;
  }

  function slider(sid, view, component, scope) {
    const wrap = make("label", "a2ui-field a2ui-slider");
    const min = Number(component.min ?? 0), max = Number(component.max), input = control(view, make("input"));
    const shown = make("output", "a2ui-slider-value");
    input.type = "range";
    input.min = String(Number.isFinite(min) ? min : 0);
    input.max = String(Number.isFinite(max) ? max : 100);
    if (Number(component.steps) > 0 && Number.isFinite(max - min)) {
      input.step = String((max - min) / Number(component.steps));
    }
    const label = make("span", "a2ui-label");
    if (component.label !== undefined) label.textContent = text(sid, component.label, scope);
    bound(sid, view, component.value, scope, (got) => got, (got) => {
      const next = Number(got);
      if (Number.isFinite(next)) input.value = String(next);
      shown.textContent = input.value;
    });
    input.addEventListener("input", () => {
      shown.textContent = input.value;
      setBound(sid, component.value, scope, Number(input.value));
    });
    wrap.append(label, input, shown);
    return wrap;
  }

  function tabs(sid, component, sub) {
    const wrap = make("div", "a2ui-tabs"), bar = make("div", "a2ui-tablist"), panels = [], buttons = [];
    bar.setAttribute("role", "tablist");
    const items = Array.isArray(component.tabs) ? component.tabs.filter((tab) => a2uiIsObject(tab)) : [];
    const select = (index, focus) => {
      buttons.forEach((button, i) => {
        button.setAttribute("aria-selected", String(i === index));
        button.tabIndex = i === index ? 0 : -1;
        panels[i].hidden = i !== index;
      });
      if (focus) buttons[index].focus();
    };
    items.forEach((tab, i) => {
      const button = make("button", "a2ui-tab", text(sid, tab.title, ""));
      button.type = "button";
      button.setAttribute("role", "tab");
      button.addEventListener("click", () => select(i, false));
      button.addEventListener("keydown", (event) => {
        const next = { ArrowRight: (i + 1) % items.length, ArrowLeft: (i + items.length - 1) % items.length,
          Home: 0, End: items.length - 1 }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        select(next, true);
      });
      const panel = make("div", "a2ui-tabpanel");
      panel.setAttribute("role", "tabpanel");
      panel.append(sub(tab.child));
      buttons.push(button);
      panels.push(panel);
      bar.append(button);
    });
    wrap.append(bar, ...panels);
    if (items.length) select(0, false);
    return wrap;
  }

  function image(sid, component, scope) {
    const src = a2uiImageUrl(text(sid, component.url, scope)), alt = text(sid, component.description, scope);
    if (!src) return make("span", "a2ui-unknown", alt ? `(image: ${alt})` : "(image)");
    const variant = /^[a-zA-Z]+$/.test(String(component.variant || "")) ? component.variant : "";
    const node = make("img", `a2ui-image ${variant}`);
    node.src = src;
    node.alt = alt;
    node.referrerPolicy = "no-referrer";
    return node;
  }

  function icon(sid, component, scope) {
    const name = a2uiIsObject(component.name) ? "" : text(sid, component.name, scope);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const path = document.createElementNS(svg.namespaceURI, "path");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", "a2ui-icon");
    svg.setAttribute("aria-hidden", "true");
    path.setAttribute("d", a2uiOwn(A2UI_ICONS, name) ? A2UI_ICONS[name] : A2UI_FALLBACK_ICON);
    svg.append(path);
    return svg;
  }

  // Once the conversation has moved on a surface stays locked, whatever a late failure of an earlier send says.
  let locked = false;
  function setReadOnly(flag) {
    if (!flag && locked) return;
    readOnly = Boolean(flag);
    host.classList.toggle("a2ui-readonly", readOnly);
    for (const view of views.values()) view.controls.forEach((node) => { node.disabled = readOnly; });
  }
  function update(next) {
    const touched = new Set();
    for (const message of next) {
      const kind = A2UI_MESSAGES.find((key) => a2uiOwn(message, key)), id = message[kind].surfaceId;
      store.apply(message);
      if (kind !== "deleteSurface") { touched.add(id); continue; }
      views.get(id)?.node.remove();
      views.delete(id);
      touched.delete(id);
    }
    touched.forEach(drawSurface);
    setReadOnly(readOnly);
  }
  update(messages);
  const lock = () => { locked = true; setReadOnly(true); };
  return { update, setReadOnly, lock, store, has: (id) => views.has(id) };
}
