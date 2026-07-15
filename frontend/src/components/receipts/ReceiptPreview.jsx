import styled from 'styled-components';

const currencyFormatter = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
});

const dateFormatter = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  year: 'numeric',
});

const timeFormatter = new Intl.DateTimeFormat('en-US', {
  hour: 'numeric',
  minute: '2-digit',
});

function formatCurrency(value) {
  const numericValue = Number(value);
  return currencyFormatter.format(Number.isFinite(numericValue) ? numericValue : 0);
}

function formatRate(value) {
  const numericValue = Number(value);
  return `${(Number.isFinite(numericValue) ? numericValue * 100 : 0).toFixed(2)}%`;
}

function formatNumber(value, maximumFractionDigits = 3) {
  const numericValue = Number(value);
  if (!Number.isFinite(numericValue)) {
    return '';
  }
  return new Intl.NumberFormat('en-US', {
    maximumFractionDigits,
  }).format(numericValue);
}

function hasDisplayValue(value) {
  return value !== undefined && value !== null && value !== '';
}

function parseDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? new Date() : date;
}

function getIdentifierDigits(value) {
  return String(value || '').replace(/\D/g, '');
}

function buildIdentifierGlyph(value) {
  const digits = getIdentifierDigits(value);
  const seedDigits = digits || '31415926535897932384626433832795';
  return Array.from({ length: 32 }, (_, index) => {
    const digit = Number(seedDigits[index % seedDigits.length]);
    const mirrorDigit = Number(seedDigits[(seedDigits.length - 1 - index) % seedDigits.length]);
    return {
      id: `${index}-${digit}`,
      digit,
      tone: (digit + mirrorDigit + index) % 4,
      shape: digit % 3,
      scale: 0.42 + ((digit + index) % 5) * 0.13,
      rotation: ((digit * 23 + index * 11) % 90) - 45,
    };
  });
}

function getValue(object, keys, fallback = undefined) {
  if (!object) {
    return fallback;
  }
  for (const key of keys) {
    if (object[key] !== undefined && object[key] !== null) {
      return object[key];
    }
  }
  return fallback;
}

function normalizeKey(value) {
  return String(value || '').trim().toLowerCase().replace(/[\s-]+/g, '_');
}

function findFuelItem(items) {
  return items.find((item) => {
    if (!item || typeof item !== 'object') {
      return false;
    }
    const unit = normalizeKey(getValue(item, ['unit', 'uom']));
    const category = normalizeKey(getValue(item, ['category', 'category_hint']));
    const description = normalizeKey(getValue(item, ['description']));
    return ['gallon', 'gallons', 'gal'].includes(unit)
      || ['fuel', 'gas', 'gasoline'].includes(category)
      || ['fuel', 'unleaded_fuel', 'gasoline'].includes(description);
  });
}

