import { Link } from "react-router-dom";
import { useBranding, logoOf } from "../context/branding";

/** Shared identity for public pages and the persistent application sidebar. */
export function PlantBrand({
  to = "/",
  className = "",
}: {
  to?: string;
  className?: string;
}) {
  const brand = useBranding();
  return (
    <Link
      to={to}
      className={`plant-brand ${className}`}
      aria-label={`${brand.short_name} ${brand.organization_name} — home`}
      title={`${brand.short_name} · ${brand.organization_name}`}
    >
      {logoOf(brand) ? (
        <img
          className="plant-brand-logo"
          src={logoOf(brand)!}
          alt={`${brand.short_name} logo`}
          width="100"
          height="75"
          style={{ objectFit: "contain" }}
        />
      ) : (
        <span className="plant-brand-logo plant-brand-initials">{brand.short_name.slice(0, 6)}</span>
      )}
      <span className="plant-brand-text">
        <strong>{brand.organization_name}</strong>
        <span>{brand.application_name}</span>
      </span>
    </Link>
  );
}
