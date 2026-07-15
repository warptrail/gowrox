import { useEffect, useState } from 'react';
import { NavLink, BrowserRouter } from 'react-router-dom';
import styled, { css } from 'styled-components';

const NAV_ITEMS = [
  { to: '/spotlight', label: 'Spotlight' },
  { to: '/transactions', label: 'Transactions' },
  { to: '/categorize', label: 'Categorize' },
  { to: '/reports', label: 'Reports' },
  { to: '/analytics', label: 'Analytics' },
  { to: '/imports', label: 'Imports' },
  { to: '/ledger-import', label: 'Ledger import' },
  { to: '/settings', label: 'Settings' },
];

const Shell = styled.div`
  height: 100vh;
  display: grid;
  grid-template-columns: ${({ $sidebarOpen }) => ($sidebarOpen ? '230px 1fr' : '0 1fr')};
  overflow: hidden;
  transition: grid-template-columns 180ms ease;

  @media (max-width: 980px) {
    grid-template-columns: 1fr;
  }

  @media (max-width: 760px) {
    height: auto;
    min-height: 100vh;
    overflow: visible;
  }
`;

const Sidebar = styled.aside`
  grid-column: 1;
  grid-row: 1;
  border-right: 1px solid ${({ theme }) => theme.colors.borderSoft};
  padding: 24px 16px;
  background: linear-gradient(180deg, rgba(20, 26, 37, 0.96), rgba(9, 11, 16, 0.92));
  overflow: hidden;
  transform: translateX(${({ $open }) => ($open ? '0' : '-100%')});
  transition: transform 180ms ease;
  width: 230px;
  visibility: ${({ $open }) => ($open ? 'visible' : 'hidden')};
  pointer-events: ${({ $open }) => ($open ? 'auto' : 'none')};

  @media (max-width: 980px) {
    position: fixed;
    inset: 0 auto 0 0;
    z-index: 30;
    width: min(280px, calc(100vw - 28px));
    height: 100dvh;
    border-right: 1px solid ${({ theme }) => theme.colors.borderSoft};
    border-bottom: none;
    padding: 16px 12px;
    box-shadow: 18px 0 48px rgba(0, 0, 0, 0.34);
  }
`;

const MobileScrim = styled.button`
  display: none;

  @media (max-width: 980px) {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 25;
    border: 0;
    padding: 0;
    background: rgba(3, 7, 12, 0.62);
    cursor: pointer;
  }
`;

const Logo = styled.button`
  width: 100%;
  padding: 10px 12px;
  border-radius: ${({ theme }) => theme.radius.md};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: rgba(16, 20, 29, 0.75);
  color: ${({ theme }) => theme.colors.textPrimary};
  font-weight: 700;
  letter-spacing: 0.5px;
  text-transform: uppercase;
  font-size: 12px;
  display: flex;
  align-items: center;
  gap: 9px;
  cursor: pointer;
  text-align: left;

  &:hover {
    border-color: ${({ theme }) => theme.colors.accent};
    background: rgba(45, 212, 191, 0.12);
  }

  img {
    width: 24px;
    height: 24px;
    border-radius: ${({ theme }) => theme.radius.sm};
    display: block;
    flex: 0 0 auto;
  }
`;

const SidebarToggle = styled.button`
  border-radius: ${({ theme }) => theme.radius.sm};
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  background: ${({ $floating, theme }) =>
    $floating ? 'rgba(16, 20, 29, 0.92)' : theme.colors.backgroundElevated};
  color: ${({ theme }) => theme.colors.textPrimary};
  min-height: 32px;
  padding: 7px 9px;
  font-size: 11px;
  font-weight: 800;
  line-height: 1;
  cursor: pointer;
  white-space: nowrap;

  &:hover {
    border-color: ${({ theme }) => theme.colors.accent};
    background: rgba(45, 212, 191, 0.16);
  }
`;

