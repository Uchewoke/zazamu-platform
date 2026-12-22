// GET /api/v1/models — the public catalog
import { NextResponse } from "next/server";
import { listModels, publicModel } from "@/lib/models";

export const dynamic = "force-dynamic";

export async function GET() {
  const models = await listModels();
  return NextResponse.json({ models: models.map(publicModel) });
}
