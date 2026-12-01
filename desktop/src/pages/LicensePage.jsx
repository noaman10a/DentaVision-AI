import React from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, FileText } from 'lucide-react';
import licenseText from '../../../LICENSE?raw';

export const LicensePage = () => {
  const navigate = useNavigate();

  const handleBack = () => {
    if (window.history.length > 1) {
      navigate(-1);
    } else {
      navigate('/login');
    }
  };

  return (
    <div
      style={{
        height: '100vh',
        width: '100%',
        backgroundColor: 'var(--bg-dark-base)',
        color: 'var(--text-primary)',
        padding: '32px 24px',
        overflowY: 'auto',
      }}
    >
      <div style={{ maxWidth: '820px', margin: '0 auto' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            marginBottom: '20px',
            gap: '12px',
          }}
        >
          <button
            type="button"
            onClick={handleBack}
            className="btn-secondary"
            style={{
              height: '38px',
              padding: '0 14px',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              fontSize: '13px',
              borderRadius: '8px',
              cursor: 'pointer',
            }}
          >
            <ArrowLeft size={16} />
            <span>Back</span>
          </button>

          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              fontSize: '13px',
              color: 'var(--text-secondary)',
            }}
          >
            <FileText size={16} />
            <span>Software License</span>
          </div>
        </div>

        <div
          className="glass-card"
          style={{
            padding: '28px',
            backgroundColor: 'var(--bg-dark-card)',
            border: '1px solid var(--border-glass)',
            borderRadius: '14px',
          }}
        >
          <pre
            style={{
              margin: 0,
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-word',
              fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
              fontSize: '13px',
              lineHeight: 1.65,
              color: 'var(--text-primary)',
            }}
          >
            {licenseText}
          </pre>
        </div>
      </div>
    </div>
  );
};

export default LicensePage;
