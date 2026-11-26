import { useState } from "react";

/** The platform (software owner) brand, shown in the Super Admin Portal and, later,
 *  in the plan-based "Powered by" footer. Client companies keep their own branding. */
export const PLATFORM_NAME = "SutradharPM";
// Place the logo file at frontend/public/branding/sutradharpm-logo.png when it is supplied.
const PLATFORM_LOGO = "/branding/sutradharpm-logo.png";

export function PlatformMark() {
  const [missing, setMissing] = useState(false);
  return missing
    ? <span className="platform-mark" aria-label={PLATFORM_NAME}>S</span>
    : <img className="platform-logo" src={PLATFORM_LOGO} alt={PLATFORM_NAME} onError={() => setMissing(true)} />;
}
