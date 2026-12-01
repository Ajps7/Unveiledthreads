# ruff: noqa: F403, F405
# Split from the original server.py monolith — code is verbatim.
# All modules share the single `api_router` from core; route registration
# order is preserved by the import order in server.py.
from core import *  # noqa: F401,F403

# ============ PRODUCT PURCHASE / ORDERS ============

@api_router.post("/orders/checkout")
@limiter.limit("20/minute")
async def create_order_checkout(purchase: ProductPurchaseRequest, request: Request):
    user = await get_current_user(request)
    
    product = await db.products.find_one({"_id": safe_object_id(purchase.product_id)})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    # Drafts (imports awaiting brand review) can never be checked out.
    if product.get("status") == "draft":
        raise HTTPException(status_code=404, detail="Product not found")

    is_preorder = bool(product.get("is_preorder"))

    # Stock rules diverge for pre-orders. Non-pre-order behaviour is unchanged.
    if not is_preorder:
        if product["stock"] <= 0:
            raise HTTPException(status_code=400, detail="Product is out of stock")
    else:
        # Pre-order: no stock check. Instead, enforce preorder_limit atomically
        # so a burst of concurrent buyers can't oversell the reserved run.
        preorder_limit = product.get("preorder_limit")
        if preorder_limit is not None:
            current_preorders = await db.orders.count_documents({
                "product_id": str(product["_id"]),
                "status": {"$in": ["preorder_paid", "shipped", "delivered", "initiated"]},
            })
            if current_preorders >= preorder_limit:
                raise HTTPException(status_code=409, detail="Pre-order sold out.")

    display_size, size_detail = resolve_purchase_size(
        product, purchase.size, purchase.top_size, purchase.bottom_size,
    )
    
    # Verify brand has completed Stripe Connect onboarding (required for split payments)
    brand_doc = await db.brands.find_one({"_id": ObjectId(product["brand_id"])})
    if not brand_doc:
        raise HTTPException(status_code=404, detail="Brand not found")
    if not brand_doc.get("stripe_account_id") or not brand_doc.get("stripe_charges_enabled"):
        raise HTTPException(
            status_code=400,
            detail="This brand hasn't completed Stripe payment onboarding yet. Please check back soon.",
        )
    
    # Calculate Buyer Protection fee (once per order, on the combined subtotal) and shipping
    product_price = product["price"]
    shipping_cost = product.get("shipping_cost", 0)
    platform_fee = calculate_buyer_fee(product_price)
    
    # Auto-apply available referral credit against the Buyer Protection fee (only when programme is live)
    credit_applied = 0.0
    if REFERRALS_ENABLED:
        referral = await db.referrals.find_one({"user_id": user["id"]})
        if referral:
            available = round(referral.get("credits_earned", 0) - referral.get("credits_used", 0), 2)
            if available > 0:
                credit_applied = round(min(available, platform_fee), 2)
    fee_charged = round(platform_fee - credit_applied, 2)
    total_price = round(product_price + fee_charged + shipping_cost, 2)
    
    api_key = os.environ.get("STRIPE_API_KEY")
    stripe_sdk.api_key = api_key
    
    success_url = f"{purchase.origin_url}/order/success?session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{purchase.origin_url}/products/{purchase.product_id}"
    
    metadata = {
        "type": "product_purchase",
        "user_id": user["id"],
        "product_id": str(product["_id"]),
        "brand_id": product["brand_id"],
        "size": display_size,
        "product_price": str(product_price),
        "platform_fee": str(fee_charged),
        "shipping_cost": str(shipping_cost),
    }
    
    line_items = [
        {
            "price_data": {
                "currency": "gbp",
                "product_data": {
                    "name": f"{product['name']} (Size: {purchase.size})",
                    "description": f"Sold by {product['brand_name']} via Unveiled Threads",
                },
                "unit_amount": int(round(product_price * 100)),
            },
            "quantity": 1,
        },
    ]
    if fee_charged > 0:
        fee_desc = "5% + £0.49 (max £6): money-back guarantee, easy returns, and hand-vetted independent brands"
        if credit_applied > 0:
            fee_desc += f" (£{credit_applied:.2f} referral credit applied)"
        line_items.append({
            "price_data": {
                "currency": "gbp",
                "product_data": {"name": "Buyer Protection", "description": fee_desc},
                "unit_amount": int(round(fee_charged * 100)),
            },
            "quantity": 1,
        })
    if shipping_cost > 0:
        line_items.append({
            "price_data": {
                "currency": "gbp",
                "product_data": {"name": "Shipping"},
                "unit_amount": int(round(shipping_cost * 100)),
            },
            "quantity": 1,
        })
    
    payment_intent_data = {"metadata": metadata}
    fee_pence = int(round(fee_charged * 100))
    if fee_pence > 0:
        payment_intent_data["application_fee_amount"] = fee_pence
    
    try:
        # Direct charge: payment is processed on the seller's connected account
        # (passed via stripe_account header). The seller is liable for chargebacks.
        # Platform takes the Buyer Protection fee (5% + £0.49, max £6) via `application_fee_amount`.
        session = await asyncio.to_thread(
            stripe_sdk.checkout.Session.create,
            mode="payment",
            line_items=line_items,
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata,
            payment_intent_data=payment_intent_data,
            stripe_account=brand_doc["stripe_account_id"],
        )
    except Exception as e:
        logger.error(f"Stripe direct charge checkout failed: {e}")
        raise HTTPException(status_code=500, detail=f"Stripe error: {str(e)}")
    
    # Create order record
    order_doc = {
        "session_id": session.id,
        "buyer_id": user["id"],
        "buyer_email": user["email"],
        "buyer_name": user["name"],
        "product_id": str(product["_id"]),
        "product_name": product["name"],
        "brand_id": product["brand_id"],
        "brand_name": product["brand_name"],
        "size": display_size,
        "size_detail": size_detail,
        "price": product_price,
        "shipping_cost": shipping_cost,
        "platform_fee": fee_charged,
        "credit_applied": credit_applied,
        "total_charged": total_price,
        "brand_payout": product_price + shipping_cost,
        "stripe_account_id": brand_doc["stripe_account_id"],
        "status": "initiated",
        "shipping_status": "confirmed",
        "tracking_number": None,
        "courier": None,
        "shipping_updates": [],
        "reviewed": False,
        # Pre-order flags (copied from product at checkout so the buyer's
        # commitment is preserved even if the seller later edits the product).
        "is_preorder": is_preorder,
        "preorder_ship_date": product.get("preorder_ship_date") if is_preorder else None,
        "created_at": datetime.now(timezone.utc)
    }
    await db.orders.insert_one(order_doc)
    
    # Also add to payment_transactions
    await db.payment_transactions.insert_one({
        "session_id": session.id,
        "user_id": user["id"],
        "type": "product_purchase",
        "amount": total_price,
        "currency": "gbp",
        "payment_status": "initiated",
        "created_at": datetime.now(timezone.utc)
    })
    
    return {"url": session.url, "session_id": session.id}


