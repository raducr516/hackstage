import { createServer, type IncomingMessage } from "node:http";
import { networkInterfaces } from "node:os";
import { randomUUID } from "node:crypto";
import { once } from "node:events";
import type { Plugin } from "vite";

function lanAddress() {
  const interfaces = Object.entries(networkInterfaces())
    .sort(([a], [b]) => Number(b === "en0") - Number(a === "en0"));
  for (const [name, addresses] of interfaces) {
    if (/^(utun|tun|tap|docker|veth|tailscale|bridge)/i.test(name)) continue;
    const ip = addresses?.find(a => a.family === "IPv4" && !a.internal &&
      /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(a.address));
    if (ip) return ip.address;
  }
}

// Vite poate fi pornit explicit pe 127.0.0.1. Deschidem separat accesul
// pe rețeaua privată doar la cererea dialogului QR de pe laptop.
export function phoneServer(): Plugin {
  return {
    name: "greffier-phone",
    configureServer(vite) {
      const desktop = vite.httpServer;
      if (!desktop) return;
      let key = "";
      let session = "";
      let address = "";
      const authorized = (req: IncomingMessage) =>
        session && req.headers.cookie?.split(/;\s*/).includes("greffierPhone=" + session);

      const phone = createServer((req, res) => {
        let url: URL;
        try {
          url = new URL(req.url ?? "/", "http://localhost");
        } catch {
          return res.writeHead(400).end();
        }
        if (url.pathname === "/telefon" && key && url.searchParams.get("k") === key) {
          res.setHeader("Set-Cookie", "greffierPhone=" + session + "; Path=/; HttpOnly; SameSite=Lax");
        } else if (!authorized(req)) {
          res.writeHead(403, { "Content-Type": "text/plain; charset=utf-8" }).end("Scanează din nou codul QR de pe laptop.");
          return;
        }
        vite.middlewares(req, res);
      });
      phone.on("upgrade", (req, socket, head) => {
        if (!authorized(req)) return socket.destroy();
        desktop.emit("upgrade", req, socket, head);
      });
      desktop.once("close", () => phone.close());

      vite.middlewares.use("/__phone", async (req, res) => {
        const local = req.socket.localAddress;
        const code = req.headers["x-phone-code"];
        if (req.method !== "POST" || !["127.0.0.1", "::1", "::ffff:127.0.0.1"].includes(local ?? "") ||
            typeof code !== "string" || !/^[A-HJ-NP-Z2-9]{1,12}$/.test(code)) {
          res.writeHead(403, { "Content-Type": "text/plain; charset=utf-8" }).end();
          return;
        }
        const ip = lanAddress();
        if (!ip) return res.writeHead(503).end();
        try {
          if (phone.listening && address !== ip) phone.close();
          if (!phone.listening) {
            address = ip;
            phone.listen(0, ip);
            await once(phone, "listening");
          }
          const bound = phone.address();
          if (!bound || typeof bound === "string") return res.writeHead(503).end();
          if (code !== key) {
            key = code;
            session = randomUUID();
          }
          res.end("http://" + ip + ":" + bound.port);
        } catch {
          res.writeHead(503).end();
        }
      });
    },
  };
}
