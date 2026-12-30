import Link from 'next/link';

export function Footer() {
  return (
    <footer
      className="qv-m-pad"
      style={{
        borderTop: '1px solid var(--line)',
        marginTop: 40,
        padding: '28px 28px',
        background: 'var(--bg)',
      }}
    >
      <div
        className="qv-footer-row"
        style={{
          maxWidth: 1240,
          margin: '0 auto',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 24,
          flexWrap: 'wrap',
        }}
      >
        <Link href="/" aria-label="Quantiv home" style={{ display: 'inline-flex' }}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/brand/QuantivColorBanner.webp"
            alt="Quantiv"
            loading="lazy"
            decoding="async"
            style={{ height: 36, width: 'auto', display: 'block', marginLeft: -16 }}
          />
        </Link>
        <div
          className="qv-footer-links"
          style={{
            display: 'flex',
            gap: 22,
            fontSize: 11.5,
            color: 'var(--ink-3)',
            letterSpacing: '0.04em',
            flexWrap: 'wrap',
          }}
        >
          <Link href="/research" style={{ color: 'inherit' }}>
            Research Lab
          </Link>
          <Link href="/validation" style={{ color: 'inherit' }}>
            Validation
          </Link>
          <Link href="/about" style={{ color: 'inherit' }}>
            About
          </Link>
          <span>© {new Date().getFullYear()} Quantiv</span>
          <span>Educational use only · Not investment advice</span>
        </div>
      </div>
    </footer>
  );
}