function normalizeReceipt(receipt) {
  const merchant = receipt?.merchant || {};
  const address = merchant.address || {};
  const transaction = receipt?.transaction || {};
  const totals = receipt?.totals || {};
  const payment = receipt?.payment || {};
  const fuel = getValue(receipt, ['fuel', 'fuel_details', 'fuelDetails'], {});
  const vehicleMileage = getValue(
    receipt,
    ['vehicleMileage', 'vehicle_mileage', 'vehicle_entry', 'vehicleEntry', 'vehicle'],
    {},
  );
  const identifiers = getValue(receipt, ['identifiers', 'receipt_identifiers'], {});
  const policy = getValue(receipt, ['policy', 'policies'], {});
  const rawTaxes = Array.isArray(receipt?.taxes) ? receipt.taxes : [];
  const items = Array.isArray(receipt?.items) ? receipt.items : [];
  const fuelItem = findFuelItem(items);
  const savings = receipt?.savings || {};
  const loyalty = receipt?.loyalty || {};
  const receiptType = normalizeKey(getValue(receipt, ['receipt_type', 'receiptType', 'type'], ''));
  const fuelGallons = getValue(
    fuel,
    ['gallons', 'gallonQuantity', 'gallon_quantity'],
    getValue(fuelItem, ['quantity']),
  );
  const pricePerGallon = getValue(
    fuel,
    ['pricePerGallon', 'price_per_gallon'],
    getValue(fuelItem, ['unit_price', 'unitPrice']),
  );
  const fuelSale = getValue(
    fuel,
    ['fuelSale', 'fuel_sale', 'amount'],
    getValue(fuelItem, ['amount', 'line_total']),
  );
  const pumpNumber = getValue(
    fuel,
    ['pumpNumber', 'pump_number'],
    getValue(transaction, ['pumpNumber', 'pump_number'], ''),
  );
  const hasFuelFields = [
    fuelGallons,
    pricePerGallon,
    fuelSale,
    pumpNumber,
    getValue(fuel, ['product']),
  ].some(hasDisplayValue);
  const hasVehicleFields = [
    getValue(vehicleMileage, ['tripMiles', 'trip_miles']),
    getValue(vehicleMileage, ['odometerMiles', 'odometer_miles']),
    getValue(vehicleMileage, ['mileage', 'odometer']),
    getValue(vehicleMileage, ['manualEntryRequired', 'manual_entry_required', 'required']),
  ].some(hasDisplayValue);
  const isFuelReceipt = receiptType === 'fuel' || hasFuelFields || hasVehicleFields || Boolean(fuelItem);

  return {
    receiptType: isFuelReceipt ? 'fuel' : receiptType,
    isFuelReceipt,
    merchant: {
      name: getValue(merchant, ['name'], 'Receipt'),
      storeNumber: getValue(merchant, ['storeNumber', 'store_number'], ''),
      phone: getValue(merchant, ['phone'], ''),
      address: {
        street: getValue(address, ['street'], ''),
        city: getValue(address, ['city'], ''),
        state: getValue(address, ['state'], ''),
        postalCode: getValue(address, ['postalCode', 'postal_code'], ''),
      },
    },
    transaction: {
      purchasedAt: getValue(
        transaction,
        ['purchasedAt', 'purchased_at'],
        receipt?.source?.capture_created_at || receipt?.source?.capturedAt || new Date().toISOString(),
      ),
      registerNumber: getValue(transaction, ['registerNumber', 'register_number'], ''),
      transactionNumber: getValue(transaction, ['transactionNumber', 'transaction_number'], ''),
      cashierId: getValue(transaction, ['cashierId', 'cashier_id'], ''),
      pumpNumber,
    },
    items: items.map((item, index) => ({
      id: getValue(item, ['id'], `item-${index}`),
      quantity: getValue(item, ['quantity'], 1),
      description: getValue(item, ['description'], 'Item'),
      detail: getValue(item, ['detail'], ''),
      category: getValue(item, ['category', 'category_hint'], ''),
      taxCode: getValue(item, ['taxCode', 'tax_code'], ''),
      amount: getValue(item, ['amount', 'line_total', 'unit_price'], 0),
      adjustments: Array.isArray(item.adjustments)
        ? item.adjustments.map((adjustment, adjustmentIndex) => ({
          id: getValue(adjustment, ['id'], `adjustment-${index}-${adjustmentIndex}`),
          description: getValue(adjustment, ['description'], 'Adjustment'),
          amount: getValue(adjustment, ['amount'], 0),
        }))
        : [],
    })),
    fuel: {
      product: getValue(fuel, ['product'], getValue(fuelItem, ['description'], 'Fuel')),
      serviceLevel: getValue(
        fuel,
        ['serviceLevel', 'service_level'],
        getValue(transaction, ['serviceLevel', 'service_level'], ''),
      ),
      pumpNumber,
      gallons: fuelGallons,
      pricePerGallon,
      fuelSale,
    },
    vehicleMileage: {
      manualEntryRequired: Boolean(
        getValue(
          vehicleMileage,
          ['manualEntryRequired', 'manual_entry_required', 'required'],
          isFuelReceipt,
        ),
      ),
      tripMiles: getValue(vehicleMileage, ['tripMiles', 'trip_miles'], null),
      odometerMiles: getValue(
        vehicleMileage,
        ['odometerMiles', 'odometer_miles', 'odometer', 'mileage'],
        null,
      ),
      vehicleName: getValue(vehicleMileage, ['vehicleName', 'vehicle_name', 'name'], ''),
    },
    totals: {
      subtotal: getValue(totals, ['subtotal'], 0),
      tax: getValue(totals, ['tax'], 0),
      total: getValue(totals, ['total'], 0),
      charged: getValue(totals, ['charged', 'amount_charged'], getValue(totals, ['total'], 0)),
      change: getValue(totals, ['change'], 0),
    },
    taxes: rawTaxes.map((tax) => ({
      label: getValue(tax, ['label'], 'Tax'),
      rate: getValue(tax, ['rate'], 0),
      amount: getValue(tax, ['amount'], 0),
    })),
    savings: {
      memberSavings: getValue(savings, ['memberSavings', 'member_savings'], null),
      total: getValue(savings, ['total'], null),
      savingsRate: getValue(savings, ['savingsRate', 'savings_rate'], null),
    },
    loyalty: {
      memberNumber: getValue(loyalty, ['memberNumber', 'member_number'], ''),
      pointsExpiring: getValue(loyalty, ['pointsExpiring', 'points_expiring'], null),
      pointsExpiringDate: getValue(loyalty, ['pointsExpiringDate', 'points_expiring_date'], ''),
      pointsEarnedToday: getValue(loyalty, ['pointsEarnedToday', 'points_earned_today'], null),
      pointsAvailable: getValue(loyalty, ['pointsAvailable', 'points_available'], null),
    },
    payment: {
      method: getValue(payment, ['method'], 'Payment'),
      cardLast4: getValue(payment, ['cardLast4', 'card_last4'], ''),
      approvalCode: getValue(payment, ['approvalCode', 'approval_code'], ''),
      referenceNumber: getValue(payment, ['referenceNumber', 'reference_number'], ''),
      authNumber: getValue(payment, ['authNumber', 'auth_number'], ''),
      invoiceNumber: getValue(payment, ['invoiceNumber', 'invoice_number'], ''),
      entryMode: getValue(payment, ['entryMode', 'entry_mode'], ''),
      signatureRequired: Boolean(getValue(payment, ['signatureRequired', 'signature_required'], false)),
    },
    identifiers: {
      barcodeNumber: getValue(identifiers, ['barcodeNumber', 'barcode_number'], ''),
    },
    policy: {
      returnUntil: getValue(policy, ['returnUntil', 'return_policy_until'], ''),
      text: getValue(policy, ['text', 'return_policy_text'], ''),
    },
  };
}

