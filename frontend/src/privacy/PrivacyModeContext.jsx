import { createContext, useContext, useEffect, useMemo, useState } from 'react';

const STORAGE_KEY = 'gowrox:privacy-redaction-enabled';

const PrivacyModeContext = createContext({
  privacyModeEnabled: false,
  setPrivacyModeEnabled: () => {},
  togglePrivacyMode: () => {},
});

function readInitialPrivacyMode() {
  if (typeof window === 'undefined') {
    return false;
  }
  return window.localStorage.getItem(STORAGE_KEY) === 'true';
}

export function PrivacyModeProvider({ children }) {
  const [privacyModeEnabled, setPrivacyModeEnabled] = useState(readInitialPrivacyMode);

  useEffect(() => {
    window.localStorage.setItem(STORAGE_KEY, privacyModeEnabled ? 'true' : 'false');
  }, [privacyModeEnabled]);

  const value = useMemo(
    () => ({
      privacyModeEnabled,
      setPrivacyModeEnabled,
      togglePrivacyMode: () => setPrivacyModeEnabled((current) => !current),
    }),
    [privacyModeEnabled],
  );

  return (
    <PrivacyModeContext.Provider value={value}>
      {children}
    </PrivacyModeContext.Provider>
  );
}

export function usePrivacyMode() {
  return useContext(PrivacyModeContext);
}
