// Stripe webhook: a paid top-up adds balance (idempotent per checkout session).
// Enable event: checkout.session.completed (and checkout.session.async_payment_succeeded for delayed methods)
import { NextRequest, NextResponse } from "next/server";
import type Stripe from "stripe";
import { stripe } from "@/lib/stripe";
import { supabaseAdmin } from "@/lib/supabase/admin";

export const runtime = "nodejs";

export async function POST(req: NextRequest) {
  const raw = await req.text();
  let event: Stripe.Event;
  try {
    event = stripe.webhooks.constructEvent(raw, req.headers.get("stripe-signature") ?? "", process.env.STRIPE_WEBHOOK_SECRET ?? "");
  } catch {
    return NextResponse.json({ error: "Bad signature" }, { status: 400 });
  }

  if (event.type === "checkout.session.completed" || event.type === "checkout.session.async_payment_succeeded") {
    const s = event.data.object as Stripe.Checkout.Session;
    const accountId = s.metadata?.account_id;
    // Credit what was actually paid, not what metadata claims
    const amount = (s.amount_total ?? 0) / 100;
    if (s.payment_status === "paid" && accountId && amount > 0) {
      const { error } = await supabaseAdmin.rpc("add_funds", {
        p_account: accountId, p_amount: amount, p_reason: "top_up", p_ref: `checkout:${s.id}`,
      });
      if (error) {
        console.error("add_funds failed", error);
        return NextResponse.json({ error: "Handler failed" }, { status: 500 }); // Stripe retries
      }
    }
  }
  return NextResponse.json({ received: true });
}
