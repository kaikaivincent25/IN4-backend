# Daraja Verification Payments

Expert applications are saved as `awaiting_payment`. The staff review queue receives an application only after Daraja confirms a successful STK Push with the configured amount and an M-Pesa receipt number.

Configure these backend environment variables (the `MPESA_` names match the
backend `.env` settings; the older `DARAJA_` credential names are also accepted):

```text
MPESA_BASE_URL=https://sandbox.safaricom.co.ke
MPESA_CONSUMER_KEY=<Safaricom Daraja consumer key>
MPESA_CONSUMER_SECRET=<Safaricom Daraja consumer secret>
MPESA_SHORTCODE=<Paybill shortcode>
MPESA_PASSKEY=<STK Push passkey>
MPESA_CALLBACK_URL=https://<public-backend-host>/api/experts/payments/daraja/callback/
MPESA_TRANSACTION_TYPE=CustomerPayBillOnline
EXPERT_VERIFICATION_FEE_KES=250
```

`MPESA_BASE_URL` accepts only Safaricom's sandbox (`https://sandbox.safaricom.co.ke`) or production (`https://api.safaricom.co.ke`) endpoint. Use sandbox credentials and a public HTTPS callback tunnel for testing. Change the base URL to production only after a successful sandbox test and production credential approval. The callback must be reachable over HTTPS. The API reports payments unavailable while any required setting is missing or the fee is zero.

For the deployed Vercel application, `/api` requests are proxied to the Render backend. A local `in4-backend/.env` file is not sent to Render. Add the consumer key, consumer secret, shortcode, passkey, and public HTTPS callback URL to the Render service's environment, then redeploy (or sync the Blueprint). The Blueprint sets sandbox mode and a 250 KES test fee; the payment config endpoint should report `available: true` once the required credentials and callback are present.

Payment attempts and provider identifiers are stored without retaining raw callback payloads or the applicant's phone number. Duplicate requests reuse an active attempt; failed attempts can be retried. A failed or rejected verification does not trigger an automatic refund. Define the refund policy and support procedure before enabling a non-zero fee in production.