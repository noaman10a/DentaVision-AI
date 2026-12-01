import React from 'react';
import { Link, Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { Header } from './Header';

export const AppLayout = () => {
  return (
    <div className="app-container">
      <Sidebar />
      <div className="main-content-wrapper">
        <Header />
        <main className="page-viewport fade-in">
          <Outlet />
        </main>
        <footer
          className="no-print"
          style={{
            padding: '8px 24px',
            borderTop: '1px solid var(--border-glass)',
            backgroundColor: 'var(--bg-dark-surface)',
            display: 'flex',
            justifyContent: 'flex-end',
            alignItems: 'center',
            flexShrink: 0,
          }}
        >
          <Link
            to="/license"
            style={{
              fontSize: '11.5px',
              color: 'var(--text-muted)',
              textDecoration: 'none',
              transition: 'color 0.2s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.color = 'var(--text-secondary)';
              e.currentTarget.style.textDecoration = 'underline';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.color = 'var(--text-muted)';
              e.currentTarget.style.textDecoration = 'none';
            }}
          >
            MIT License
          </Link>
        </footer>
      </div>
    </div>
  );
};
