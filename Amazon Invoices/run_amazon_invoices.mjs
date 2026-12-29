import { spawnSync } from "node:child_process";
import { access, mkdir, readFile, readdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DEFAULT_CSV =
  String.raw`E:\Backup Offline\BI-TEK\Tax Return\2026\expence receipt\Online Order\Amazon\Amazon Invoice List.csv`;
const DEFAULT_PORT = 9222;
const ORDER_URL_RE =
  /^https:\/\/www\.amazon\.ca\/your-orders\/invoice\/popover\?/i;
const PDF_NAME_RE = /^Amazon Invoice - .+\.pdf$/i;
const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const RENAME_SCRIPT = path.join(SCRIPT_DIR, "rename_amazon_invoices.py");

function parseArgs(argv) {
  const options = {
    csv: DEFAULT_CSV,
    output: path.dirname(DEFAULT_CSV),
    port: DEFAULT_PORT,
    python: "python",
  };
  for (let index = 0; index < argv.length; index += 1) {
    const name = argv[index];
    const value = argv[index + 1];
    if (!value || value.startsWith("--")) {
      throw new Error(`Expected a value after ${name}`);
    }
    if (name === "--csv") options.csv = value;
    else if (name === "--output") options.output = value;
    else if (name === "--port") options.port = Number(value);
    else if (name === "--python") options.python = value;
    else throw new Error(`Unknown option: ${name}`);
    index += 1;
  }
  if (!Number.isInteger(options.port) || options.port < 1 || options.port > 65535) {
    throw new Error("--port must be a valid TCP port number");
  }
  return options;
}

function getOrderLinks(csvText) {
  const orderLinks = new Map();
  for (const rawLine of csvText.split(/\r?\n/)) {
    const line = rawLine.trim().replace(/^"|"$/g, "");
    if (!ORDER_URL_RE.test(line)) continue;
    const url = new URL(line);
    const orderId = url.searchParams.get("orderId");
    if (orderId && !orderLinks.has(orderId)) orderLinks.set(orderId, url.href);
  }
  return orderLinks;
}

function connectToDebugger(webSocketUrl) {
  if (typeof WebSocket === "undefined") {
    throw new Error("Node.js 22 or newer is required for its built-in WebSocket client.");
  }

  return new Promise((resolve, reject) => {
    const socket = new WebSocket(webSocketUrl);
    const pending = new Map();
    let nextId = 0;

    socket.addEventListener(
      "open",
      () => {
      resolve({
        close: () => socket.close(),
        send(method, params = {}) {
          const id = ++nextId;
          return new Promise((resolveResponse, rejectResponse) => {
            pending.set(id, { resolve: resolveResponse, reject: rejectResponse });
            socket.send(JSON.stringify({ id, method, params }));
          });
        },
      });
      },
      { once: true },
    );

    socket.addEventListener("message", (event) => {
      const message = JSON.parse(event.data);
      if (!message.id) return;
      const request = pending.get(message.id);
      if (!request) return;
      pending.delete(message.id);
      if (message.error) request.reject(new Error(message.error.message));
      else request.resolve(message.result);
    });

    socket.addEventListener(
      "error",
      () => {
        const error = new Error(
          "Could not connect to the Chrome DevTools WebSocket.",
        );
        for (const request of pending.values()) request.reject(error);
        pending.clear();
        reject(error);
      },
      { once: true },
    );

    socket.addEventListener("close", () => {
      const error = new Error("The Chrome DevTools connection closed.");
      for (const request of pending.values()) request.reject(error);
      pending.clear();
    });
  });
}

async function findAmazonTab(port) {
  let response;
  try {
    response = await fetch(`http://127.0.0.1:${port}/json/list`);
  } catch {
    throw new Error(
      `Chrome DevTools is not available on port ${port}. Start Chrome with ` +
        `--remote-debugging-port=${port}, sign in to Amazon.ca, and leave it open.`,
    );
  }
  if (!response.ok) {
    throw new Error(`Chrome DevTools returned HTTP ${response.status}.`);
  }
  const targets = await response.json();
  const target = targets.find((item) => {
    if (item.type !== "page" || !item.webSocketDebuggerUrl) return false;
    try {
      return new URL(item.url).hostname.endsWith("amazon.ca");
    } catch {
      return false;
    }
  });
  if (!target) {
    throw new Error("No open Amazon.ca page found in the remote-debugging Chrome window.");
  }
  return connectToDebugger(target.webSocketDebuggerUrl);
}

async function fetchInvoicePdf(debuggerClient, invoicePageUrl) {
  const fetchInvoiceInPage = async (url) => {
    try {
      const pageResponse = await fetch(url, { credentials: "include" });
      if (!pageResponse.ok) {
        throw new Error(`Invoice page returned HTTP ${pageResponse.status}`);
      }
      const pageDocument = new DOMParser().parseFromString(
        await pageResponse.text(),
        "text/html",
      );
      const invoiceLink = [...pageDocument.querySelectorAll("a[href]")].find(
        (anchor) =>
          /\binvoice\b/i.test(anchor.textContent) &&
          /\/documents\/download\/[^/]+\/invoice\.pdf/i.test(anchor.href),
      );
      if (!invoiceLink) {
        throw new Error("No invoice PDF link found for this order.");
      }
      const pdfResponse = await fetch(invoiceLink.href, { credentials: "include" });
      if (!pdfResponse.ok) {
        throw new Error(`Invoice PDF returned HTTP ${pdfResponse.status}`);
      }
      const bytes = new Uint8Array(await pdfResponse.arrayBuffer());
      if (
        !pdfResponse.headers.get("content-type")?.toLowerCase().includes("pdf") &&
        new TextDecoder().decode(bytes.subarray(0, 5)) !== "%PDF-"
      ) {
        throw new Error("The invoice response was not a PDF.");
      }
      let binary = "";
      for (let offset = 0; offset < bytes.length; offset += 0x8000) {
        binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
      }
      return { ok: true, base64: btoa(binary) };
    } catch (error) {
      return { ok: false, error: error instanceof Error ? error.message : String(error) };
    }
  };
  const expression = `(${fetchInvoiceInPage.toString()})(${JSON.stringify(invoicePageUrl)})`;
  const response = await debuggerClient.send("Runtime.evaluate", {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  if (response.exceptionDetails) {
    throw new Error(response.exceptionDetails.text);
  }
  const result = response.result?.value;
  if (!result?.ok) throw new Error(result?.error || "Amazon returned no invoice data.");
  return Buffer.from(result.base64, "base64");
}

async function main() {
  const options = parseArgs(process.argv.slice(2));
  const csvText = await readFile(options.csv, "utf8");
  const orderLinks = getOrderLinks(csvText);
  if (orderLinks.size === 0) {
    throw new Error(`No Amazon invoice links found in ${options.csv}`);
  }
  await mkdir(options.output, { recursive: true });

  const debuggerClient = await findAmazonTab(options.port);
  let downloaded = 0;
  let existing = 0;
  let failed = 0;
  try {
    for (const [orderId, invoicePageUrl] of orderLinks) {
      const filename = `Amazon Invoice - ${orderId}.pdf`;
      const destination = path.join(options.output, filename);
      try {
        await access(destination);
        existing += 1;
        console.log(`Already exists: ${filename}`);
        continue;
      } catch (error) {
        if (error.code !== "ENOENT") throw error;
      }
      try {
        const pdf = await fetchInvoicePdf(debuggerClient, invoicePageUrl);
        await writeFile(destination, pdf, { flag: "wx" });
        downloaded += 1;
        console.log(`Downloaded ${filename}`);
      } catch (error) {
        if (error.code === "EEXIST") {
          existing += 1;
          console.log(`Already exists: ${filename}`);
        } else {
          failed += 1;
          console.error(`Failed ${orderId}: ${error.message}`);
        }
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  } finally {
    debuggerClient.close();
  }

  const pendingPdfs = (await readdir(options.output)).filter((name) =>
    PDF_NAME_RE.test(name),
  );
  if (pendingPdfs.length > 0) {
    const rename = spawnSync(
      options.python,
      [RENAME_SCRIPT, options.output],
      { stdio: "inherit" },
    );
    if (rename.error) throw rename.error;
    if (rename.status !== 0) {
      throw new Error(`Invoice renaming failed with exit code ${rename.status}.`);
    }
  }

  console.log(
    `Finished ${orderLinks.size} unique orders: ${downloaded} downloaded, ` +
      `${existing} already present, ${failed} failed.`,
  );
  if (failed > 0) process.exitCode = 1;
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
