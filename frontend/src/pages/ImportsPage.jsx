import styled from 'styled-components';
import { ReceiptPreview } from '../components/receipts/ReceiptPreview';
import { receipts } from '../data/receipts';

const Page = styled.div`
  height: 100%;
  min-height: 0;
  overflow: auto;
  padding: 8px 2px 32px;
`;

const Header = styled.header`
  display: grid;
  gap: 6px;
  max-width: 1180px;
  margin: 0 auto 22px;
`;

const Eyebrow = styled.div`
  color: ${({ theme }) => theme.colors.accent};
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
`;

const Title = styled.h1`
  margin: 0;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: clamp(24px, 5vw, 42px);
  line-height: 1.05;
  letter-spacing: 0;
`;

const Subtitle = styled.p`
  max-width: 760px;
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 14px;
  line-height: 1.6;
`;

const Layout = styled.div`
  display: grid;
  grid-template-columns: minmax(280px, 520px) minmax(260px, 1fr);
  gap: 24px;
  align-items: start;
  max-width: 1180px;
  margin: 0 auto;

  @media (max-width: 980px) {
    grid-template-columns: 1fr;
  }
`;

const DataPanel = styled.aside`
  min-width: 0;
  border-left: 1px solid ${({ theme }) => theme.colors.borderSoft};
  padding-left: 24px;

  @media (max-width: 980px) {
    border-left: none;
    padding-left: 0;
  }
`;

const PanelTitle = styled.h2`
  margin: 0 0 14px;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 16px;
`;

const FieldGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;

  @media (max-width: 620px) {
    grid-template-columns: 1fr;
  }
`;

const Field = styled.div`
  min-width: 0;
  padding: 12px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: 6px;
  background: rgba(16, 20, 29, 0.48);
`;

const Label = styled.div`
  margin-bottom: 5px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  text-transform: uppercase;
`;

const Value = styled.div`
  min-width: 0;
  overflow-wrap: anywhere;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 13px;
  line-height: 1.4;
`;

const JsonBlock = styled.pre`
  max-height: 440px;
  overflow: auto;
  margin: 18px 0 0;
  padding: 14px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: 6px;
  color: #c8fff5;
  background: rgba(6, 9, 14, 0.82);
  font-size: 11px;
  line-height: 1.55;
  white-space: pre-wrap;
`;

const receipt = receipts[0];

export function ImportsPage() {
  return (
    <Page>
      <Header>
        <Eyebrow>Receipt Import</Eyebrow>
        <Title>CVS receipt</Title>
        <Subtitle>
          Apr 1, 2026 / Concord, CA / $3.56
        </Subtitle>
      </Header>

      <Layout>
        <ReceiptPreview receipt={receipt} />

        <DataPanel>
          <PanelTitle>Normalized record</PanelTitle>
          <FieldGrid>
            <Field>
              <Label>Merchant</Label>
              <Value>{receipt.merchant.name}</Value>
            </Field>
            <Field>
              <Label>Total</Label>
              <Value>${receipt.totals.total.toFixed(2)}</Value>
            </Field>
            <Field>
              <Label>Payment</Label>
              <Value>
                {receipt.payment.method} ****{receipt.payment.cardLast4}
              </Value>
            </Field>
            <Field>
              <Label>Source</Label>
              <Value>{receipt.source.filePath}</Value>
            </Field>
          </FieldGrid>
          <JsonBlock>{JSON.stringify(receipt, null, 2)}</JsonBlock>
        </DataPanel>
      </Layout>
    </Page>
  );
}
