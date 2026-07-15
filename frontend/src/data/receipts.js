export const receipts = [
  {
    id: 'cvs-2026-04-01-1920',
    merchant: {
      name: 'CVS Pharmacy',
      storeNumber: '0000',
      phone: '555-0100',
      address: {
        street: '100 Example Street',
        city: 'Exampleville',
        state: 'CA',
        postalCode: '00000',
      },
    },
    transaction: {
      purchasedAt: '2026-04-01T19:20:00-07:00',
      registerNumber: '03',
      transactionNumber: '4167',
      cashierId: '1591200',
      type: 'Sale',
      currency: 'USD',
    },
    items: [
      {
        id: 'monster-energy-16oz',
        description: 'Monster Energy Drink',
        detail: '16 oz',
        quantity: 1,
        amount: 3.19,
        category: 'Beverage',
      },
      {
        id: 'bottle-deposit',
        description: 'Bottle Deposit',
        quantity: 1,
        amount: 0.05,
        category: 'Deposit',
      },
    ],
    totals: {
      subtotal: 3.24,
      tax: 0.32,
      total: 3.56,
      charged: 3.56,
      change: 0,
    },
    taxes: [
      {
        label: 'CA Tax',
        rate: 0.0975,
        amount: 0.32,
      },
    ],
    payment: {
      method: 'Visa Credit',
      cardLast4: '0000',
      approvalCode: 'DEMO01',
      referenceNumber: 'DEMO-REF',
      aid: 'A0000000000000',
      signatureRequired: false,
    },
    identifiers: {
      surveyId: '0000 0000 0000 000 00',
      barcodeNumber: '0000 0000 0000 0000 00',
    },
    policy: {
      returnUntil: '2026-05-31',
      text:
        'Returns with receipt, subject to CVS Return Policy. Refund amount is based on price after all coupons and discounts.',
    },
    source: {
      filePath: null,
      capturedAt: '2026-04-01T19:22:21-07:00',
    },
  },
];