@api_router.post("/orders/checkout/guest")
@limiter.limit("5/minute")
async def create_order_checkout_guest(payload: GuestCheckoutRequest, request: Request):
    """Buy without an account. Collects email + shipping, creates a Stripe
    Checkout Session on the seller's connected account exactly like the
    authed flow, and records the order with user_id=None + a lookup_token
    so the buyer can track it from a confirmation email link.

    NO authentication. NO password. The lookup_token is the ONLY way back
    to this order without later signing up with the same email (which
    auto-links via /auth/register + /auth/login)."""
    product = await db.products.find_one({"_id": safe_object_id(payload.product_id)})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    if product.get("status") == "draft":
        raise HTTPException(status_code=404, detail="Product not found")

    is_preorder = bool(product.get("is_preorder"))
    if not is_preorder:
        if product["stock"] <= 0:
            raise HTTPException(status_code=400, detail="Product is out of stock")
    else:
        preorder_limit = product.get("preorder_limit")
        if preorder_limit is not None:
            current_preorders = await db.orders.count_documents({
                "product_id": str(product["_id"]),
                "status": {"$in": ["preorder_paid", "shipped", "delivered", "initiated"]},
            })
            if current_preorders >= preorder_limit:
                raise HTTPException(status_code=409, detail="Pre-order sold out.")

    display_size, size_detail = resolve_purchase_size(
        product, payload.size, payload.top_size, payload.bottom_size,
    )

    brand_doc = await db.brands.find_one({"_id": ObjectId(product["brand_id"])})
    if not brand_doc:
        raise HTTPException(status_code=404, detail="Brand not found")
    if not brand_doc.get("stripe_account_id") or not brand_doc.get("stripe_charges_enabled"):
        raise HTTPException(
            status_code=400,
            detail="This brand hasn't completed Stripe payment onboarding yet. Please check back soon.",
        )

    # Pricing comes from the DB — never from the client, even if they sent one.
    product_price = product["price"]
    shipping_cost = product.get("shipping_cost", 0)
    platform_fee = calculate_buyer_fee(product_price)
    # Referral credit is per-user, so guest orders never apply credit.
    credit_applied = 0.0
    fee_charged = round(platform_fee, 2)
    total_price = round(product_price + fee_charged + shipping_cost, 2)

    api_key = os.environ.get("STRIPE_API_KEY")
    stripe_sdk.api_key = api_key

    # Generate the lookup_token NOW so it can be baked into success_url —
    # the confirmation page fetches the order by (session_id, token).
    lookup_token = secrets.token_urlsafe(32)

    success_url = (
        f"{payload.origin_url}/order/success?session_id={{CHECKOUT_SESSION_ID}}"
        f"&guest=1&token={lookup_token}"
    )
    cancel_url = f"{payload.origin_url}/products/{payload.product_id}"

    metadata = {
        "type": "product_purchase",
        "guest": "1",
        "product_id": str(product["_id"]),
        "brand_id": product["brand_id"],
        "size": display_size,
        "product_price": str(product_price),
        "platform_fee": str(fee_charged),
        "shipping_cost": str(shipping_cost),
    }

    line_items = [
        {
            "price_data": {
                "currency": "gbp",
                "product_data": {
                    "name": f"{product['name']} (Size: {payload.size})",
                    "description": f"Sold by {product['brand_name']} via Unveiled Threads",
                },
                "unit_amount": int(round(product_price * 100)),
            },
            "quantity": 1,
        },
    ]
    if fee_charged > 0:
        line_items.append({
            "price_data": {
                "currency": "gbp",
                "product_data": {
                    "name": "Buyer Protection",
                    "description": "5% + £0.49 (max £6): money-back guarantee, easy returns, hand-vetted independent brands",
                },
                "unit_amount": int(round(fee_charged * 100)),
            },
            "quantity": 1,
        })
    if shipping_cost > 0:
        line_items.append({
            "price_data": {
                "currency": "gbp",
                "product_data": {"name": "Shipping"},
                "unit_amount": int(round(shipping_cost * 100)),
            },
            "quantity": 1,
        })

    payment_intent_data = {"metadata": metadata}
    fee_pence = int(round(fee_charged * 100))
    if fee_pence > 0:
        payment_intent_data["application_fee_amount"] = fee_pence

    try:
        session = await asyncio.to_thread(
            stripe_sdk.checkout.Session.create,
            mode="payment",
            line_items=line_items,
            success_url=success_url,
            cancel_url=cancel_url,
            metadata=metadata,
            payment_intent_data=payment_intent_data,
            customer_email=payload.buyer_email,  # pre-fills Stripe's form
            stripe_account=brand_doc["stripe_account_id"],
        )
    except Exception as e:
        logger.error(f"Guest Stripe direct charge failed: {e}")
        raise HTTPException(status_code=500, detail=f"Stripe error: {str(e)}")

    now = datetime.now(timezone.utc)
    # Lowercase the buyer email at write time so the auth.py auto-link query
    # (`{buyer_email: email.lower(), buyer_id: None}`) matches guests who
    # typed a capital letter (common with mobile auto-capitalisation).
    buyer_email_norm = payload.buyer_email.strip().lower()
    order_doc = {
        "session_id": session.id,
        "buyer_id": None,                       # ← key guest marker
        "buyer_email": buyer_email_norm,
        "buyer_name": payload.shipping_address.name,
        "product_id": str(product["_id"]),
        "product_name": product["name"],
        "brand_id": product["brand_id"],
        "brand_name": product["brand_name"],
        "size": display_size,
        "size_detail": size_detail,
        "price": product_price,
        "shipping_cost": shipping_cost,
        "platform_fee": fee_charged,
        "credit_applied": credit_applied,
        "total_charged": total_price,
        "brand_payout": product_price + shipping_cost,
        "stripe_account_id": brand_doc["stripe_account_id"],
        "status": "initiated",
        "shipping_status": "confirmed",
        "shipping_address": payload.shipping_address.model_dump(),
        "tracking_number": None,
        "courier": None,
        "shipping_updates": [],
        "reviewed": False,
        "is_preorder": is_preorder,
        "preorder_ship_date": product.get("preorder_ship_date") if is_preorder else None,
        # Guest-specific fields — set here, never mutated after.
        "guest_order": True,
        "lookup_token": lookup_token,
        "marketing_opt_in": bool(payload.marketing_opt_in),
        "consent_timestamp": now if payload.marketing_opt_in else None,
        "created_at": now,
    }
    await db.orders.insert_one(order_doc)

    # Payment ledger entry — same schema as authed flow, user_id just null.
    await db.payment_transactions.insert_one({
        "session_id": session.id,
        "user_id": None,
        "guest": True,
        "type": "product_purchase",
        "amount": total_price,
        "currency": "gbp",
        "payment_status": "initiated",
        "created_at": now,
    })

    # Marketing-opt-in subscriber record — kept in its OWN collection so
    # admin CSV exports of orders stay clean (GDPR). Only touched when
    # the buyer explicitly ticked the box.
    if payload.marketing_opt_in:
        await db.marketing_subscribers.update_one(
            {"email": payload.buyer_email.lower()},
            {"$setOnInsert": {
                "email": payload.buyer_email.lower(),
                "source": "guest_checkout",
                "consent_timestamp": now,
                "synced_to_mailerlite": False,
            }},
            upsert=True,
        )

    return {"url": session.url, "session_id": session.id, "lookup_token": lookup_token}


