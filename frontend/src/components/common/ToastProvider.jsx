import { createContext, useCallback, useContext, useMemo, useState } from 'react';
import styled, { css, keyframes } from 'styled-components';

const ToastContext = createContext(null);

const slideIn = keyframes`
  from {
    opacity: 0;
    transform: translateY(-8px) translateX(8px);
  }
  to {
    opacity: 1;
    transform: translateY(0) translateX(0);
  }
`;

const ToastViewport = styled.div`
  position: fixed;
  top: 18px;
  right: 18px;
  display: grid;
  gap: 8px;
  width: min(420px, calc(100vw - 32px));
  z-index: 1100;
`;

const ToastCard = styled.div`
  border-radius: ${({ theme }) => theme.radius.md};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.backgroundPanel};
  padding: 10px 12px;
  font-size: 12px;
  line-height: 1.45;
  box-shadow: ${({ theme }) => theme.shadow.panel};
  animation: ${slideIn} 140ms ease-out;

  ${({ $type, theme }) => {
    if ($type === 'success') {
      return css`
        border-color: rgba(34, 197, 94, 0.55);
        box-shadow: 0 8px 30px rgba(34, 197, 94, 0.18);
      `;
    }
    if ($type === 'error') {
      return css`
        border-color: rgba(249, 115, 115, 0.55);
        box-shadow: 0 8px 30px rgba(249, 115, 115, 0.18);
      `;
    }
    return css`
      border-color: ${theme.colors.border};
    `;
  }}
`;

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);

  const dismiss = useCallback((id) => {
    setToasts((prev) => prev.filter((toast) => toast.id !== id));
  }, []);

  const push = useCallback(
    (type, message, duration = 3200) => {
      const id = `${Date.now()}-${Math.random().toString(16).slice(2)}`;
      setToasts((prev) => [...prev, { id, type, message }]);
      window.setTimeout(() => dismiss(id), duration);
    },
    [dismiss],
  );

  const value = useMemo(
    () => ({
      success: (message, duration) => push('success', message, duration),
      error: (message, duration) => push('error', message, duration),
      info: (message, duration) => push('info', message, duration),
    }),
    [push],
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <ToastViewport>
        {toasts.map((toast) => (
          <ToastCard key={toast.id} $type={toast.type} role="status" aria-live="polite">
            {toast.message}
          </ToastCard>
        ))}
      </ToastViewport>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast must be used within ToastProvider');
  }
  return context;
}