const IconToggle = styled(SidebarToggle)`
  width: 38px;
  height: 38px;
  min-height: 38px;
  padding: 4px;
  display: inline-grid;
  place-items: center;
  border-radius: ${({ theme }) => theme.radius.md};
  box-shadow: ${({ $floating }) => ($floating ? '0 12px 40px rgba(0, 0, 0, 0.28)' : 'none')};
  position: ${({ $floating }) => ($floating ? 'fixed' : 'static')};
  z-index: ${({ $floating }) => ($floating ? 20 : 'auto')};
  top: ${({ $floating }) => ($floating ? '16px' : 'auto')};
  left: ${({ $floating }) => ($floating ? '10px' : 'auto')};

  img {
    width: 26px;
    height: 26px;
    border-radius: ${({ theme }) => theme.radius.sm};
    display: block;
  }
`;

const NavList = styled.nav`
  display: grid;
  gap: 8px;
  margin-top: 18px;

  @media (max-width: 980px) {
    grid-template-columns: 1fr;
  }
`;

const navLinkStyles = css`
  padding: 10px 12px;
  border-radius: ${({ theme }) => theme.radius.md};
  border: 1px solid ${({ theme }) => theme.colors.borderSoft};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
  transition: 120ms ease;

  &:hover {
    color: ${({ theme }) => theme.colors.textPrimary};
    border-color: ${({ theme }) => theme.colors.border};
    background: rgba(16, 20, 29, 0.6);
  }

  &[aria-current='page'] {
    color: ${({ theme }) => theme.colors.textPrimary};
    border-color: ${({ theme }) => theme.colors.accent};
    background: ${({ theme }) => theme.colors.accentMuted};
  }
`;

const StyledNavLink = styled(NavLink)`
  ${navLinkStyles}
`;

const Main = styled.main`
  grid-column: ${({ $sidebarOpen }) => ($sidebarOpen ? '2' : '1 / -1')};
  grid-row: 1;
  min-width: 0;
  min-height: 0;
  padding: ${({ $sidebarOpen }) => ($sidebarOpen ? '18px' : '18px 18px 18px 58px')};
  overflow: hidden;

  @media (max-width: 980px) {
    grid-column: 1 / -1;
    grid-row: 1;
    padding: 70px 12px 12px;
  }

  @media (max-width: 760px) {
    overflow: visible;
  }
`;

export function AppShell({ children }) {
  const [isMobile, setIsMobile] = useState(() => window.matchMedia('(max-width: 980px)').matches);
  const [sidebarOpen, setSidebarOpen] = useState(() => !window.matchMedia('(max-width: 980px)').matches);

  useEffect(() => {
    const mediaQuery = window.matchMedia('(max-width: 980px)');
    const handleViewportChange = (event) => {
      setIsMobile(event.matches);
      setSidebarOpen(!event.matches);
    };

    mediaQuery.addEventListener('change', handleViewportChange);
    return () => mediaQuery.removeEventListener('change', handleViewportChange);
  }, []);

  return (
    <BrowserRouter>
      <Shell $sidebarOpen={sidebarOpen}>
        {isMobile && sidebarOpen ? (
          <MobileScrim type="button" aria-label="Close navigation" onClick={() => setSidebarOpen(false)} />
        ) : null}
        {!sidebarOpen ? (
          <IconToggle
            type="button"
            $floating
            aria-label="Show navigation"
            aria-expanded={sidebarOpen}
            title="Show navigation"
            onClick={() => setSidebarOpen(true)}
          >
            <img src="/icons/favicon.png" alt="" aria-hidden="true" />
          </IconToggle>
        ) : null}
        <Sidebar $open={sidebarOpen} aria-hidden={!sidebarOpen}>
          <Logo
            type="button"
            aria-label="Hide navigation"
            aria-expanded={sidebarOpen}
            title="Hide navigation"
            onClick={() => setSidebarOpen(false)}
          >
            <img src="/icons/favicon.png" alt="" aria-hidden="true" />
            <span>Gowrox Finance</span>
          </Logo>
          <NavList>
            {NAV_ITEMS.map((item) => (
              <StyledNavLink key={item.to} to={item.to} onClick={() => isMobile && setSidebarOpen(false)}>
                {item.label}
              </StyledNavLink>
            ))}
          </NavList>
        </Sidebar>
        <Main $sidebarOpen={sidebarOpen}>{children}</Main>
      </Shell>
    </BrowserRouter>
  );
}
