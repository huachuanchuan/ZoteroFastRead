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
