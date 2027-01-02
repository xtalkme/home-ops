// Read once at start. /etc/scanservjs/config.default.js in the image lists the
// options.
const { AsyncLocalStorage } = require("async_hooks");
const fs = require("fs");
const http = require("http");
const path = require("path");

const WORK = "/tmp/scanservjs";
const PDF = "PDF (JPG | @:pipeline.high-quality)";

// Paperless token per Authentik user (lower case)
const TOKENS = {
  stefan: process.env.PAPERLESS_TOKEN,
  "stefan.home": process.env.PAPERLESS_TOKEN,
  ylona: process.env.PAPERLESS_TOKEN_YLONA,
};
const enabled = Object.values(TOKENS).some(Boolean);

// The app gives an action only the file, not the request. So this remembers the
// user of each request; everything the request starts, can look it up.
const currentUser = new AsyncLocalStorage();
const { emit } = http.Server.prototype;
http.Server.prototype.emit = function (event, ...args) {
  return event === "request"
    ? currentUser.run(userOf(args[0]), () => emit.call(this, event, ...args))
    : emit.call(this, event, ...args);
};

// Envoy replaces the Authorization header with the user's Authentik access
// token (forwardAccessToken in securitypolicy.yaml), and only Envoy reaches
// this app (networkpolicy.yaml). So its signature is not checked again here.
function userOf(req) {
  try {
    const [, payload] = req.headers.authorization.match(/^Bearer [^.]+\.([^.]+)\.[^.]+$/);
    return JSON.parse(Buffer.from(payload, "base64url")).preferred_username;
  } catch {
    return undefined;
  }
}

function tokenOfUser() {
  const user = currentUser.getStore();
  if (typeof user !== "string") {
    throw new Error("Niet naar Paperless gestuurd: onbekend wie er is ingelogd");
  }
  const name = user.toLowerCase();
  const token = Object.hasOwn(TOKENS, name) && TOKENS[name];
  if (!token) {
    throw new Error(`Niet naar Paperless gestuurd: geen Paperless-token ingesteld voor ${user}`);
  }
  return token;
}

const TYPES = {
  ".jpg": "image/jpeg",
  ".pdf": "application/pdf",
  ".png": "image/png",
  ".tif": "image/tiff",
};

// Talks to the Service directly, with the public host name in the Host header:
// Paperless answers 400 to any other name. fetch() can't set that header.
async function sendToPaperless(fileInfo) {
  const token = tokenOfUser();
  const name = path.basename(fileInfo.fullname);
  const type = TYPES[path.extname(name).toLowerCase()];
  if (!type) {
    throw new Error("Paperless takes PDF, JPG, PNG and TIF files only");
  }
  const form = new FormData();
  form.append("document", new Blob([fs.readFileSync(fileInfo.fullname)], { type }), name);
  const encoded = new Response(form);
  const body = Buffer.from(await encoded.arrayBuffer());

  await new Promise((resolve, reject) => {
    const req = http.request(
      `${process.env.PAPERLESS_SERVICE}/api/documents/post_document/`,
      {
        method: "POST",
        headers: {
          Authorization: `Token ${token}`,
          "Content-Length": body.length,
          "Content-Type": encoded.headers.get("content-type"),
          Host: process.env.PAPERLESS_HOSTNAME,
        },
        timeout: 60000,
      },
      (res) => {
        let text = "";
        res.on("data", (chunk) => (text += chunk));
        res.on("error", reject);
        res.on("end", () =>
          res.statusCode === 200
            ? resolve()
            : reject(new Error(`Paperless answered ${res.statusCode}: ${text.slice(0, 200)}`)),
        );
      },
    );
    req.on("timeout", () => req.destroy(new Error("Paperless did not answer in time")));
    req.on("error", reject);
    req.end(body);
  });
}

// The app does not wait for an action it runs after a scan, and an unhandled
// error there would stop it. So this keeps the upload for afterScan, which the
// app does wait for: a failed upload shows as an error in the browser, and the
// scan stays in the list.
const ACTION = "Naar Paperless";
const uploads = new WeakMap();
function upload(fileInfo) {
  const promise = sendToPaperless(fileInfo);
  promise.catch(() => {});
  uploads.set(fileInfo, promise);
  return promise;
}

module.exports = {
  afterConfig(config) {
    // Only finished scans go to the volume; the rest is scratch space
    config.devicesPath = `${WORK}/devices.json`;
    config.previewDirectory = `${WORK}/preview`;
    config.tempDirectory = `${WORK}/temp`;
    config.thumbnailDirectory = `${WORK}/thumbnail`;

    // The app expects its placeholder image in the preview directory
    fs.mkdirSync(config.previewDirectory, { recursive: true });
    fs.copyFileSync(
      "/var/lib/scanservjs/preview/default.jpg",
      `${config.previewDirectory}/default.jpg`,
    );

    if (enabled) {
      const pdf = config.pipelines.find((p) => p.description === PDF);
      config.pipelines.unshift({ ...pdf, afterAction: ACTION, description: "PDF → Paperless" });
    }
  },

  afterDevices(devices) {
    for (const device of devices.filter((d) => d.id.startsWith("pixma:"))) {
      device.name = "Canon PIXMA MG5750";
      device.features["--resolution"].default = 300;
      // A4
      device.features["-x"].default = 210;
      device.features["-y"].default = 297;
      device.settings.pipeline.default = PDF;
    }
  },

  async afterScan(fileInfo) {
    await uploads.get(fileInfo);
  },

  // The button and the format only show once a token is set
  actions: enabled ? [{ name: ACTION, execute: upload }] : [],
};