const ReceiptShell = styled.article`
  position: relative;
  width: min(100%, 520px);
  min-height: 0;
  color: #d9fff7;
  background:
    linear-gradient(180deg, rgba(13, 20, 28, 0.98), rgba(8, 11, 17, 0.98)),
    repeating-linear-gradient(0deg, rgba(45, 212, 191, 0.04), rgba(45, 212, 191, 0.04) 1px, transparent 1px, transparent 8px);
  border: 1px solid rgba(45, 212, 191, 0.36);
  border-radius: 8px;
  box-shadow:
    0 18px 60px rgba(0, 0, 0, 0.42),
    0 0 38px rgba(45, 212, 191, 0.12);
  overflow: hidden;

  &::before,
  &::after {
    content: '';
    position: absolute;
    left: 0;
    right: 0;
    height: 10px;
    background:
      linear-gradient(135deg, transparent 8px, rgba(45, 212, 191, 0.36) 8px, rgba(45, 212, 191, 0.36) 10px, transparent 10px),
      linear-gradient(225deg, transparent 8px, rgba(45, 212, 191, 0.36) 8px, rgba(45, 212, 191, 0.36) 10px, transparent 10px);
    background-size: 18px 10px;
    opacity: 0.9;
  }

  &::before {
    top: 0;
  }

  &::after {
    bottom: 0;
    transform: rotate(180deg);
  }
`;

const ReceiptInner = styled.div`
  padding: 30px 24px 28px;
`;

const Header = styled.header`
  display: grid;
  gap: 8px;
  text-align: center;
  padding-bottom: 18px;
  border-bottom: 1px dashed rgba(147, 161, 186, 0.42);
`;

