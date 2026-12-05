# Paystack payout test handoff

The latest uploaded backend archive is the source of truth for this update.

## Verified externally in Paystack Test Mode
- Bank directory request succeeded (299 banks returned).
- NGN balance request succeeded.
- Zenith Bank test account `1000000001` / bank code `057` resolved to `QA TEST`.
- A test transfer recipient was created successfully and Paystack returned an `RCP_...` recipient code.

The recipient created by a standalone test script is a Paystack-side object only. It is not automatically saved as a `PayoutRecipient` in Tutova's database. For an end-to-end Tutova payout, configure the tutor's payout destination through the authenticated Tutova flow so the recipient code is stored against that tutor.

## Safety changes in this update
- Payout processing now rejects missing or inactive stored recipients.
- Payout processing is restricted to NGN.
- The Paystack transfer response must match the recorded reference, amount and currency before Tutova can mark it paid.
- OTP finalization now also checks the returned currency against the payout record.
- The balance error message no longer claims that provider fees have already been included in Tutova's balance comparison.

No booking, payment collection, earnings calculation, learner acknowledgement, refund, or commission policy was intentionally changed.

## Tests
- Full backend test suite: 34 passed.
- Paystack payout adapter tests: 5 passed.

## Next controlled test
1. Confirm the payout feature gate and admin business payout configuration are enabled in Test Mode only.
2. Save the test beneficiary through the tutor payout-destination endpoint/UI so Tutova stores the recipient code.
3. Use a payout record that has passed Tutova's existing completion, learner acknowledgement, dispute and admin-review checks.
4. Process only that test payout from the admin payout screen/API.
5. If Paystack returns `otp`, use the transfer code and OTP finalization flow. Otherwise verify the transfer reference before interpreting its final state.
6. Never retry an uncertain transfer until the original reference has been verified.
