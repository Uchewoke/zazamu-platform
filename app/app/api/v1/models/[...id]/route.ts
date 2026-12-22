// GET /api/v1/models/{model_id} — one model's schema and price
import { NextRequest, NextResponse } from "next/server";
import { getModel, publicModel } from "@/lib/models";
import { jsonError } from "@/lib/http";

export async function GET(_req: NextRequest, { params }: { params: Promise<{ id: string[] }> }) {
  const { id } = await params;
  const model = await getModel(id.map(decodeURIComponent).join("/"));
  if (!model) return jsonError("Model not found", 404);
  return NextResponse.json(publicModel(model));
}
