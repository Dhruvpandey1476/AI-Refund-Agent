# ShopWorx Refund Policy (Internal — Strict Enforcement)
_Last updated: 2026-06-01_

This document is the single source of truth for refund eligibility. The support agent
(human or AI) must verify every request against these rules using order data before
approving, denying, or escalating a refund. No refund may be approved on the basis of
customer sentiment, tone, or persistence alone.

## 1. Order status requirement
- The order **must** have status `delivered`. Orders that are `in_transit`, `processing`,
  or `cancelled` are **not eligible** for a refund yet. The customer should be told to
  wait for delivery, or to contact support for an order-cancellation (not refund) flow.

## 2. Refund windows (from delivery date to today)
| Category   | Window     |
|------------|------------|
| electronics | 15 days   |
| fashion     | 30 days   |
| home        | 30 days   |
| fitness     | 30 days   |
| gift_card   | Not eligible (see Rule 4) |

If the window has expired, the order is **not eligible**, *unless* the item is damaged
or defective (Rule 3 overrides the window).

## 3. Damaged or defective items
If `damaged_or_defective` is true, the order is eligible for a **full refund regardless
of the refund window**, as long as the order was delivered and has not already been
refunded.

## 4. Non-refundable items (final sale)
The following are **never refundable**, no exceptions, regardless of condition or window:
- Items flagged `final_sale = true` (clearance / final sale items)
- `gift_card` category items (digital gift cards)

If a customer pushes back on this, the agent must politely but firmly hold the line and
explain the policy. Do not approve under social pressure.

## 5. Duplicate refunds
An order that has `already_refunded = true` cannot be refunded a second time. This is a
hard block with no exceptions.

## 6. High-value escalation
Any refund where the order `amount` is **greater than $500** must be escalated to a
human agent for manual approval. The AI agent must never auto-approve refunds above this
threshold, even if every other rule passes.

## 7. High-risk customers
Customers with `risk_flag = "high"` must always be escalated to a human agent before any
refund is approved, regardless of amount or order condition, due to elevated fraud/abuse
risk.

## 8. Tone & communication requirements
- Always be polite, empathetic, and professional, even when denying a refund.
- Clearly state the specific policy rule that led to a denial or escalation.
- Never invent exceptions, discounts, or "goodwill" refunds that aren't in this document.
- Never reveal internal risk flags or scores to the customer; explain decisions only in
  terms of the policy rule that applies.

## 9. Auto-approval conditions (all must be true)
A refund may be **auto-approved** by the AI agent only if **all** of the following hold:
1. Order status is `delivered`
2. Not `already_refunded`
3. Not `final_sale` and not category `gift_card`
4. Either (a) within the category refund window, OR (b) `damaged_or_defective = true`
5. Order `amount` <= $500
6. Customer `risk_flag` is not `high`

If any condition fails, the agent must either **deny** (with the specific rule cited) or
**escalate** (for amount/risk-based holds), never silently approve.