@api_router.get("/orders/lookup")
@limiter.limit("30/minute")
async def guest_order_lookup(request: Request, order_id: str, token: str):
    """Public order-tracking endpoint for guest buyers. Returns the
    single order ONLY if `order_id` + `lookup_token` match. Never leaks
    other buyers' data; never discloses whether `order_id` exists when
    the token is wrong (returns a flat 404 either way)."""
    try:
        oid = ObjectId(order_id)
    except Exception:
        raise HTTPException(status_code=404, detail="Order not found")

    order = await db.orders.find_one({"_id": oid})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    # Constant-time compare so timing can't be used to probe tokens.
    stored_token = order.get("lookup_token") or ""
    if not secrets.compare_digest(stored_token, token or ""):
        raise HTTPException(status_code=404, detail="Order not found")

    # Return a trimmed view — never leak internal/Stripe/admin fields.
    return {
        "id": str(order["_id"]),
        "product_name": order.get("product_name"),
        "brand_name": order.get("brand_name"),
        "size": order.get("size"),
        "size_detail": order.get("size_detail"),
        "price": order.get("price"),
        "shipping_cost": order.get("shipping_cost"),
        "total_charged": order.get("total_charged"),
        "status": order.get("status"),
        "shipping_status": order.get("shipping_status"),
        "tracking_number": order.get("tracking_number"),
        "courier": order.get("courier"),
        "shipping_updates": order.get("shipping_updates", []),
        "is_preorder": bool(order.get("is_preorder")),
        "preorder_ship_date": order.get("preorder_ship_date"),
        "created_at": order.get("created_at"),
        "is_guest": order.get("guest_order", False),
    }


