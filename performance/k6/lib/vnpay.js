import crypto from 'k6/crypto';

function vnpayEncode(val) {
  return encodeURIComponent(String(val)).replace(/%20/g, '+');
}

export function signVNPayParams(params, secret) {
  const filtered = Object.keys(params)
    .filter(
      (k) =>
        k.startsWith('vnp_') &&
        k !== 'vnp_SecureHash' &&
        k !== 'vnp_SecureHashType' &&
        params[k] !== null &&
        params[k] !== undefined &&
        String(params[k]) !== ''
    )
    .sort();

  const canonical = filtered.map((k) => `${vnpayEncode(k)}=${vnpayEncode(params[k])}`).join('&');
  const secureHash = crypto.hmac('sha512', secret, canonical, 'hex');
  return Object.assign({}, params, { vnp_SecureHash: secureHash });
}

export function buildSignedIpnQuery(txnRef, amountVnd, txnNo, tmnCode, secret, responseCode = '00') {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  const payDate =
    `${now.getUTCFullYear()}${pad(now.getUTCMonth() + 1)}${pad(now.getUTCDate())}` +
    `${pad(now.getUTCHours())}${pad(now.getUTCMinutes())}${pad(now.getUTCSeconds())}`;

  const signed = signVNPayParams(
    {
      vnp_TmnCode: tmnCode,
      vnp_Amount: String(Math.round(amountVnd) * 100),
      vnp_Command: 'pay',
      vnp_CreateDate: payDate,
      vnp_CurrCode: 'VND',
      vnp_OrderInfo: `Thanh toan don hang ${txnRef}`,
      vnp_PayDate: payDate,
      vnp_ResponseCode: responseCode,
      vnp_TransactionStatus: responseCode,
      vnp_TransactionNo: txnNo,
      vnp_TxnRef: txnRef,
      vnp_BankCode: 'NCB',
      vnp_Version: '2.1.0',
    },
    secret
  );

  return Object.keys(signed)
    .map((k) => `${encodeURIComponent(k)}=${encodeURIComponent(signed[k])}`)
    .join('&');
}
