const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

function bootstrap() {
  const scope = { Services: { appinfo: { OS: "WINNT" }, env: { get: () => "C:\\User Data" } } };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../bootstrap.js"), "utf8"), scope);
  scope.readPref = () => "";
  return scope;
}

function idleFixture() {
  const scope = bootstrap();
  const timers = new Map(), posts = [];
  scope.setTimeout = (fn, ms) => { timers.set(fn, ms); return fn; };
  scope.clearTimeout = fn => timers.delete(fn);
  scope.processRef = { isRunning: true };
  scope.fetchWithTimeout = async (url, options) => {
    if (options.method === "GET") return { ok: true, json: async () => ({service:"fastread-server",status:"ok",instance:"ours"}) };
    posts.push([url, options.headers["X-FastRead-Idle"]]);
    return { ok: false };
  };
  vm.runInNewContext(`
    _backendProcess = processRef;
    _backendManagedByAddon = true;
    _backendInstance = "ours";
    _lastBackendHealthyBaseURL = "http://127.0.0.1:18000";
  `, scope);
  async function fire() {
    const [[fn, ms]] = timers;
    assert.equal(ms, 60000);
    timers.delete(fn);
    await fn();
  }
  return { scope, timers, posts, fire };
}

test("last user starts 60s idle countdown, new work cancels it, busy server retries", async () => {
  const { scope, timers, posts, fire } = idleFixture();
  scope.beginBackendUse();
  scope.beginBackendUse();
  scope.endBackendUse();
  assert.equal(timers.size, 0);
  scope.endBackendUse();
  assert.equal(timers.size, 1);
  scope.beginBackendUse();
  assert.equal(timers.size, 0);
  scope.endBackendUse();
  await fire();
  assert.deepEqual(posts, [["http://127.0.0.1:18000/shutdown", "ours"]]);
  assert.equal(timers.size, 1);
});

test("idle cleanup never contacts an external backend", () => {
  const { scope, timers } = idleFixture();
  vm.runInNewContext("_backendManagedByAddon = false", scope);
  scope.beginBackendUse();
  scope.endBackendUse();
  assert.equal(timers.size, 0);
});

test("unloading cannot stop another service that reused our port", async () => {
  const { scope, fire } = idleFixture();
  const posts = [];
  scope.waitForBackendDown = async () => true;
  scope.fetchWithTimeout = async (url, options) => {
    if (options.method === "POST") posts.push(url);
    return { ok: true, json: async () => ({service: "fastread-server", status: "ok", instance: "another"}) };
  };
  scope.beginBackendUse();
  scope.endBackendUse();
  await fire();
  await scope.stopBackendServer();
  assert.deepEqual(posts, []);
});

test("next extraction retries only the profile's old fastRead executables", () => {
  const scope = bootstrap();
  const removed = [];
  let pending = ["fastread-backend-111-22-fastread-server.exe", "../unrelated.exe",
    "fastread-backend-333-44-fastread-server.exe", "other.exe"].join("|");
  scope.readPref = () => pending;
  scope.Zotero = { Prefs: {set: (_, value) => { pending = value; }} };
  const dir = { clone: () => ({
    append(name) { this.leafName = name; },
    exists: () => true, isFile: () => true, isSymlink: () => false,
    remove() {
      if (this.leafName.includes("333")) throw Error("locked");
      removed.push(this.leafName);
    }
  })};
  scope.trackBackendExecutable(dir, "fastread-backend-555-66-fastread-server.exe");
  assert.deepEqual(removed, ["fastread-backend-111-22-fastread-server.exe"]);
  assert.equal(pending, "fastread-backend-333-44-fastread-server.exe|fastread-backend-555-66-fastread-server.exe");
});

test("startup waits for an idle stop and deletion waits for process exit", async () => {
  const { scope, fire } = idleFixture();
  let finish, cleaned = false, started = false;
  const fetch = scope.fetchWithTimeout;
  scope.fetchWithTimeout = (url, options) => options.method === "GET" ? fetch(url, options)
    : new Promise(resolve => { finish = resolve; });
  scope.cleanupMaterializedBackendExecutable = () => {
    assert.equal(scope.processRef.isRunning, false);
    cleaned = true;
  };
  scope.toExistingLocalFile = path => !!path;
  scope.resolveBackendExePath = async () => "new.exe";
  scope.startBackendServer = async () => { started = true; };
  scope.isBackendHealthy = async () => true;
  scope.Zotero = { logError: assert.fail };
  scope.beginBackendUse();
  scope.endBackendUse();
  const stopping = fire();
  await new Promise(resolve => setImmediate(resolve));
  scope.beginBackendUse();
  const starting = scope.ensureBackendServerStarted();
  assert.equal(cleaned, false);
  assert.equal(started, false);
  scope.processRef.isRunning = false;
  finish({ok:true});
  await stopping;
  await starting;
  assert.ok(cleaned && started);
});

test("startup never posts shutdown to an unbound port or another service", async () => {
  const scope = bootstrap();
  const posts = [];
  scope.fetchWithTimeout = async (url, options) => {
    if (options.method === "POST") posts.push(url);
    if (url.includes(":8000/")) throw Error("connection refused");
    return { ok: true, json: async () => ({ service: "other", status: "ok" }) };
  };
  await scope.shutdownExistingLocalBackendServer();
  assert.deepEqual(posts, []);
});

test("only the confirmed local fastRead endpoint receives shutdown", async () => {
  const scope = bootstrap();
  const posts = [];
  scope.waitForBackendDown = async () => true;
  scope.fetchWithTimeout = async (url, options) => {
    if (options.method === "POST") posts.push(url);
    return { ok: url.startsWith("http://127.0.0.1:18000/"),
      json: async () => ({ service: "fastread-server", status: "ok" }) };
  };
  await scope.shutdownExistingLocalBackendServer();
  assert.deepEqual(posts, ["http://127.0.0.1:18000/shutdown"]);
});

test("Lite uses only its initialized isolated interpreter", () => {
  const scope = bootstrap();
  vm.runInNewContext("_windowsLite = true", scope);
  scope.toExistingLocalFile = path => path.endsWith("ready") ? null : { path };
  assert.equal(scope.resolvePythonCommandForServer(), null);
  scope.toExistingLocalFile = path => ({ path });
  const command = scope.resolvePythonCommandForServer();
  assert.equal(command.executable.path, "C:\\User Data\\fastread\\lite-312\\Scripts\\pythonw.exe");
  assert.deepEqual(Array.from(command.argsPrefix), ["-I"]);
});