const MerchantMark = styled.div`
  color: ${({ theme }) => theme.colors.accent};
  font-size: clamp(25px, 6vw, 40px);
  font-weight: 800;
  line-height: 1;
  letter-spacing: 0;
  text-transform: uppercase;
  text-shadow: 0 0 18px rgba(45, 212, 191, 0.42);
`;

const MutedLine = styled.div`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 12px;
  line-height: 1.45;
`;

const MetaGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin: 18px 0;

  @media (max-width: 560px) {
    grid-template-columns: 1fr;
  }
`;

const MetaTile = styled.div`
  display: grid;
  gap: 4px;
  min-width: 0;
  padding: 10px;
  border: 1px solid rgba(39, 50, 68, 0.92);
  border-radius: 6px;
  background: rgba(16, 20, 29, 0.68);
`;

const Label = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  text-transform: uppercase;
`;

const Value = styled.span`
  min-width: 0;
  overflow-wrap: anywhere;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 13px;
`;

const Section = styled.section`
  padding: 16px 0;
  border-top: 1px dashed rgba(147, 161, 186, 0.32);
`;

const SectionTitle = styled.h2`
  margin: 0 0 12px;
  color: ${({ theme }) => theme.colors.accent};
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
`;

const ItemList = styled.div`
  display: grid;
  gap: 12px;
`;

const ItemRow = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 14px;
  align-items: start;
`;

const ItemName = styled.div`
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 14px;
  line-height: 1.35;
`;

const ItemDetail = styled.div`
  margin-top: 3px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 11px;
`;

const AdjustmentList = styled.div`
  display: grid;
  gap: 3px;
  margin-top: 6px;
`;

const AdjustmentRow = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 10px;
  color: ${({ theme }) => theme.colors.warning};
  font-size: 11px;
`;

const Amount = styled.div`
  color: #f8fffc;
  font-size: 14px;
  text-align: right;
`;

const Totals = styled.div`
  display: grid;
  gap: 8px;
`;

const TotalRow = styled.div`
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 16px;
  align-items: baseline;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
`;

const GrandTotal = styled(TotalRow)`
  margin-top: 8px;
  padding-top: 12px;
  border-top: 1px solid rgba(45, 212, 191, 0.38);
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 18px;
  font-weight: 800;
`;

const PaymentBox = styled.div`
  display: grid;
  gap: 8px;
  padding: 12px;
  border: 1px solid rgba(45, 212, 191, 0.28);
  border-radius: 6px;
  background: rgba(20, 73, 67, 0.2);
`;

const IdentifierGlyph = styled.div`
  display: grid;
  justify-items: center;
  gap: 9px;
  margin: 16px auto 6px;
`;

const GlyphGrid = styled.div`
  position: relative;
  display: grid;
  grid-template-columns: repeat(8, 1fr);
  gap: 7px;
  width: min(100%, 220px);
  padding: 12px 16px;
  border-block: 1px solid rgba(45, 212, 191, 0.38);

  &::before,
  &::after {
    content: '';
    position: absolute;
    inset: 8px auto 8px 0;
    width: 1px;
    background: linear-gradient(transparent, rgba(45, 212, 191, 0.62), transparent);
  }

  &::after {
    inset: 8px 0 8px auto;
  }
`;

const GlyphCell = styled.span`
  width: 12px;
  aspect-ratio: 1;
  justify-self: center;
  align-self: center;
  border-radius: ${({ $shape }) => ($shape === 0 ? '50%' : $shape === 1 ? '2px' : '999px')};
  background: ${({ $tone }) =>
    [
      'rgba(45, 212, 191, 0.95)',
      'rgba(125, 211, 252, 0.88)',
      'rgba(248, 255, 252, 0.76)',
      'rgba(245, 158, 11, 0.82)',
    ][$tone]};
  box-shadow: 0 0 12px rgba(45, 212, 191, 0.26);
  transform: scale(${({ $scale }) => $scale}) rotate(${({ $rotation }) => `${$rotation}deg`});
`;

const IdentifierText = styled(MutedLine)`
  max-width: 100%;
  overflow-wrap: anywhere;
  font-size: 10px;
  letter-spacing: 0;
`;

const Footer = styled.footer`
  display: grid;
  gap: 12px;
  padding-top: 16px;
  border-top: 1px dashed rgba(147, 161, 186, 0.32);
  text-align: center;
`;

