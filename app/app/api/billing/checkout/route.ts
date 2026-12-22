// Dashboard: POST { amount: 10 | 25 | 100 } → Stripe Checkout URL to add that much USD balance
import { NextRequest, NextResponse } from "next/server";
import { z } from "zod";
import { getUser } from "@/lib/supabase/server";
import { supabaseAdmin } from "@/lib/supabase/admin";
import { stripe } from "@/lib/stripe";
import { handleError, jsonError } from "@/lib/http";

export async function POST(req: NextRequest) {
  const user = await getUser();
  if (!user) return jsonError("Not logged in", 401);
  try {
    const { amount } = z.object({ amount: z.union([z.literal(10), z.literal(25), z.literal(100)]) }).parse(await req.json());
    const site = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";

    const { data: account } = await supabaseAdmin.from("accounts").select("stripe_customer_id").eq("id", user.id).single();
    let customerId = account?.stripe_customer_id as string | null;
    if (!customerId) {
      const customer = await stripe.customers.create({ email: user.email, metadata: { account_id: user.id } });
      customerId = customer.id;
      await supabaseAdmin.from("accounts").update({ stripe_customer_id: customerId }).eq("id", user.id);
    }

    const session = await stripe.checkout.sessions.create({
      mode: "payment",
      customer: customerId,
      client_reference_id: user.id,
      line_items: [{
        quantity: 1,
        price_data: { currency: "usd", unit_amount: amount * 100, product_data: { name: `API balance top-up ($${amount})` } },
      }],
      metadata: { account_id: user.id, amount_usd: String(amount) },
      success_url: `${site}/dashboard?topup=success`,
      cancel_url: `${site}/dashboard`,
    });
    return NextResponse.json({ url: session.url });
  } catch (err) {
    return handleError(err);
  }
}
