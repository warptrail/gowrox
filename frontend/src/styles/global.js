import { createGlobalStyle } from 'styled-components';

export const GlobalStyle = createGlobalStyle`
  * {
    box-sizing: border-box;
  }

  :root {
    color-scheme: dark;
  }

  html,
  body,
  #root {
    height: 100%;
    overflow: hidden;
  }

  body {
    margin: 0;
    min-width: 320px;
    color: ${({ theme }) => theme.colors.textPrimary};
    font-family: "JetBrains Mono", "SFMono-Regular", Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
    background:
      radial-gradient(circle at top right, rgba(45, 212, 191, 0.08), transparent 36%),
      radial-gradient(circle at 15% 0%, rgba(59, 130, 246, 0.12), transparent 24%),
      ${({ theme }) => theme.colors.background};
  }

  input,
  select,
  textarea,
  button {
    font: inherit;
    color: inherit;
  }

  a {
    color: inherit;
    text-decoration: none;
  }

  @media print {
    html,
    body,
    #root {
      height: auto;
      overflow: visible;
      background: #ffffff;
    }

    body * {
      visibility: hidden;
    }

    .spotlight-print-root,
    .spotlight-print-root * {
      visibility: visible;
    }

    .spotlight-print-root {
      position: absolute;
      inset: 0;
      width: 100%;
      color: #172033;
      background: #ffffff;
    }

    @page {
      size: letter;
      margin: 0.55in;
    }
  }
`;