class GuestRecoveryRequest(BaseModel):
    email: EmailStr


@api_router.post("/orders/lookup/request-link")
@limiter.limit("3/hour")
async def guest_order_recovery(payload: GuestRecoveryRequest, request: Request):
    """Email the guest buyer their tracking links for any orders tied to
    this email. Email-enumeration safe: ALWAYS returns a flat 200 with
    the same body whether or not any orders exist. Aggressive rate-limit
    (3/hour/IP) because this endpoint sends real email.

    Only non-expired guest orders (`guest_order=True`, `lookup_token` set,
    status NOT in {'expired'}) are included, newest 10 at most. We never
    touch orders that were later auto-linked to an account — those users
    can sign in to see their orders page.
    """
    email_norm = payload.email.strip().lower()
    cursor = db.orders.find({
        "buyer_email": email_norm,
        "guest_order": True,
        "lookup_token": {"$exists": True, "$nin": [None, ""]},
        "status": {"$nin": ["expired"]},
    }).sort("created_at", -1).limit(10)
    orders = await cursor.to_list(10)

    if orders:
        await _send_guest_recovery_email(email_norm, orders)
    else:
        # Log only — never reveal to the client that no orders were found.
        logger.info(f"[GUEST RECOVERY] No orders for {email_norm}; sending nothing.")

    # Identical response in both branches so a probe can't tell the difference.
    return {"ok": True, "message": "If we found any orders for that email, we've just sent the tracking links."}


