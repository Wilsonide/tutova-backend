# Tutova business payout setup (Paystack)

This setup is deliberately separate from tutors registering their own receiving bank accounts.

## 1. Paystack business account prerequisites

In the Paystack Dashboard, select the correct environment (Test first, Live only after testing).

- Complete the business verification/registration requirements for **Tutova Learning Ltd**.
- Confirm the integration is not a Starter business and that Transfers are enabled.
- Confirm there is no payout/transfer hold on the integration.
- Configure Tutova's business settlement bank account in Paystack.
- Ensure the Paystack integration has a funded NGN balance before any real tutor transfer. Transfers are debited from the Paystack integration balance, not from an arbitrary tutor bank account.
- Keep transfer OTP approval enabled initially. The current Tutova flow supports an admin entering the OTP sent to the business owner.

Paystack's transfer checks include registered-business status, payout holds, recipient validity and sufficient balance (including transfer fees). Tutova cannot independently override Paystack's eligibility decision.

## 2. Backend environment

Keep all credentials server-side. Never add the secret key to the frontend, source control, or a chat message.

```env
PAYMENT_PROVIDER=PAYSTACK
PAYSTACK_SECRET_KEY=sk_test_...   # use test key while testing
PAYSTACK_PUBLIC_KEY=pk_test_...   # checkout public key
PAYSTACK_BASE_URL=https://api.paystack.co
PAYOUTS_ENABLED=true              # deployment-level kill switch; DB admin activation is still required
```

For production, replace the test keys with the matching live keys in the backend deployment environment. Do not mix test and live keys. The backend validates that a Paystack secret key is present when Paystack is selected.

## 3. Webhook

In the matching Paystack environment, configure the webhook URL:

`https://YOUR_DEPLOYED_API_HOST/api/v1/payments/webhook`

Use the actual deployed API host and API prefix if yours differs. Subscribe to:

- `charge.success`
- `charge.failed`
- `transfer.success`
- `transfer.failed`
- `transfer.reversed`
- `refund.pending`
- `refund.processed`
- `refund.failed`

Tutova verifies the `x-paystack-signature` against the exact raw request body. Transfer statuses are reconciled against Paystack before being recorded.

## 4. Run the database migration

```powershell
alembic upgrade head
```

The new migration creates `business_payout_configuration`. It starts disabled. It does not activate payouts automatically.

## 5. Explicit activation in Tutova Admin

Open **Admin → Payments → Business payout configuration**.

1. Confirm the displayed provider mode is `TEST` while testing.
2. Enter the exact registered legal business name.
3. Confirm the registered business status in Paystack.
4. Confirm Transfers are enabled and there is no payout hold.
5. Confirm the business settlement account is configured in Paystack.
6. Confirm the production webhook URL and transfer events are configured in the same Paystack environment.
7. Refresh Paystack checks. Tutova must successfully retrieve the bank directory and NGN balance endpoint.
8. Select **Explicitly enable tutor payouts**. This action is recorded in the database with the admin user and timestamp.

The dashboard cannot query Paystack's internal business verification/payout-hold status, so those items are explicit administrator attestations. Paystack remains the final authority and can still reject transfers.

## 6. Tutor bank destination

Once business payouts are enabled, each tutor can:

1. Open Earnings & Payouts.
2. Select a bank from Paystack's Nigerian bank directory.
3. Enter the account number and account name.
4. Save the destination.

The backend resolves the account through Paystack before creating a transfer recipient. It rejects a name mismatch. Tutova stores the Paystack recipient code and masked account details, not the raw account number.

## 7. Payout lifecycle

1. A tutor requests an eligible earning after the existing lesson completion and learner acknowledgement rules pass.
2. An admin reviews and processes the payout.
3. Tutova checks its available NGN Paystack balance and initiates the transfer.
4. If Paystack returns `otp`, the admin enters the OTP sent to the business owner and finalizes the transfer.
5. Tutova reconciles the final state through signed `transfer.success`, `transfer.failed`, or `transfer.reversed` webhooks and the verify endpoint.
6. Uncertain transfers must be verified before retrying. Do not create a new reference to retry an uncertain transfer.

## 8. Safe test-to-live rollout

- Test bank resolution and recipient creation with Paystack's test-mode test details.
- Test one small transfer and OTP flow in test mode.
- Verify success/failure handling and the tutor payout history.
- Switch both backend keys and the Paystack dashboard webhook to Live.
- Re-run the business readiness checks and explicitly activate in the Live environment.
- Fund the Paystack NGN balance before processing live tutor payouts.

A successful test-mode transfer is not evidence that the Live business has been approved for transfers or has available funds.
