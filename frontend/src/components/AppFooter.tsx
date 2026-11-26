import type { Branding } from "../context/branding";
import "./app-footer.css";

/** Footer: plan-based "Powered by" (SutradharPM, the platform owner), the company's
 *  privacy / terms / support links and the application version. */
export function AppFooter({ brand, compact = false }: { brand: Branding; compact?: boolean }) {
  const p = brand.powered_by || { show: true, size: "full", placement: "center", text: "Powered by Sutradhar PM" };
  const helpdesk = brand.helpdesk?.trim();
  const links = [
    brand.privacy_url && <a key="privacy" href={brand.privacy_url} target="_blank" rel="noopener noreferrer">Privacy Policy</a>,
    brand.terms_url && <a key="terms" href={brand.terms_url} target="_blank" rel="noopener noreferrer">Terms of Use</a>,
    brand.support_email && <a key="mail" href={`mailto:${brand.support_email}`}>Support</a>,
    helpdesk && (/^https?:\/\//.test(helpdesk)
      ? <a key="help" href={helpdesk} target="_blank" rel="noopener noreferrer">Helpdesk</a>
      : <span key="help">Helpdesk: {helpdesk}</span>),
  ].filter(Boolean);
  return (
    <footer className={`app-footer${compact ? " compact" : ""}`}>
      {p.show && (
        <div className={`app-footer-powered ${p.size === "small" ? "small" : "full"} place-${p.placement || "center"}`}>
          <img src="/branding/sutradharpm-logo.png" alt="" aria-hidden="true" />
          <span>{p.text}</span>
        </div>
      )}
      <div className="app-footer-links">
        {links.map((link, i) => <span key={i}>{link}</span>)}
        <span className="app-footer-version">Version {__APP_VERSION__}</span>
      </div>
    </footer>
  );
}