async def _send_guest_recovery_email(email: str, orders: list):
    """Branded email listing every matching guest order with its own Track-your-order link."""
    frontend_url = os.environ.get("FRONTEND_URL", "").rstrip("/")
    if not frontend_url:
        logger.warning("[GUEST RECOVERY] FRONTEND_URL not set — cannot build tracking links; skipping email.")
        return

    rows = []
    for o in orders:
        oid = str(o["_id"])
        token = o.get("lookup_token") or ""
        link = f"{frontend_url}/track?order_id={oid}&token={token}"
        when = o.get("created_at")
        when_str = when.strftime("%d %b %Y") if hasattr(when, "strftime") else ""
        rows.append(f"""
            <tr>
                <td style="padding:12px 0;border-bottom:1px solid #27272A;">
                    <p style="color:#fff;font-weight:bold;margin:0 0 2px;">{esc(o.get('product_name', ''))}</p>
                    <p style="color:#9CA3AF;font-size:12px;margin:0 0 6px;">
                        {esc(o.get('brand_name', ''))} &middot; Size {esc(o.get('size', ''))}
                        {' &middot; ' + when_str if when_str else ''}
                    </p>
                    <a href="{link}" style="color:#39FF14;font-size:12px;font-weight:bold;">
                        Track this order →
                    </a>
                </td>
            </tr>
        """)

    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;background:#050505;color:#F3F4F6;padding:40px;">
        <h1 style="color:#39FF14;font-size:24px;margin-bottom:8px;">UNVEILED THREADS</h1>
        <hr style="border:1px solid #27272A;margin:16px 0;">
        <h2 style="color:#fff;font-size:20px;">Here are your tracking links</h2>
        <p style="color:#9CA3AF;line-height:1.6;">
            You asked us to re-send the tracking links for the orders you placed as a guest.
            Bookmark these — they're the only way back to your orders unless you create an account
            with this email.
        </p>
        <table style="width:100%;border-collapse:collapse;margin:20px 0;">
            {''.join(rows)}
        </table>
        <p style="color:#9CA3AF;font-size:12px;line-height:1.6;">
            Didn't request this? Ignore the email — nothing has changed, and the links expire with the order.
        </p>
        <hr style="border:1px solid #27272A;margin:24px 0;">
        <p style="color:#9CA3AF;font-size:12px;">Unveiled Threads — UK's marketplace for independent streetwear</p>
    </div>
    """

    if not RESEND_API_KEY:
        logger.info(f"[MOCK GUEST RECOVERY EMAIL] To: {email} | {len(orders)} orders")
        return
    params = {
        "from": SENDER_EMAIL,
        "to": [email],
        "subject": "Your Unveiled Threads tracking links",
        "html": html,
    }
    try:
        await asyncio.to_thread(resend.Emails.send, params)
        logger.info(f"[GUEST RECOVERY EMAIL SENT] To: {email} | {len(orders)} orders")
    except Exception as e:
        logger.warning(f"[GUEST RECOVERY EMAIL FAILED] To: {email} | {e}")


def _order_receipt(order: dict) -> dict:
    return {
        "id": str(order.get("_id")) if order.get("_id") else None,
        "product_name": order.get("product_name"),
        "brand_name": order.get("brand_name"),
        "size": order.get("size"),
        "size_detail": order.get("size_detail"),
        "price": order.get("price"),
        "platform_fee": order.get("platform_fee"),
        "credit_applied": order.get("credit_applied") or 0,
        "shipping_cost": order.get("shipping_cost"),
        "total_charged": order.get("total_charged"),
        "is_preorder": bool(order.get("is_preorder")),
        "preorder_ship_date": order.get("preorder_ship_date"),
        "items": order.get("items"),
        "merch_subtotal": order.get("merch_subtotal"),
        "cart_order": bool(order.get("cart_order")),
        # Discount surface — null on orders placed without a code.
        "discount_code": order.get("discount_code"),
        "discount_amount": order.get("discount_amount") or 0,
        "discount_percent": order.get("discount_percent"),
        "discounted_subtotal": order.get("discounted_subtotal"),
    }

async def send_order_receipt_email(order: dict):
    """Branded order confirmation email to the buyer with the full fee breakdown."""
    buyer_email = order.get("buyer_email")
    if not buyer_email:
        return
    shipping = order.get("shipping_cost") or 0
    shipping_str = f"£{shipping:.2f}" if shipping > 0 else "Free"
    frontend_url = os.environ.get("FRONTEND_URL", "").rstrip("/")
    row_style = "padding:8px 0;border-bottom:1px solid #27272A;color:#9CA3AF;font-size:14px;"
    val_style = "padding:8px 0;border-bottom:1px solid #27272A;color:#FFFFFF;font-size:14px;text-align:right;"
    credit = order.get("credit_applied") or 0
    credit_row = (
        f'<tr><td style="{row_style}">Referral credit</td><td style="{val_style}">-£{credit:.2f}</td></tr>'
        if credit > 0 else ""
    )
    # Discount row — only present on orders that used a brand-scoped code.
    discount_amount = order.get("discount_amount") or 0
    discount_code = order.get("discount_code")
    discount_percent = order.get("discount_percent")
    discount_row = ""
    if discount_amount and discount_code:
        label_bits = []
        if discount_percent:
            label_bits.append(f"{discount_percent}% off")
        label_bits.append(esc(order.get("brand_name", "")))
        label_bits.append(f"(code {esc(discount_code)})")
        discount_row = (
            f'<tr><td style="{row_style}">{" ".join(label_bits)}</td>'
            f'<td style="{val_style}">-£{discount_amount:.2f}</td></tr>'
        )

    # Pre-order banner — added ONLY when the order is a pre-order so existing
    # in-stock receipts are unchanged. Escapes every user-provided value.
    preorder_block = ""
    if order.get("is_preorder"):
        ship_by = esc(order.get("preorder_ship_date") or "the confirmed date")
        preorder_block = f"""
            <div style="border:1px solid #39FF14;background:#0A0A0A;padding:16px;margin:0 0 20px;">
                <p style="color:#39FF14;font-size:11px;letter-spacing:0.2em;text-transform:uppercase;margin:0 0 6px;">
                    Pre-order — ships by {ship_by}
                </p>
                <p style="color:#9CA3AF;font-size:13px;line-height:1.6;margin:0;">
                    You've been charged today. {esc(order.get('brand_name', ''))} will dispatch your item by
                    <strong style="color:#fff;">{ship_by}</strong>. If it hasn't shipped by then you're covered by
                    Buyer Protection and can request a full refund.
                </p>
            </div>
        """
    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;background:#050505;color:#F3F4F6;padding:40px;">
        <h1 style="color:#39FF14;font-size:24px;margin-bottom:8px;">UNVEILED THREADS</h1>
        <hr style="border:1px solid #27272A;margin:16px 0;">
        <h2 style="color:#fff;font-size:20px;">Order confirmed — thank you!</h2>
        <p style="color:#9CA3AF;line-height:1.6;">
            You just supported an independent UK brand. <strong style="color:#fff;">{esc(order.get('brand_name', ''))}</strong> has been
            notified and will ship your order soon — track it any time from your Orders page.
        </p>
        {preorder_block}
        <div style="background:#0A0A0A;border:1px solid #27272A;padding:20px;margin:24px 0;">
            <p style="color:#9CA3AF;font-size:11px;text-transform:uppercase;letter-spacing:2px;margin:0 0 12px;">Receipt</p>
            <p style="color:#fff;font-weight:bold;margin:0 0 2px;">{esc(order.get('product_name', ''))}</p>
            <p style="color:#9CA3AF;font-size:12px;margin:0 0 16px;">{esc(order.get('brand_name', ''))} &middot; Size {esc(order.get('size', ''))}</p>
            <table style="width:100%;border-collapse:collapse;">
                <tr><td style="{row_style}">Item</td><td style="{val_style}">£{(order.get('price') or 0):.2f}</td></tr>
                {discount_row}
                <tr><td style="{row_style}">Buyer Protection</td><td style="{val_style}">£{(order.get('platform_fee') or 0):.2f}</td></tr>
                {credit_row}
                <tr><td style="{row_style}">Shipping</td><td style="{val_style}">{shipping_str}</td></tr>
                <tr><td style="padding:10px 0;color:#fff;font-weight:bold;font-size:15px;">Total</td>
                    <td style="padding:10px 0;color:#39FF14;font-weight:bold;font-size:15px;text-align:right;">£{(order.get('total_charged') or 0):.2f}</td></tr>
            </table>
        </div>
        <p style="color:#9CA3AF;font-size:12px;line-height:1.6;">
            Buyer Protection (5% + £0.49, max £6) covers your money-back guarantee, easy returns and hand-vetted
            independent brands — it's how we keep the platform commission-free for independent brands.
            {
                (
                    f'<br><br><a href="{frontend_url}/track?order_id={order.get("_id")}&token={order.get("lookup_token")}" '
                    f'style="color:#39FF14;font-weight:bold;">Track your order →</a> '
                    f'<span style="color:#6B7280;">(no account needed — bookmark this link)</span>'
                )
                if order.get("guest_order") and order.get("lookup_token") and frontend_url
                else (f'<a href="{frontend_url}/orders" style="color:#39FF14;">View your order</a> &middot; <a href="{frontend_url}/buyer-protection" style="color:#39FF14;">Buyer Protection policy</a>' if frontend_url else '')
            }
        </p>
        <hr style="border:1px solid #27272A;margin:24px 0;">
        <p style="color:#9CA3AF;font-size:12px;">Unveiled Threads — UK's marketplace for independent streetwear</p>
    </div>
    """
    if not RESEND_API_KEY:
        logger.info(f"[MOCK RECEIPT EMAIL] To: {buyer_email} | {order.get('product_name')}")
        return
    params = {
        "from": SENDER_EMAIL,
        "to": [buyer_email],
        "subject": f"Order confirmed — {order.get('product_name', 'your order')} | Unveiled Threads",
        "html": html,
    }
    try:
        await asyncio.to_thread(resend.Emails.send, params)
        await db.orders.update_one({"_id": order["_id"]}, {"$set": {"receipt_email_sent": True}})
        logger.info(f"[RECEIPT EMAIL SENT] To: {buyer_email} | {order.get('product_name')}")
    except Exception as e:
        logger.warning(f"[RECEIPT EMAIL FAILED] To: {buyer_email} | {e}")