const Policy = styled.p`
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 12px;
  line-height: 1.55;
`;

function ReceiptGlyph({ value }) {
  if (!value) {
    return null;
  }

  return (
    <IdentifierGlyph>
      <GlyphGrid aria-hidden="true">
        {buildIdentifierGlyph(value).map((cell) => (
          <GlyphCell
            key={cell.id}
            $rotation={cell.rotation}
            $scale={cell.scale}
            $shape={cell.shape}
            $tone={cell.tone}
          />
        ))}
      </GlyphGrid>
      <IdentifierText>{value}</IdentifierText>
    </IdentifierGlyph>
  );
}

export function ReceiptPreview({ receipt }) {
  const normalizedReceipt = normalizeReceipt(receipt);
  const purchasedAt = parseDate(normalizedReceipt.transaction.purchasedAt);
  const returnUntil = normalizedReceipt.policy.returnUntil
    ? parseDate(`${normalizedReceipt.policy.returnUntil}T12:00:00`)
    : null;
  const hasSavings = normalizedReceipt.savings.memberSavings !== null
    || normalizedReceipt.savings.total !== null
    || normalizedReceipt.savings.savingsRate !== null;
  const hasLoyalty = normalizedReceipt.loyalty.memberNumber
    || normalizedReceipt.loyalty.pointsExpiring !== null
    || normalizedReceipt.loyalty.pointsEarnedToday !== null
    || normalizedReceipt.loyalty.pointsAvailable !== null;
  const taxRows = normalizedReceipt.taxes.length > 0
    ? normalizedReceipt.taxes
    : normalizedReceipt.totals.tax
      ? [{ label: 'Tax', rate: 0, amount: normalizedReceipt.totals.tax }]
      : [];

  return (
    <ReceiptShell>
      <ReceiptInner>
        <Header>
          <MerchantMark>{normalizedReceipt.merchant.name}</MerchantMark>
          <MutedLine>
            {normalizedReceipt.merchant.address.street}
            <br />
            {normalizedReceipt.merchant.address.city}, {normalizedReceipt.merchant.address.state}{' '}
            {normalizedReceipt.merchant.address.postalCode}
            <br />
            {normalizedReceipt.merchant.phone}
          </MutedLine>
        </Header>

        <MetaGrid>
          <MetaTile>
            <Label>Date</Label>
            <Value>{dateFormatter.format(purchasedAt)}</Value>
          </MetaTile>
          <MetaTile>
            <Label>Time</Label>
            <Value>{timeFormatter.format(purchasedAt)}</Value>
          </MetaTile>
          <MetaTile>
            <Label>Store</Label>
            <Value>{normalizedReceipt.merchant.storeNumber}</Value>
          </MetaTile>
          <MetaTile>
            <Label>Register</Label>
            <Value>{normalizedReceipt.transaction.registerNumber}</Value>
          </MetaTile>
          <MetaTile>
            <Label>Txn</Label>
            <Value>{normalizedReceipt.transaction.transactionNumber}</Value>
          </MetaTile>
          <MetaTile>
            <Label>Cashier</Label>
            <Value>{normalizedReceipt.transaction.cashierId}</Value>
          </MetaTile>
        </MetaGrid>

        <Section>
          <SectionTitle>Items</SectionTitle>
          <ItemList>
            {normalizedReceipt.items.map((item) => (
              <div key={item.id}>
              <ItemRow>
                <div>
                  <ItemName>
                    {item.quantity} {item.description}
                  </ItemName>
                  <ItemDetail>
                    {[item.detail, item.category, item.taxCode ? `Tax ${item.taxCode}` : '']
                      .filter(Boolean)
                      .join(' / ')}
                  </ItemDetail>
                </div>
                <Amount>{formatCurrency(item.amount)}</Amount>
              </ItemRow>
              {item.adjustments.length > 0 ? (
                <AdjustmentList>
                  {item.adjustments.map((adjustment) => (
                    <AdjustmentRow key={adjustment.id}>
                      <span>{adjustment.description}</span>
                      <span>{formatCurrency(adjustment.amount)}</span>
                    </AdjustmentRow>
                  ))}
                </AdjustmentList>
              ) : null}
              </div>
            ))}
          </ItemList>
        </Section>

        {normalizedReceipt.isFuelReceipt ? (
          <Section>
            <SectionTitle>Fuel</SectionTitle>
            <MetaGrid>
              <MetaTile>
                <Label>Product</Label>
                <Value>{normalizedReceipt.fuel.product || 'Fuel'}</Value>
              </MetaTile>
              <MetaTile>
                <Label>Pump</Label>
                <Value>{normalizedReceipt.fuel.pumpNumber || 'Not recorded'}</Value>
              </MetaTile>
              <MetaTile>
                <Label>Service</Label>
                <Value>{normalizedReceipt.fuel.serviceLevel || 'Not recorded'}</Value>
              </MetaTile>
              <MetaTile>
                <Label>Gallons</Label>
                <Value>
                  {hasDisplayValue(normalizedReceipt.fuel.gallons)
                    ? `${formatNumber(normalizedReceipt.fuel.gallons)} gal`
                    : 'Not recorded'}
                </Value>
              </MetaTile>
              <MetaTile>
                <Label>Price/Gal</Label>
                <Value>
                  {hasDisplayValue(normalizedReceipt.fuel.pricePerGallon)
                    ? `${formatCurrency(normalizedReceipt.fuel.pricePerGallon)}/gal`
                    : 'Not recorded'}
                </Value>
              </MetaTile>
              <MetaTile>
                <Label>Fuel Sale</Label>
                <Value>
                  {hasDisplayValue(normalizedReceipt.fuel.fuelSale)
                    ? formatCurrency(normalizedReceipt.fuel.fuelSale)
                    : 'Not recorded'}
                </Value>
              </MetaTile>
            </MetaGrid>
          </Section>
        ) : null}

        {normalizedReceipt.isFuelReceipt ? (
          <Section>
            <SectionTitle>Vehicle Mileage</SectionTitle>
            <MetaGrid>
              {normalizedReceipt.vehicleMileage.vehicleName ? (
                <MetaTile>
                  <Label>Vehicle</Label>
                  <Value>{normalizedReceipt.vehicleMileage.vehicleName}</Value>
                </MetaTile>
              ) : null}
              <MetaTile>
                <Label>Trip Miles</Label>
                <Value>
                  {hasDisplayValue(normalizedReceipt.vehicleMileage.tripMiles)
                    ? formatNumber(normalizedReceipt.vehicleMileage.tripMiles, 1)
                    : 'Not recorded'}
                </Value>
              </MetaTile>
              <MetaTile>
                <Label>Odometer</Label>
                <Value>
                  {hasDisplayValue(normalizedReceipt.vehicleMileage.odometerMiles)
                    ? formatNumber(normalizedReceipt.vehicleMileage.odometerMiles, 1)
                    : 'Not recorded'}
                </Value>
              </MetaTile>
              <MetaTile>
                <Label>Status</Label>
                <Value>
                  {normalizedReceipt.vehicleMileage.manualEntryRequired ? 'Manual entry' : 'Recorded'}
                </Value>
              </MetaTile>
            </MetaGrid>
          </Section>
        ) : null}

        <Section>
          <SectionTitle>Totals</SectionTitle>
          <Totals>
            <TotalRow>
              <span>Subtotal</span>
              <span>{formatCurrency(normalizedReceipt.totals.subtotal)}</span>
            </TotalRow>
            {taxRows.map((tax) => (
              <TotalRow key={tax.label}>
                <span>{tax.rate ? `${tax.label} ${formatRate(tax.rate)}` : tax.label}</span>
                <span>{formatCurrency(tax.amount)}</span>
              </TotalRow>
            ))}
            <GrandTotal>
              <span>Total</span>
              <span>{formatCurrency(normalizedReceipt.totals.total)}</span>
            </GrandTotal>
            <TotalRow>
              <span>Charged</span>
              <span>{formatCurrency(normalizedReceipt.totals.charged)}</span>
            </TotalRow>
            <TotalRow>
              <span>Change</span>
              <span>{formatCurrency(normalizedReceipt.totals.change)}</span>
            </TotalRow>
          </Totals>
        </Section>

        <Section>
          <SectionTitle>Payment</SectionTitle>
          <PaymentBox>
            <TotalRow>
              <span>{normalizedReceipt.payment.method}</span>
              <span>****{normalizedReceipt.payment.cardLast4}</span>
            </TotalRow>
            <TotalRow>
              <span>Approval</span>
              <span>{normalizedReceipt.payment.approvalCode}</span>
            </TotalRow>
            <TotalRow>
              <span>Reference</span>
              <span>{normalizedReceipt.payment.referenceNumber}</span>
            </TotalRow>
            {normalizedReceipt.payment.authNumber ? (
              <TotalRow>
                <span>Auth</span>
                <span>{normalizedReceipt.payment.authNumber}</span>
              </TotalRow>
            ) : null}
            {normalizedReceipt.payment.invoiceNumber ? (
              <TotalRow>
                <span>Invoice</span>
                <span>{normalizedReceipt.payment.invoiceNumber}</span>
              </TotalRow>
            ) : null}
            {normalizedReceipt.payment.entryMode ? (
              <TotalRow>
                <span>Entry</span>
                <span>{normalizedReceipt.payment.entryMode}</span>
              </TotalRow>
            ) : null}
            <TotalRow>
              <span>Signature</span>
              <span>{normalizedReceipt.payment.signatureRequired ? 'Required' : 'Not required'}</span>
            </TotalRow>
          </PaymentBox>
        </Section>

        {hasSavings ? (
          <Section>
            <SectionTitle>Your Savings</SectionTitle>
            <Totals>
              {normalizedReceipt.savings.memberSavings !== null ? (
                <TotalRow>
                  <span>Member savings</span>
                  <span>{formatCurrency(normalizedReceipt.savings.memberSavings)}</span>
                </TotalRow>
              ) : null}
              {normalizedReceipt.savings.total !== null ? (
                <GrandTotal>
                  <span>Total savings</span>
                  <span>{formatCurrency(normalizedReceipt.savings.total)}</span>
                </GrandTotal>
              ) : null}
              {normalizedReceipt.savings.savingsRate !== null ? (
                <TotalRow>
                  <span>Savings value</span>
                  <span>{normalizedReceipt.savings.savingsRate}</span>
                </TotalRow>
              ) : null}
            </Totals>
          </Section>
        ) : null}

        {hasLoyalty ? (
          <Section>
            <SectionTitle>Your Points</SectionTitle>
            <Totals>
              {normalizedReceipt.loyalty.memberNumber ? (
                <TotalRow>
                  <span>Member</span>
                  <span>{normalizedReceipt.loyalty.memberNumber}</span>
                </TotalRow>
              ) : null}
              {normalizedReceipt.loyalty.pointsExpiring !== null ? (
                <TotalRow>
                  <span>
                    Points expiring
                    {normalizedReceipt.loyalty.pointsExpiringDate
                      ? ` ${normalizedReceipt.loyalty.pointsExpiringDate}`
                      : ''}
                  </span>
                  <span>{normalizedReceipt.loyalty.pointsExpiring}</span>
                </TotalRow>
              ) : null}
              {normalizedReceipt.loyalty.pointsEarnedToday !== null ? (
                <TotalRow>
                  <span>Points earned today</span>
                  <span>{normalizedReceipt.loyalty.pointsEarnedToday}</span>
                </TotalRow>
              ) : null}
              {normalizedReceipt.loyalty.pointsAvailable !== null ? (
                <TotalRow>
                  <span>Points available</span>
                  <span>{normalizedReceipt.loyalty.pointsAvailable}</span>
                </TotalRow>
              ) : null}
            </Totals>
          </Section>
        ) : null}

        <Footer>
          <div>
            <ReceiptGlyph value={normalizedReceipt.identifiers.barcodeNumber} />
          </div>
          {normalizedReceipt.policy.text ? <Policy>{normalizedReceipt.policy.text}</Policy> : null}
          {returnUntil ? (
            <MutedLine>Return window ends {dateFormatter.format(returnUntil)}</MutedLine>
          ) : null}
          <MutedLine>THANK YOU</MutedLine>
        </Footer>
      </ReceiptInner>
    </ReceiptShell>
  );
}
