// Keep the CLI-generated development services and data, with explicit loopback publishing.
import { execFileSync } from "node:child_process";
import { request } from "node:http";
import { resolve } from "node:path";

const [action, workdir] = process.argv.slice(2);
const project = "yonsei_planner_development";
const network = "yonsei_planner_dev_loopback";
const services = ["db", "auth", "rest", "storage", "kong"];
const ports = { db: ["5432/tcp", "55322"], kong: ["8000/tcp", "55321"] };

function containerName(service) {
  return "supabase_" + service + "_" + project;
}

function engineSocket() {
  const host = JSON.parse(execFileSync("docker", ["context", "inspect", "--format",
    "{{json .Endpoints.docker.Host}}"], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }));
  const pipe = /^npipe:\/\/\/\/\.\/pipe\/(docker_engine|dockerDesktopLinuxEngine)$/.exec(host);
  if (pipe) return "\\\\.\\pipe\\" + pipe[1];
  if (host === "unix:///var/run/docker.sock") return "/var/run/docker.sock";
  throw new Error("The development stack requires the local Docker engine");
}

function docker(method, path, expected, body, raw = false) {
  const data = body === undefined || Buffer.isBuffer(body) ? body : JSON.stringify(body);
  return new Promise((resolveResponse, reject) => {
    const req = request({ socketPath, method, path, signal: AbortSignal.timeout(60000),
      headers: data && { "Content-Type": Buffer.isBuffer(data) ? "application/x-tar" : "application/json",
        "Content-Length": Buffer.byteLength(data) } },
    (response) => {
      const chunks = [];
      response.on("data", (chunk) => chunks.push(chunk));
      response.on("error", reject);
      response.on("end", () => {
        if (!expected.includes(response.statusCode)) {
          const step = (path.split("?")[0].split("/").at(-1) ?? "").replace(/^[a-f0-9]{64}$/, "container");
          const message = Buffer.concat(chunks).toString("utf8");
          const clues = ["already in use", "already allocated", "permission denied", "not a directory",
            "not found", "No such file", "invalid", "network", "mount", "volume", "port", "unexpected EOF",
            "read-only", "archive", "endpoint", "conflict"].filter((clue) => message.includes(clue));
          reject(new Error("Docker " + method + " " + step + " returned " + response.statusCode +
            (clues.length ? " (" + clues.join(", ") + ")" : "")));
        } else if (response.statusCode === 404 || !chunks.length) {
          resolveResponse(null);
        } else if (raw) {
          resolveResponse(Buffer.concat(chunks));
        } else {
          try { resolveResponse(JSON.parse(Buffer.concat(chunks))); }
          catch { reject(new Error("Unexpected Docker response")); }
        }
      });
    });
    req.on("error", reject);
    req.end(data);
  });
}

async function inspect(service) {
  const name = containerName(service);
  const value = await docker("GET", "/containers/" + name + "/json", [200, 404]);
  if (!value) return null;
  const labels = value.Config.Labels;
  if (value.Name !== "/" + name || value.HostConfig.NetworkMode !== network ||
      labels["com.supabase.cli.project"] !== project ||
      !labels["com.supabase.cli.workdir"] ||
      resolve(labels["com.supabase.cli.workdir"]).toLowerCase() !== resolve(workdir).toLowerCase()) {
    throw new Error("Unexpected development container ownership");
  }
  return { service, name, value };
}

function loopback(container) {
  const port = ports[container.service];
  if (!port) return true;
  const bindings = container.value.HostConfig.PortBindings;
  const mapping = bindings?.[port[0]];
  return Object.keys(bindings ?? {}).length === 1 && mapping?.length === 1 &&
    mapping[0].HostIp === "127.0.0.1" && mapping[0].HostPort === port[1];
}

async function stop(id) {
  await docker("POST", "/containers/" + id + "/stop?t=15", [204, 304]);
}

async function start(id) {
  await docker("POST", "/containers/" + id + "/start", [204, 304]);
}

async function bind(container) {
  const { name, value, service } = container;
  if (loopback(container)) return;
  const [inside, outside] = ports[service];
  const bindings = value.HostConfig.PortBindings;
  if (Object.keys(bindings).length !== 1 || bindings[inside]?.[0]?.HostPort !== outside) {
    throw new Error("Unexpected development port mapping");
  }
  const volume = value.Mounts.find((item) => item.Type === "volume" && item.Name === "supabase_db_" + project);
  if (service === "db" && (!volume || !value.HostConfig.Binds?.some((bind) => bind.startsWith(volume.Name + ":")))) {
    throw new Error("Refusing to replace a development DB with an unverified data volume");
  }
  const aliases = value.NetworkSettings.Networks[network].Aliases ?? [];
  const body = {
    ...value.Config,
    HostConfig: { ...value.HostConfig, PortBindings: { [inside]: [{ HostIp: "127.0.0.1", HostPort: outside }] } },
    NetworkingConfig: { EndpointsConfig: { [network]: { Aliases: aliases } } },
  };
  let replacement;
  await stop(value.Id);
  await docker("POST", "/containers/" + value.Id + "/rename?name=" + name + "_before_loopback", [204]);
  try {
    replacement = await docker("POST", "/containers/create?name=" + name, [201], body);
    if (service === "kong") {
      for (const file of ["kong.yml", "custom_nginx.template", "localhost.crt", "localhost.key"]) {
        const archive = await docker("GET", "/containers/" + value.Id + "/archive?path=/home/kong/" + file,
          [200, 404], undefined, true);
        if (archive) {
          await docker("PUT", "/containers/" + replacement.Id + "/archive?path=/home/kong&copyUIDGID=true",
            [200], archive);
        }
      }
    }
    await start(replacement.Id);
    const confirmed = await inspect(service);
    if (!loopback(confirmed) || (volume && !confirmed.value.Mounts.some((item) => item.Name === volume.Name))) {
      throw new Error("Development container did not preserve its loopback mapping and volume");
    }
  } catch (error) {
    if (replacement) await docker("DELETE", "/containers/" + replacement.Id + "?force=true&v=false", [204]);
    await docker("POST", "/containers/" + value.Id + "/rename?name=" + name, [204]);
    throw error;
  }
  await docker("DELETE", "/containers/" + value.Id + "?v=false", [204]);
}

let socketPath;
try {
  socketPath = engineSocket();
  const containers = await Promise.all(services.map(inspect));
  if (containers.every((entry) => !entry)) {
    process.exitCode = 3;
  } else if (containers.some((entry) => !entry)) {
    throw new Error("Development containers are incomplete");
  } else if (action === "stop") {
    for (const entry of containers.reverse()) await stop(entry.value.Id);
  } else if (action === "bind") {
    for (const entry of containers.filter((entry) => ports[entry.service])) await bind(entry);
  } else if (action === "start") {
    if (!containers.every(loopback)) {
      process.exitCode = 4;
    } else {
      for (const entry of containers) await start(entry.value.Id);
    }
  } else {
    throw new Error("Unknown development Docker action");
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