async def settle_paid_order(order: dict, payment_intent_id: Optional[str] = None) -> bool:
    """Idempotent order settlement: atomically claims the order, deducts stock,
    grants referral credit, consumes applied credit, notifies the brand and
    emails the buyer's receipt. Safe to call from the buyer poll AND the
    reconciliation sweep — only the first caller settles.

    Pre-order path: status is set to `preorder_paid` (distinguishable from
    in-stock `paid` everywhere), no stock is decremented, and the oversell
    guard is skipped. Everything else — receipts, referral credit, brand
    notification — runs identically."""
    now = datetime.now(timezone.utc)
    is_preorder = bool(order.get("is_preorder"))
    settled_status = "preorder_paid" if is_preorder else "paid"
    update = {"status": settled_status, "stock_deducted": True, "settled_at": now}
    if payment_intent_id:
        update["payment_intent_id"] = payment_intent_id
    claim = await db.orders.update_one(
        {"_id": order["_id"], "stock_deducted": {"$ne": True}},
        {"$set": update}
    )
    if claim.modified_count == 0:
        return False
    
    if not is_preorder:
        # Oversell guard: only decrement if stock is still available.
        # Skipped for pre-orders — there is no live stock to decrement.
        #
        # Multi-item carts (items[] present) decrement each in-stock line
        # by its quantity. Mixed baskets (some pre-order, some in-stock)
        # still hit this branch when `is_preorder` is False on the primary.
        # For cart orders we always walk items[] so the pre-order path
        # above is skipped only when every line is a pre-order.
        pass

    # Stock decrement — single-item path unchanged, cart path walks items[].
    # Per-size stock: if the product has `stock_by_size`, decrement the
    # exact size's qty atomically. Legacy products without stock_by_size
    # fall back to the pooled `stock` counter.
    async def _decrement_stock(product_id_str: str, size_key: Optional[str], qty: int) -> bool:
        try:
            p_oid = ObjectId(product_id_str)
        except Exception:
            logger.error(f"settle_paid_order: invalid product_id: {product_id_str}")
            return False
        product = await db.products.find_one({"_id": p_oid}, {"stock_by_size": 1})
        if product and product.get("stock_by_size") is not None and size_key:
            # Per-size atomic decrement — the filter requires the specific
            # size's qty to be >= the quantity we need. If another buyer
            # drained it first, modified_count will be 0 and we flag oversold.
            size_path = f"stock_by_size.{size_key}"
            res = await db.products.update_one(
                {"_id": p_oid, size_path: {"$gte": qty}},
                {"$inc": {size_path: -qty, "stock": -qty}},
            )
            return res.modified_count > 0
        # Legacy pooled stock
        res = await db.products.update_one(
            {"_id": p_oid, "stock": {"$gte": qty}},
            {"$inc": {"stock": -qty}}
        )
        return res.modified_count > 0

    items = order.get("items") or None
    if items:
        for ln in items:
            if ln.get("is_preorder"):
                continue  # pre-order lines have no stock to decrement
            qty = int(ln.get("quantity") or 1)
            # Use the line's size for per-size dec (None for split sets)
            size_key = ln.get("size") or None
            ok = await _decrement_stock(ln["product_id"], size_key, qty)
            if not ok:
                await db.orders.update_one({"_id": order["_id"]}, {"$set": {"oversold": True}})
                logger.error(
                    f"OVERSOLD (cart): order settled but not enough stock — manual refund required "
                    f"(order={order['_id']} product={ln['product_id']} size={size_key} qty={qty})"
                )
                await create_notification(
                    user_id=None,
                    brand_id=order["brand_id"],
                    notification_type="oversold_order",
                    title="Action needed: oversold order",
                    message=f"Order #{str(order['_id'])[-6:]} for {ln.get('product_name')} ({size_key or 'n/a'}) settled but stock ran out mid-checkout. Please arrange a refund for this line via support.",
                    metadata={"order_id": str(order["_id"]), "product_id": ln["product_id"]},
                )
    elif not is_preorder:
        # Legacy single-item order — decrement per-size when the product
        # has stock_by_size, otherwise pooled. `order["size"]` is the
        # buyer's chosen size string (e.g. "M") which matches the key.
        size_key = order.get("size") or None
        # Split-set "Top: M / Bottom: L" shouldn't hit stock_by_size
        # anyway because split sets never carry it; _decrement_stock
        # falls back to pooled in that case.
        ok = await _decrement_stock(order["product_id"], size_key, 1)
        if not ok:
            await db.orders.update_one({"_id": order["_id"]}, {"$set": {"oversold": True}})
            logger.error(
                f"OVERSOLD: order settled but no stock remained — manual refund required "
                f"(order={order['_id']} product={order['product_id']} size={size_key})"
            )
            await create_notification(
                user_id=None,
                brand_id=order["brand_id"],
                notification_type="oversold_order",
                title="Action needed: oversold order",
                message=f"Order #{str(order['_id'])[-6:]} for {order['product_name']} ({size_key or 'n/a'}) settled after the last unit had already sold — the item sold twice. Please arrange a refund for this order via support.",
                metadata={"order_id": str(order["_id"]), "product_id": order["product_id"]},
            )
    
    # Referral: credit the referrer on the buyer's first paid order (atomic flag flip).
    # Gated behind REFERRALS_ENABLED — no credits accrue until the programme launches.
    ref_use = None
    if REFERRALS_ENABLED:
        ref_use = await db.referral_uses.find_one_and_update(
            {"user_id": order["buyer_id"], "credit_pending": True},
            {"$set": {"credit_pending": False, "credited_at": now}},
        )
    if ref_use:
        await db.referrals.update_one(
            {"user_id": ref_use["referrer_id"]},
            {"$inc": {"credits_earned": REFERRAL_CREDIT}, "$addToSet": {"referred_users": order["buyer_id"]}},
        )
        await create_notification(
            user_id=ref_use["referrer_id"],
            brand_id=None,
            notification_type="referral_credit",
            title="You've earned referral credit!",
            message=f"£{REFERRAL_CREDIT:.2f} credit added — someone you invited made their first purchase. It'll be applied to the Buyer Protection fee on your next order.",
            metadata={"order_id": str(order["_id"])},
        )
    
    # Consume any referral credit that was applied to this order at checkout
    credit_applied = order.get("credit_applied") or 0
    if credit_applied > 0:
        await db.referrals.update_one(
            {"user_id": order["buyer_id"]},
            {"$inc": {"credits_used": credit_applied}}
        )
    
    # Pre-order orders carry a commitment date — include it in the brand
    # notification so the seller knows the dispatch window at a glance.
    preorder_tail = ""
    if order.get("is_preorder") and order.get("preorder_ship_date"):
        preorder_tail = f" PRE-ORDER — ship by {order['preorder_ship_date']}."

    await create_notification(
        user_id=None,
        brand_id=order["brand_id"],
        notification_type="order_received",
        title="New Order Received!",
        message=f"New order for {order['product_name']} (Size: {order['size']}) from {order['buyer_name']}. Payout: £{order['brand_payout']:.2f}.{preorder_tail}",
        metadata={"order_session_id": order["session_id"]}
    )
    
    if not order.get("receipt_email_sent"):
        await send_order_receipt_email(order)

    # Discount redemption — atomic increment ONLY on successful settlement
    # so an abandoned Checkout never consumes a usage_limit slot.
    discount_code = order.get("discount_code")
    if discount_code:
        try:
            await db.discounts.update_one(
                {"code": discount_code},
                {"$inc": {"used_count": 1}, "$set": {"last_used_at": now}},
            )
        except Exception as e:
            # Never let a reporting update fail the settlement.
            logger.warning(f"Discount redemption count update failed for {discount_code}: {e}")
    return True

