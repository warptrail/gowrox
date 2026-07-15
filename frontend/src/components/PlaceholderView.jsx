import styled from 'styled-components';

const Wrap = styled.section`
  min-height: 60vh;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radius.lg};
  background: rgba(16, 20, 29, 0.7);
  display: grid;
  place-items: center;
  text-align: center;
  padding: 24px;
`;

const Title = styled.h2`
  margin: 0 0 6px;
  font-size: 18px;
`;

const Description = styled.p`
  margin: 0;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
`;

export function PlaceholderView({ title, description }) {
  return (
    <Wrap>
      <div>
        <Title>{title}</Title>
        <Description>{description}</Description>
      </div>
    </Wrap>
  );
}
