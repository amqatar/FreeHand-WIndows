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
  const walk = (id, path) => {
    const component = byId.get(id);
    if (!component || path.has(id)) return 0;
    path.add(id);
    const deepest = Math.max(0, ...a2uiChildIds(component).map((child) => walk(child, path)));
    path.delete(id);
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
      if (node[parts[i]] === null || typeof node[parts[i]] !== "object" || !a2uiOwn(node, parts[i])) {
        node[parts[i]] = /^\d+$/.test(parts[i + 1]) ? [] : {};
      }
      node = node[parts[i]];
    }
    const last = parts[parts.length - 1];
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