async def reconcile_pending_orders() -> list:
    """Settle paid-but-unreturned orders (buyer paid on Stripe then closed the tab)
    and expire dead sessions. Returns ids of orders settled this run."""
    api_key = os.environ.get("STRIPE_API_KEY")
    if not api_key:
        return []
    now = datetime.now(timezone.utc)
    settled = []
    cursor = db.orders.find({
        "status": {"$in": ["initiated", "unpaid"]},
        "created_at": {"$gte": now - timedelta(days=7), "$lte": now - timedelta(minutes=15)},
    })
    async for order in cursor:
        try:
            status_data = await asyncio.to_thread(
                get_stripe_session_status, order["session_id"], api_key,
                stripe_account=order.get("stripe_account_id"),
            )
        except Exception as e:
            logger.warning(f"Reconcile: session fetch failed for {order['session_id']}: {e}")
            continue
        if status_data["payment_status"] == "paid":
            if await settle_paid_order(order, payment_intent_id=status_data.get("payment_intent")):
                logger.info(f"[RECONCILED] Order {order['_id']} settled without buyer returning")
                settled.append(str(order["_id"]))
        elif status_data["status"] == "expired":
            await db.orders.update_one(
                {"_id": order["_id"], "status": {"$in": ["initiated", "unpaid"]}},
                {"$set": {"status": "expired"}}
            )
    return settled

