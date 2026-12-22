// POST /api/v1/queue/{model_id}[?webhook=https://…]  body = model input JSON
// → 202 { request_id, status: "IN_QUEUE", status_url, … }
import { NextRequest, NextResponse } from "next/server";
import { authenticate } from "@/lib/auth";
import { submitRequest } from "@/lib/requests";
import { jsonError } from "@/lib/http";

export async function POST(req: NextRequest, { params }: { params: Promise<{ model: string[] }> }) {
  const caller = await authenticate(req);
  if (!caller) return jsonError("Missing or invalid API key. Send 'Authorization: Key <your key>'.", 401);

  const { model } = await params;
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return jsonError("Body must be valid JSON", 400);
  }

  const result = await submitRequest(caller, model.map(decodeURIComponent).join("/"), body, {
    webhook: req.nextUrl.searchParams.get("webhook"),
    source: caller.via === "session" ? "playground" : "api",
  });
  if (!result.ok) return jsonError(result.error, result.status);
  return NextResponse.json(result.request, { status: 202 });
}
