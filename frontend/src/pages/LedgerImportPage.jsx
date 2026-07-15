import styled from 'styled-components';

const Page = styled.div`
  height: 100%;
  min-height: 0;
  overflow: auto;
  padding: 8px 2px 32px;
`;

const Inner = styled.div`
  width: min(1180px, 100%);
  margin: 0 auto;
`;

const Header = styled.header`
  display: grid;
  gap: 8px;
  margin-bottom: 22px;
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
  max-width: 780px;
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 14px;
  line-height: 1.6;
`;

const Layout = styled.div`
  display: grid;
  grid-template-columns: minmax(280px, 1.15fr) minmax(260px, 0.85fr);
  gap: 18px;
  align-items: start;

  @media (max-width: 980px) {
    grid-template-columns: 1fr;
  }
`;

const Panel = styled.section`
  min-width: 0;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: 8px;
  background: rgba(16, 20, 29, 0.62);
  padding: 18px;
`;

const PanelTitle = styled.h2`
  margin: 0 0 6px;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 16px;
`;

const PanelText = styled.p`
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
  line-height: 1.55;
`;

const DropZone = styled.div`
  min-height: 240px;
  margin-top: 18px;
  border: 1px dashed ${({ theme }) => theme.colors.border};
  border-radius: 8px;
  display: grid;
  place-items: center;
  padding: 24px;
  text-align: center;
  background: rgba(9, 11, 16, 0.42);
`;

const DropTitle = styled.div`
  margin-bottom: 8px;
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 15px;
  font-weight: 700;
`;

const StepList = styled.ol`
  display: grid;
  gap: 10px;
  margin: 16px 0 0;
  padding: 0;
  list-style: none;
  counter-reset: ledger-step;
`;

const Step = styled.li`
  counter-increment: ledger-step;
  display: grid;
  grid-template-columns: 30px 1fr;
  gap: 10px;
  align-items: start;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
  line-height: 1.45;

  &::before {
    content: counter(ledger-step);
    width: 30px;
    height: 30px;
    border-radius: 6px;
    display: grid;
    place-items: center;
    color: ${({ theme }) => theme.colors.textPrimary};
    background: ${({ theme }) => theme.colors.accentMuted};
    border: 1px solid ${({ theme }) => theme.colors.border};
    font-size: 12px;
    font-weight: 800;
  }
`;

const FieldGrid = styled.div`
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 18px;

  @media (max-width: 620px) {
    grid-template-columns: 1fr;
  }
`;

const Field = styled.div`
  min-width: 0;
  padding: 12px;
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  border-radius: 6px;
  background: rgba(9, 11, 16, 0.34);
`;

const Label = styled.div`
  margin-bottom: 5px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 10px;
  text-transform: uppercase;
`;

const Value = styled.div`
  color: ${({ theme }) => theme.colors.textPrimary};
  font-size: 13px;
  line-height: 1.4;
`;

export function LedgerImportPage() {
  return (
    <Page>
      <Inner>
        <Header>
          <Eyebrow>Ledger Import</Eyebrow>
          <Title>Import review workspace</Title>
          <Subtitle>
            A staging page for comparing statement exports, Rocket Money reports, and the
            current ledger before any database write path exists.
          </Subtitle>
        </Header>

        <Layout>
          <Panel>
            <PanelTitle>Source file intake</PanelTitle>
            <PanelText>
              Upload controls will land here once the import contract is ready. For now,
              this panel reserves the shape of the review flow.
            </PanelText>
            <DropZone>
              <div>
                <DropTitle>File picker placeholder</DropTitle>
                <PanelText>
                  Expected sources: bank ledger CSVs, Rocket Money exports, and manual
                  exception lists.
                </PanelText>
              </div>
            </DropZone>
          </Panel>

          <Panel>
            <PanelTitle>Planned review flow</PanelTitle>
            <PanelText>
              The first usable version should make missing transactions visible before
              anything touches the ledger.
            </PanelText>
            <StepList>
              <Step>Parse source files into a normalized preview table.</Step>
              <Step>Compare candidate rows against existing ledger transactions.</Step>
              <Step>Flag exact matches, likely duplicates, and missing transactions.</Step>
              <Step>Require review before any additive import is applied.</Step>
            </StepList>
            <FieldGrid>
              <Field>
                <Label>Status</Label>
                <Value>Template only</Value>
              </Field>
              <Field>
                <Label>Write behavior</Label>
                <Value>No database changes</Value>
              </Field>
              <Field>
                <Label>Primary concern</Label>
                <Value>Missing transactions</Value>
              </Field>
              <Field>
                <Label>Next step</Label>
                <Value>Define import logic</Value>
              </Field>
            </FieldGrid>
          </Panel>
        </Layout>
      </Inner>
    </Page>
  );
}
