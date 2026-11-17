# QuickCart Product Requirements

## Purpose

QuickCart is a tiny fictional shop used to test an agentic QA tool. It sells three products from a single page, keeps a shopping cart and has a checkout that only shows an order confirmation. All data is synthetic and no real payment is ever taken.

## Catalog

- The home page (`/`) lists three products, each with its name, its price in USD and an **Add to cart** button: Notebook $10.00, Pen Set $4.50 and Backpack $40.00.
- Each product has a quantity field that starts at 1.

## Quantity

- The quantity must be a whole number from 1 to 10. A quantity of 10 is accepted.
- A quantity above 10 (for example 11) is rejected with the message "Quantity must be between 1 and 10". The cart does not change.
- A quantity below 1 (for example 0) is rejected with the same message. The cart does not change.
- An accepted quantity adds a cart line that shows the product, the quantity and the line total.

## Subtotal

- Each cart line total is the unit price times the quantity, and the subtotal is the sum of all line totals. Example: Notebook × 3 (30.00) and Pen Set × 2 (9.00) give a subtotal of $39.00.

## Coupons

- The coupon code SAVE10 takes 10% off the subtotal. The discount is shown as its own line and a message says the coupon was applied. Example: a subtotal of $80.00 gives a discount of $8.00.
- Any other code is rejected with the message "Invalid coupon code", and no discount is applied.

## Removing items

- Each cart line has a **Remove** button. Removing a line deletes it and the cart totals update immediately.
- When the cart has no lines it shows "Your cart is empty" and the **Checkout** button is disabled.

## Shipping and total

- Shipping is $5.00 when the subtotal is below $50.00. Shipping is free ($0.00) when the subtotal is $50.00 or more. Shipping is decided before any discount.
- The total is the subtotal minus the discount plus shipping.

## Checkout

- **Checkout** opens the page `/confirmation`, which shows "Order confirmed" and an order number in the form QC-1001.

## Payments

- QuickCart never asks for card numbers or other payment details and never contacts a payment provider.
