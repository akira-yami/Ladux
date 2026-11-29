import { check } from 'k6';

export function checkCatalogPage(res, label = 'catalog_list') {
  return check(res, {
    [`${label}: status 200`]: (r) => r.status === 200,
    [`${label}: has content array`]: (r) => {
      try {
        const body = r.json();
        return Array.isArray(body.content) && typeof body.totalElements === 'number';
      } catch (_) {
        return false;
      }
    },
  });
}

export function checkProductDetail(res, expectedId) {
  return check(res, {
    'product_detail: status 200': (r) => r.status === 200,
    'product_detail: matches id and active variants': (r) => {
      try {
        const b = r.json();
        return b.id === expectedId && Array.isArray(b.variants) && b.variants.length > 0;
      } catch (_) {
        return false;
      }
    },
  });
}

export function checkOrderCreateMath(res, expectedShippingFee = 30000) {
  return check(res, {
    'order_create: status 201': (r) => r.status === 201,
    'order_create: status PENDING & exact math': (r) => {
      try {
        const o = r.json();
        if (o.status !== 'PENDING') return false;
        const sub = Number(o.subTotal);
        const disc = Number(o.discountAmount || 0);
        const ship = Number(o.shippingFee || 0);
        const fin = Number(o.finalAmount);
        const expected = Math.max(0, sub - disc) + ship;
        return ship === expectedShippingFee && Math.abs(fin - expected) < 0.01;
      } catch (_) {
        return false;
      }
    },
  });
}

export function checkVNPayIpnSuccess(res) {
  return check(res, {
    'vnpay_ipn: status 200': (r) => r.status === 200,
    'vnpay_ipn: RspCode 00 or 02': (r) => {
      try {
        const b = r.json();
        return b.RspCode === '00' || b.RspCode === '02';
      } catch (_) {
        return false;
      }
    },
  });
}
