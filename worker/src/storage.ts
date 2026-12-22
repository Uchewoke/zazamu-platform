// Output storage over S3 + safe downloads of customer/upstream URLs.
import { S3Client, PutObjectCommand } from "@aws-sdk/client-s3";
import { writeFile } from "fs/promises";
import { config } from "./config.js";

const s3 = new S3Client({
  region: config.storage.region,
  endpoint: config.storage.endpoint,
  forcePathStyle: true,
  credentials: {
    accessKeyId: config.storage.accessKeyId,
    secretAccessKey: config.storage.secretAccessKey,
    sessionToken: config.storage.sessionToken || undefined,
  },
});

export async function upload(key: string, body: Buffer, contentType: string): Promise<string> {
  await s3.send(
    new PutObjectCommand({
      Bucket: config.storage.bucket, Key: key, Body: body, ContentType: contentType,
      CacheControl: "public, max-age=31536000, immutable",
    })
  );
  return `${config.storage.publicUrl}/${key}`;
}

/**
 * Block URLs that point at our own network (SSRF). Customers send image URLs and webhook URLs;
 * the worker must never fetch localhost, private ranges or cloud metadata endpoints.
 */
export function assertPublicUrl(raw: string) {
  let u: URL;
  try { u = new URL(raw); } catch { throw new UserError("Invalid URL"); }
  if (u.protocol !== "https:" && u.protocol !== "http:") throw new UserError("Only http(s) URLs are allowed");
  const h = u.hostname.toLowerCase().replace(/^\[|\]$/g, "");
  const isV6 = h.includes(":");
  const privateHost =
    h === "localhost" || h.endsWith(".localhost") || h.endsWith(".internal") || h.endsWith(".local") ||
    /^(127\.|10\.|0\.|169\.254\.|192\.168\.)/.test(h) || /^172\.(1[6-9]|2\d|3[01])\./.test(h) ||
    (isV6 && (h === "::1" || h === "::" || /^f[cd]/.test(h) || h.startsWith("fe80") || h.startsWith("::ffff:")));
  if (privateHost) throw new UserError("URL must be publicly reachable");
  return u;
}

/** Download with a size cap. Returns bytes + content type. */
export async function fetchBytes(url: string, maxBytes = config.maxOutputBytes) {
  assertPublicUrl(url);
  const res = await fetch(url, { redirect: "follow", signal: AbortSignal.timeout(120_000) });
  if (!res.ok) throw new UserError(`Could not download ${new URL(url).hostname} (HTTP ${res.status})`);
  const len = Number(res.headers.get("content-length") || 0);
  if (len > maxBytes) throw new UserError("File is too large");
  const buf = Buffer.from(await res.arrayBuffer());
  if (buf.length > maxBytes) throw new UserError("File is too large");
  return { buf, contentType: res.headers.get("content-type")?.split(";")[0] || "application/octet-stream" };
}

export async function downloadTo(url: string, path: string) {
  const { buf } = await fetchBytes(url);
  await writeFile(path, buf);
  return path;
}

/** An error whose message is safe to show the customer (bad input, unreachable URL…). */
export class UserError extends Error {}
