// Model catalog: lookup, input validation (JSON Schema), and pricing.
import Ajv, { type ValidateFunction } from "ajv";
import { supabaseAdmin } from "./supabase/admin";

export type Model = {
  id: string;
  name: string;
  description: string;
  category: string;
  provider: "runpod" | "local";
  price_unit: "request" | "image" | "megapixel" | "second" | "1k_characters" | "1k_tokens";
  price_usd: number;
  input_schema: Record<string, unknown>;
  example_input: Record<string, unknown>;
};

const PUBLIC_FIELDS = "id, name, description, category, provider, price_unit, price_usd, input_schema, example_input";

export async function listModels(): Promise<Model[]> {
  const { data } = await supabaseAdmin.from("models").select(PUBLIC_FIELDS).eq("enabled", true).order("sort");
  return (data ?? []) as Model[];
}

export async function getModel(id: string): Promise<Model | null> {
  const { data } = await supabaseAdmin.from("models").select(PUBLIC_FIELDS).eq("id", id).eq("enabled", true).maybeSingle();
  return (data as Model) ?? null;
}

/** What customers see (no provider: which upstream serves a model is our business). */
export function publicModel(m: Model) {
  return {
    id: m.id, name: m.name, description: m.description, category: m.category,
    pricing: { unit: m.price_unit, usd_per_unit: Number(m.price_usd) },
    input_schema: m.input_schema, example_input: m.example_input,
  };
}

const ajv = new Ajv({
  allErrors: true,
  useDefaults: true,        // fills in defaults so pricing sees e.g. duration "5"
  strict: false,
  formats: { uri: (s: string) => /^https?:\/\/[^\s]+$/i.test(s) && s.length <= 2048 },
});
const validators = new Map<string, { schema: string; fn: ValidateFunction }>();

export function validateInput(model: Model, input: unknown): { ok: true; input: Record<string, unknown> } | { ok: false; error: string } {
  if (!input || typeof input !== "object" || Array.isArray(input)) return { ok: false, error: "Body must be a JSON object of model inputs" };
  const key = JSON.stringify(model.input_schema);
  let v = validators.get(model.id);
  if (!v || v.schema !== key) {
    v = { schema: key, fn: ajv.compile(model.input_schema) };
    validators.set(model.id, v);
  }
  const copy = structuredClone(input) as Record<string, unknown>;
  if (!v.fn(copy)) {
    const msg = (v.fn.errors ?? [])
      .map((e) => `${e.instancePath.replace(/^\//, "").replace(/\//g, ".") || "input"} ${e.message}${e.keyword === "additionalProperties" ? ` (${(e.params as { additionalProperty: string }).additionalProperty})` : ""}`)
      .join("; ");
    return { ok: false, error: `Invalid input: ${msg}` };
  }
  return { ok: true, input: copy };
}

// Megapixels for named image_size presets
const SIZE_PRESETS: Record<string, [number, number]> = {
  square_hd: [1024, 1024], square: [512, 512],
  portrait_4_3: [768, 1024], portrait_16_9: [576, 1024],
  landscape_4_3: [1024, 768], landscape_16_9: [1024, 576],
};

/** Billable units for a (validated, defaults-filled) input. */
export function unitsFor(model: Model, input: Record<string, unknown>): number {
  const count = Math.max(1, Number(input.num_images ?? 1));
  switch (model.price_unit) {
    case "request":
      return 1;
    case "image":
      return count;
    case "megapixel": {
      const size = input.image_size;
      const [w, h] =
        typeof size === "string" ? SIZE_PRESETS[size] ?? [1024, 1024]
        : size && typeof size === "object" ? [Number((size as { width: number }).width), Number((size as { height: number }).height)]
        : [1024, 1024];
      return Math.ceil(((w * h) / 1_000_000) * count * 100) / 100; // round up to 0.01 MP
    }
    case "second":
      return Math.max(1, Number(input.duration ?? 5));
    case "1k_characters": // text-to-speech: per 1,000 characters of input text, rounded up to 10 characters
      return Math.max(0.01, Math.ceil(String(input.text ?? "").length / 10) / 100);
    case "1k_tokens": { // text generation: charged up front for the most it can use (input estimated at 4 characters
      // per token, plus max_tokens), per 1,000 tokens, rounded up to 10 tokens
      const msgs = Array.isArray(input.messages) ? (input.messages as { content?: unknown }[]) : [];
      const chars = String(input.prompt ?? "").length + String(input.system ?? "").length
        + msgs.reduce((n, m) => n + String(m?.content ?? "").length, 0);
      const tokens = Math.ceil(chars / 4) + Number(input.max_tokens ?? 512);
      return Math.max(0.01, Math.ceil(tokens / 10) / 100);
    }
  }
}

export const priceFor = (model: Model, units: number) => Math.round(Number(model.price_usd) * units * 1_000_000) / 1_000_000;
