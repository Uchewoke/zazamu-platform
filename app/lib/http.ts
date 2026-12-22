import { NextResponse } from "next/server";
import { ZodError } from "zod";

export function jsonError(message: string, status = 400) {
  return NextResponse.json({ error: message }, { status });
}

export function handleError(err: unknown) {
  if (err instanceof ZodError) {
    return jsonError("Invalid input: " + err.issues.map((i) => `${i.path.join(".")} ${i.message}`).join(", "));
  }
  console.error(err);
  return jsonError(err instanceof Error ? err.message : "Server error", 500);
}