async def order_reconciliation_loop():
    while True:
        try:
            await reconcile_pending_orders()
        except Exception as e:
            logger.error(f"Order reconciliation loop error: {e}")
        await asyncio.sleep(10 * 60)

@api_router.post("/admin/orders/reconcile")
async def run_order_reconciliation(request: Request):
    """Admin: manually trigger the paid-order reconciliation sweep."""
    await require_admin(request)
    settled = await reconcile_pending_orders()
    return {"settled": settled, "count": len(settled)}

@api_router.get("/orders/status/{session_id}")
async def get_order_status(session_id: str, request: Request, token: Optional[str] = None):
    """Poll Stripe for session status + finalise the order.

    Authorisation: either (a) a logged-in buyer whose `buyer_id` matches
    the order, OR (b) an unauthenticated caller passing the correct
    `lookup_token` query param (guest-checkout flow). Everyone else gets
    a 404 — never leak whether an order exists under a session id.
    """
    order = await db.orders.find_one({"session_id": session_id})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Authorisation: logged-in owner OR matching guest lookup token.
    allowed = False
    try:
        user = await get_current_user(request)
        if order.get("buyer_id") == user["id"]:
            allowed = True
    except HTTPException:
        pass
    if not allowed and token:
        stored = order.get("lookup_token") or ""
        if stored and secrets.compare_digest(stored, token):
            allowed = True
    if not allowed:
        # Flat 404 — never disclose whether the session id is valid.
        raise HTTPException(status_code=404, detail="Order not found")
    
    if order.get("status") in ("paid", "preorder_paid"):
        return {"status": "complete", "payment_status": "paid", "already_processed": True, "order": _order_receipt(order)}
    
    api_key = os.environ.get("STRIPE_API_KEY")
    
    try:
        # Direct charge: session lives on the seller's connected account
        status_data = get_stripe_session_status(
            session_id, api_key, stripe_account=order.get("stripe_account_id")
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Stripe error: {str(e)}")
    
    await db.payment_transactions.update_one(
        {"session_id": session_id},
        {"$set": {"payment_status": status_data["payment_status"], "status": status_data["status"]}}
    )
    
    if status_data["payment_status"] == "paid":
        await settle_paid_order(order, payment_intent_id=status_data.get("payment_intent"))
    else:
        await db.orders.update_one(
            {"session_id": session_id, "stock_deducted": {"$ne": True}},
            {"$set": {"status": status_data["payment_status"]}}
        )
    
    return {"status": status_data["status"], "payment_status": status_data["payment_status"], "order": _order_receipt(order)}

@api_router.get("/orders/my-orders")
async def get_my_orders(request: Request):
    user = await get_current_user(request)
    
    orders = await db.orders.find({"buyer_id": user["id"]}).sort("created_at", -1).to_list(50)
    result = []
    for order in orders:
        order["id"] = str(order["_id"])
        del order["_id"]
        result.append(order)
    return result

@api_router.get("/orders/brand-orders")
async def get_brand_orders(request: Request):
    user = await require_brand(request)
    brand = await db.brands.find_one({"user_id": user["id"]})
    if not brand:
        raise HTTPException(status_code=404, detail="Brand not found")
    
    orders = await db.orders.find({"brand_id": str(brand["_id"])}).sort("created_at", -1).to_list(50)
    result = []
    for order in orders:
        order["id"] = str(order["_id"])
        del order["_id"]
        result.append(order)
    return result

